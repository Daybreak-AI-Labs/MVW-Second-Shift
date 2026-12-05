"""Settle and prune only the exact durable live finish under the sidecar lock."""
from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from importlib import import_module
from types import SimpleNamespace

import pytest

from maverick import external_agents as xa
from maverick import record_documents

_AGENT = "outside-helpdesk"
_GOAL = 17
_RECEIPT = "1" * 64
_OTHER_RECEIPT = "2" * 64
_THIRD_RECEIPT = "3" * 64
_REQUEST = "4" * 64
_OTHER_REQUEST = "5" * 64
_THIRD_REQUEST = "6" * 64
_BINDING = ("generation", "a" * 32)
_LEDGER = "live_finish_spend_acks"


@pytest.fixture
def settlement(monkeypatch):
    store = SimpleNamespace(
        sidecar={_AGENT: {"enrollment_generation": _BINDING[1], "period": "monthly"}},
        locked=False, reads=0, saves=[], current={"state": "prepared"},
        prior={}, prior_reads=[],
    )

    @contextmanager
    def lock():
        assert not store.locked
        store.locked = True
        try:
            yield
        finally:
            store.locked = False

    def load(*, strict):
        assert store.locked and strict
        return deepcopy(store.sidecar)

    def persist(entries):
        assert store.locked
        store.sidecar = deepcopy(entries)

    def save(entries):
        store.saves.append("file-validated")
        persist(entries)

    def write(entries):
        store.saves.append("postgres-locked")
        persist(entries)

    def current():
        assert store.locked
        store.reads += 1
        return deepcopy(store.current)

    def prior(goal_id, request_hash):
        assert store.locked
        key = (goal_id, request_hash)
        store.prior_reads.append(key)
        saved = store.prior.get(key)
        if isinstance(saved, Exception):
            raise saved
        return deepcopy(saved)

    def enrollment(meta):
        return ("generation", meta["enrollment_generation"])

    monkeypatch.setattr(xa, "_sidecar_locked", lock)
    monkeypatch.setattr(xa, "_load_sidecar", load)
    monkeypatch.setattr(xa, "_save_sidecar", save)
    monkeypatch.setattr(xa, "_write_sidecar_payload", write)
    monkeypatch.setattr(xa, "_live_finish_enrollment_binding", enrollment, raising=False)
    monkeypatch.setattr(record_documents, "using_postgres", lambda: False)

    store.read_current = current
    store.read_prior = prior
    store.module = import_module("maverick.live_finish_spend")
    return store


def _settle(store, **changes):
    args = dict(agent_id=_AGENT, goal_id=_GOAL, enrollment=_BINDING, receipt_id=_RECEIPT, request_hash=_REQUEST,
                cost=12.50, idem="legacy-run-key", over_wall=True, cap=10.0,
                read_current=store.read_current, read_prior=store.read_prior)
    return store.module.settle_live_finish(**(args | changes))


def _state(state, *, goal_id=_GOAL, over_wall=True, over_budget=True):
    return {"state": state, "response": {"goal_id": goal_id, "over_budget": over_budget, "over_wall": over_wall}}


@pytest.mark.parametrize("postgres", [False, True], ids=["file", "postgres"])
def test_first_spend_and_ack_commit_together_and_retry_preserves_a_reset(settlement, monkeypatch, postgres):
    monkeypatch.setattr(record_documents, "using_postgres", lambda: postgres)
    store = settlement
    assert _settle(store) is True
    meta = store.sidecar[_AGENT]
    assert store.saves == ["postgres-locked" if postgres else "file-validated"]
    assert meta["spent_dollars"] == meta["period_spent"] == 12.50
    assert meta["runs"] == meta["wall_violations"] == 1
    assert meta["run_keys"] == {"legacy-run-key": _GOAL}
    assert meta[_LEDGER][_RECEIPT] == {
        "goal_id": _GOAL, "request_hash": _REQUEST, "over_budget": True, "over_wall": True,
    }

    meta.update(period_spent=0, over_budget=False)
    saved = deepcopy(meta)
    assert _settle(store) is True
    assert store.sidecar[_AGENT] == saved
    assert len(store.saves) == 1 and store.reads == 2 and not store.prior_reads


