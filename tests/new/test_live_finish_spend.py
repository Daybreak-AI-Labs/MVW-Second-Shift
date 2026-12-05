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
_BINDING = ("generation", "a" * 32)
_LEDGER = "live_finish_spend_acks"


@pytest.fixture
def settlement(monkeypatch):
    store = SimpleNamespace(
        sidecar={_AGENT: {"enrollment_generation": _BINDING[1], "period": "monthly"}},
        locked=False, reads=0, saves=[], current={"state": "prepared"},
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

    def enrollment(meta):
        return ("generation", meta["enrollment_generation"])

    monkeypatch.setattr(xa, "_sidecar_locked", lock)
    monkeypatch.setattr(xa, "_load_sidecar", load)
    monkeypatch.setattr(xa, "_save_sidecar", save)
    monkeypatch.setattr(xa, "_write_sidecar_payload", write)
    monkeypatch.setattr(xa, "_live_finish_enrollment_binding", enrollment, raising=False)
    monkeypatch.setattr(record_documents, "using_postgres", lambda: False)

    store.read_current = current
    store.module = import_module("maverick.live_finish_spend")
    return store


def _settle(store, **changes):
    args = dict(agent_id=_AGENT, goal_id=_GOAL, enrollment=_BINDING, receipt_id=_RECEIPT,
                cost=12.50, idem="legacy-run-key", over_wall=True, cap=10.0,
                read_current=store.read_current)
    return store.module.settle_live_finish(**(args | changes))


def _prune(store, *, receipt_id=_RECEIPT):
    store.module.prune_confirmed_live_spend(
        agent_id=_AGENT, enrollment=_BINDING, receipt_id=receipt_id, read_current=store.read_current,
    )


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
    assert meta[_LEDGER][_RECEIPT] == {"goal_id": _GOAL, "over_budget": True, "over_wall": True}

    meta.update(period_spent=0, over_budget=False)
    saved = deepcopy(meta)
    assert _settle(store) is True
    assert store.sidecar[_AGENT] == saved
    assert len(store.saves) == 1 and store.reads == 2


def test_only_fresh_confirmation_prunes_and_a_stale_retry_does_not_reapply(settlement):
    store = settlement
    assert _settle(store) is True
    assert _settle(store, goal_id=18, receipt_id=_OTHER_RECEIPT, idem="") is True
    store.current = _state("spent")
    _prune(store)
    assert set(store.sidecar[_AGENT][_LEDGER]) == {_RECEIPT, _OTHER_RECEIPT}

    store.current = _state("confirmed")
    _prune(store)
    assert set(store.sidecar[_AGENT][_LEDGER]) == {_OTHER_RECEIPT}
    before = deepcopy(store.sidecar)
    assert _settle(store) is True
    assert store.sidecar == before
    assert len(store.saves) == 3 and store.reads == 5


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
        _prune(store)
    assert len(store.saves) == 1 and _RECEIPT in store.sidecar[_AGENT][_LEDGER]
