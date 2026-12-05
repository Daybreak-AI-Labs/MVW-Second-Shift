"""Retry a live finish without duplicating its durable spend or signed audit."""
from __future__ import annotations

import json

import pytest

from maverick import audit
from maverick import external_agents as xa
from maverick.approval_cards import digest
from maverick.audit.signing import AuditSigner
from maverick.paths import current_tenant_id_strict
from tests.new import test_live_finish_atomic as records
from tests.new import test_live_finish_recovery as recovery

backend = records.backend
_sign_audit = recovery._sign_audit


@pytest.mark.parametrize("phase", [
    "spend-not-written", "spend-ack-lost", "audit-not-written", "audit-ack-lost",
])
def test_identical_live_finish_resumes_delivery_after_reopen(backend, monkeypatch, phase):
    _, connect = backend
    xa.enroll(records._AGENT, "custom", max_dollars=10.0, max_wall_seconds=3.0)
    first = connect()
    goal_id = records._start(first)
    report = records._report(cost=12.50) | {"duration_seconds": 8}
    if phase == "audit-ack-lost":
        del report["idempotency_key"]
    before = records._meter()
    signed_write = AuditSigner.write

    def unavailable_spend(_entries):
        raise OSError("fixture spend write unavailable")

    def unavailable_audit(signer, event, **kwargs):
        if event.get("kind") == audit.EventKind.EXTERNAL_RUN_INGESTED and event.get("live"):
            if phase == "audit-ack-lost":
                assert signed_write(signer, event, **kwargs) is True
            return False
        return signed_write(signer, event, **kwargs)

    with monkeypatch.context() as fault:
        if phase == "spend-not-written":
            fault.setattr(xa, "_write_sidecar_payload", unavailable_spend)
        elif phase == "spend-ack-lost":
            from maverick import live_finish_spend

            settle = live_finish_spend.settle_live_finish

            def lose_spend_ack(*args, **kwargs):
                settle(*args, **kwargs)
                # The sidecar write/charge is already durable when the call
                # returns, but the caller has not received a confirmation.
                raise OSError("fixture lost committed spend acknowledgement")

            fault.setattr(live_finish_spend, "settle_live_finish", lose_spend_ack)
        else:
            fault.setattr(AuditSigner, "write", unavailable_audit)
        with pytest.raises(xa.ExternalLiveFinishPending):
            records._finish(first, goal_id, report)

    assert first.get_goal(goal_id).status == "done"
    assert records._counts(first, goal_id) == (1, 1, 0)
    if phase == "spend-not-written":
        assert records._meter() == before
    else:
        assert records._meter()[:2] == (report["cost_dollars"], 1)
    assert len(recovery._audit_rows(goal_id)) == int(phase == "audit-ack-lost")
    first.close()

    if phase == "spend-not-written":
        # The old report was already accepted against the earlier ceilings.
        # Editing the same enrollment before recovery must not re-rate it.
        generation = xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"]
        xa.enroll(records._AGENT, "custom", max_dollars=1000.0, max_wall_seconds=1000.0)
        assert xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"] == generation

    reopened = connect()
    confirmation = records._finish(reopened, goal_id, report)
    assert confirmation == {"goal_id": goal_id, "over_budget": True, "over_wall": True}
    assert records._finish(reopened, goal_id, report) == confirmation
    recovery._assert_saved_once(reopened, goal_id, report, confirmation)
    episode = reopened.list_episodes(goal_id=goal_id)[0]
    assert (episode.outcome, episode.cost_dollars) == (report["outcome"], report["cost_dollars"])
    assert (episode.input_tokens, episode.output_tokens, episode.tool_calls) == (15, 21, 2)
    assert xa._load_sidecar(strict=True)[records._AGENT]["wall_violations"] == 1
    row = recovery._audit_rows(goal_id)[0]
    assert row["outcome"] == report["outcome"] and row["steps"] == len(report["steps"])
    assert row.get("live_finish_event_id")


def test_pending_delivery_does_not_follow_same_agent_id_into_new_enrollment(backend, monkeypatch):
    _, connect = backend
    records._enroll()
    first = connect()
    goal_id = records._start(first)
    report = records._report()
    generation = xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"]

    def unavailable_spend(_entries):
        raise OSError("fixture spend write unavailable")

    with monkeypatch.context() as fault:
        fault.setattr(xa, "_write_sidecar_payload", unavailable_spend)
        with pytest.raises(xa.ExternalLiveFinishPending):
            records._finish(first, goal_id, report)
    terminal = first.get_goal(goal_id)
    first.close()

    assert xa.unenroll(records._AGENT)
    records._enroll()
    assert xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"] != generation
    new_meter = records._meter()
    reopened = connect()
    with pytest.raises(xa.ExternalAgentsError) as rejected:
        records._finish(reopened, goal_id, report)
    assert not isinstance(rejected.value, xa.ExternalLiveFinishPending)
    assert reopened.get_goal(goal_id) == terminal
    assert records._counts(reopened, goal_id) == (1, 1, 0)
    assert records._meter() == new_meter
    assert recovery._audit_rows(goal_id) == []


@pytest.mark.parametrize("confirmed", [False, True], ids=["unacknowledged", "confirmed"])
def test_v1_finish_receipts_keep_their_original_semantics(backend, confirmed):
    name, connect = backend
    records._enroll()
    first = connect()
    goal_id = records._start(first)
    report = records._report()
    actor = f"agent:{records._AGENT}"
    generation = xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"]
    request_hash = digest([
        "external-live-finish/v1", current_tenant_id_strict(), records._AGENT,
        ["generation", generation], goal_id, report,
    ])
    # Simulate the last writes made by the v1 server before its uncertain
    # delivery. It did not retain the execution data required to resume.
    first.append_event(goal_id, actor, "status", report["steps"][0])
    episode_id = first.start_episode(goal_id)
    first.end_episode(episode_id, report["summary"], report["outcome"],
                      cost_dollars=report["cost_dollars"], input_tokens=report["input_tokens"],
                      output_tokens=report["output_tokens"], tool_calls=report["tool_calls"])
    first.set_goal_status(goal_id, "done", result=report["summary"])
    response = {"goal_id": goal_id, "over_budget": False, "over_wall": False}
    if confirmed:
        assert xa._settle_spend(records._AGENT, goal_id, cost=report["cost_dollars"],
                                idem=report["idempotency_key"], over_wall=False, cap=10.0) is False
        assert audit.audit_event(
            audit.EventKind.EXTERNAL_RUN_INGESTED, agent="external_agents", goal_id=goal_id,
            external_agent=records._AGENT, outcome=report["outcome"], cost_dollars=report["cost_dollars"],
            steps=len(report["steps"]), over_budget=False, over_wall=False, live=True,
        ) is True
    saved = json.dumps(response if confirmed else None)
    records._execute(name, first,
                     "INSERT INTO goal_mutation_receipts(goal_id, kind, operation_id, actor, "
                     "request_hash, receipt, created_at) "
                     f"SELECT id, 'external_live_finish', 'v1', '{actor}', '{request_hash}', "
                     f"'{saved}', updated_at FROM goals WHERE id={goal_id}")
    before = records._meter()
    first.close()

    reopened = connect()
    if confirmed:
        assert records._finish(reopened, goal_id, report) == response
        recovery._assert_saved_once(reopened, goal_id, report, response)
    else:
        with pytest.raises(xa.ExternalLiveFinishPending):
            records._finish(reopened, goal_id, report)
    assert records._counts(reopened, goal_id) == (1, 1, 0)
    assert records._meter() == before
    assert len(recovery._audit_rows(goal_id)) == int(confirmed)