@pytest.mark.parametrize("delivered_state", ["spent", "confirmed"])
def test_only_fresh_durable_spend_prunes_on_new_charge_and_stale_retry_does_not_reapply(settlement, delivered_state):
    store = settlement
    assert _settle(store) is True
    assert _settle(store, goal_id=18, receipt_id=_OTHER_RECEIPT, request_hash=_OTHER_REQUEST, idem="") is True
    assert set(store.sidecar[_AGENT][_LEDGER]) == {_RECEIPT, _OTHER_RECEIPT}

    store.prior[(18, _OTHER_REQUEST)] = _state(delivered_state, goal_id=18)
    assert _settle(store, goal_id=19, receipt_id=_THIRD_RECEIPT, request_hash=_THIRD_REQUEST, idem="") is True
    assert set(store.sidecar[_AGENT][_LEDGER]) == {_RECEIPT, _THIRD_RECEIPT}
    assert store.sidecar[_AGENT]["runs"] == 3
    assert store.sidecar[_AGENT]["spent_dollars"] == 37.50
    assert store.prior_reads == [(_GOAL, _REQUEST), (18, _OTHER_REQUEST)]

    store.current = store.prior[(18, _OTHER_REQUEST)]
    before = deepcopy(store.sidecar)
    assert _settle(store, goal_id=18, receipt_id=_OTHER_RECEIPT, request_hash=_OTHER_REQUEST, idem="") is True
    assert store.sidecar == before
    assert len(store.saves) == 3 and store.reads == 4 and len(store.prior_reads) == 2


@pytest.mark.parametrize("prior_phase", [
    OSError("fixture prior phase unreadable"), {"state": "prepared"},
    _state("confirmed", over_budget=False), _state("spent", goal_id=99),
])
def test_unavailable_or_unproven_prior_marker_does_not_block_new_charge(settlement, prior_phase):
    store = settlement
    assert _settle(store) is True
    store.prior[(_GOAL, _REQUEST)] = prior_phase
    assert _settle(store, goal_id=18, receipt_id=_OTHER_RECEIPT, request_hash=_OTHER_REQUEST, idem="") is True
    assert set(store.sidecar[_AGENT][_LEDGER]) == {_RECEIPT, _OTHER_RECEIPT}
    assert store.sidecar[_AGENT]["runs"] == 2
    assert store.prior_reads == [(_GOAL, _REQUEST)]


@pytest.mark.parametrize("update", [
    {_LEDGER: None},
    {_LEDGER: {_RECEIPT: {"goal_id": _GOAL, "over_budget": 1, "over_wall": True}}},
    {"runs": True},
    {"period_spent": float("inf")},
    {"period": "unreadable"},
    {"run_keys": {"legacy-run-key": "not-a-goal"}},
])
def test_corrupt_ack_or_meter_refuses_without_writing(settlement, update):
    store = settlement
    store.sidecar[_AGENT].update(update)
    with pytest.raises(xa.ExternalLiveFinishPending):
        _settle(store)
    assert not store.saves


def test_missing_receipt_enrollment_or_conflicting_confirmation_never_writes(settlement):
    store = settlement
    store.current = None
    with pytest.raises(xa.ExternalLiveFinishPending):
        _settle(store)
    store.current = {"state": "prepared"}
    with pytest.raises(xa.ExternalLiveFinishPending):
        _settle(store, enrollment=("generation", "b" * 32))
    assert not store.saves

    assert _settle(store) is True
    store.current = _state("confirmed", over_budget=False)
    with pytest.raises(xa.ExternalLiveFinishPending):
        _settle(store)
    assert len(store.saves) == 1 and _RECEIPT in store.sidecar[_AGENT][_LEDGER]
