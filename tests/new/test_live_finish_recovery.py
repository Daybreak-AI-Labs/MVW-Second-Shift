"""Lost live-finish replies recover only the original authorized result."""
from __future__ import annotations

import json

import pytest

from maverick import audit
from maverick import external_agents as xa
from maverick.audit.signing import AuditSigner, verify_chain
from tests.new import test_live_finish_atomic as records

backend = records.backend


@pytest.fixture(autouse=True)
def _sign_audit(monkeypatch):
    monkeypatch.setenv("MAVERICK_AUDIT_SIGN", "1")


def _audit_rows(goal_id):
    rows = []
    for path in audit.default_audit_log().audit_dir.glob("????-??-??.ndjson"):
        assert verify_chain(path) == []
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line)
            if row["kind"] == audit.EventKind.EXTERNAL_RUN_INGESTED and row["goal_id"] == goal_id:
                assert row.get("live") is True
                assert row.get("sig")
                rows.append(row)
    return rows


def _assert_saved_once(world, goal_id, report, response):
    assert world.get_goal(goal_id).result == report["summary"]
    assert records._counts(world, goal_id) == (1, 1, 0)
    cost, runs, keys = records._meter()
    assert (cost, runs) == (report["cost_dollars"], 1)
    if report.get("idempotency_key"):
        assert keys.get(report["idempotency_key"]) == goal_id
    rows = _audit_rows(goal_id)
    assert len(rows) == 1
    row = rows[0]
    assert row["cost_dollars"] == report["cost_dollars"]
    assert row["external_agent"] == records._AGENT
    assert row["over_budget"] == response["over_budget"]
    assert row["over_wall"] == response["over_wall"]


@pytest.mark.parametrize("with_key", [False, True], ids=["without-key", "with-key"])
def test_lost_live_finish_replays_original_response_on_a_new_connection(backend, with_key):
    _, connect = backend
    records._enroll()
    goal_id = records._start(connect())
    report = records._report(cost=12.50)
    if not with_key:
        del report["idempotency_key"]
    first = connect()
    original = records._finish(first, goal_id, report)
    assert original == {"goal_id": goal_id, "over_budget": True, "over_wall": False}
    first.close()

    # An agent can reconstruct the same JSON after losing the response. Object
    # member order does not change the request or authorize another write.
    replay = records._finish(connect(), goal_id, dict(reversed(tuple(report.items()))))
    assert replay == original
    _assert_saved_once(connect(), goal_id, report, original)


def test_lost_live_finish_refuses_changed_reports_other_agent_and_reenrollment(backend):
    _, connect = backend
    records._enroll()
    records._enroll(records._OTHER)
    goal_id = records._start(connect())
    report = records._report()
    original = records._finish(connect(), goal_id, report)
    before = connect().get_goal(goal_id)
    other_meter = records._meter(records._OTHER)

    for changes in (
        {"summary": "Different synthetic work"},
        {"cost_dollars": 3.25},
        {"tools": ["different_fixture_tool"]},
        {"idempotency_key": "different-fixture-finish"},
    ):
        with pytest.raises(xa.ExternalAgentsError):
            records._finish(connect(), goal_id, report | changes)
    with pytest.raises(xa.ExternalAgentsError):
        records._finish(connect(), goal_id, report, agent_id=records._OTHER)

    assert records._meter(records._OTHER) == other_meter
    _assert_saved_once(connect(), goal_id, report, original)

    generation = xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"]
    assert xa.unenroll(records._AGENT)
    records._enroll()
    assert xa._load_sidecar(strict=True)[records._AGENT]["enrollment_generation"] != generation
    new_meter = records._meter()
    with pytest.raises(xa.ExternalAgentsError):
        records._finish(connect(), goal_id, report)
    assert records._meter() == new_meter
    assert connect().get_goal(goal_id) == before
    assert records._counts(connect(), goal_id) == (1, 1, 0)
    assert len(_audit_rows(goal_id)) == 1


def test_legacy_terminal_goal_without_finish_receipt_stays_closed(backend):
    _, connect = backend
    records._enroll()
    world = connect()
    goal_id = records._start(world)
    report = records._report()
    # Model saved history from before receipts existed, not a retryable finish.
    world.set_goal_status(goal_id, "done", result=report["summary"])
    before = world.get_goal(goal_id)
    meter = records._meter()

    with pytest.raises(xa.ExternalAgentsError):
        records._finish(connect(), goal_id, report)
    assert world.get_goal(goal_id) == before
    assert records._counts(world, goal_id) == (0, 0, 0)
    assert records._meter() == meter
    assert _audit_rows(goal_id) == []


def test_edited_or_reopened_goal_cannot_replay_or_write_another_finish(backend):
    _, connect = backend
    records._enroll()
    world = connect()
    goal_id = records._start(world)
    report = records._report()
    original = records._finish(world, goal_id, report)
    _assert_saved_once(world, goal_id, report, original)
    before_meter = records._meter()

    world.set_goal_status(goal_id, "done", result="Updated after human review")
    with pytest.raises(xa.ExternalAgentsError) as edited:
        records._finish(connect(), goal_id, report)
    assert not isinstance(edited.value, xa.ExternalLiveFinishPending)

    world.set_goal_status(goal_id, "pending")
    reopened = world.get_goal(goal_id)
    for retry in (report, report | {"summary": "New finish after reopening"}):
        with pytest.raises(xa.ExternalAgentsError) as refused:
            records._finish(connect(), goal_id, retry)
        assert not isinstance(refused.value, xa.ExternalLiveFinishPending)

    assert world.get_goal(goal_id) == reopened
    assert reopened.result == "Updated after human review"
    assert records._counts(world, goal_id) == (1, 1, 0)
    assert records._meter() == before_meter
    assert len(_audit_rows(goal_id)) == 1


def test_terminal_finish_receipt_stays_in_its_workspace(backend):
    _, connect = backend
    report = records._report()
    with records._workspace("recover-own"):
        records._enroll()
        goal_id = records._start(connect("own"))
        original = records._finish(connect("own"), goal_id, report)

    with records._workspace("recover-other"):
        records._enroll()
        before = records._meter()
        with pytest.raises(xa.ExternalAgentsError):
            records._finish(connect("foreign"), goal_id, report)
        assert records._meter() == before
        assert _audit_rows(goal_id) == []

    with records._workspace("recover-own"):
        assert records._finish(connect("own"), goal_id, report) == original
        _assert_saved_once(connect("own"), goal_id, report, original)


def test_lost_live_finish_leaves_spend_write_outage_pending(backend, monkeypatch):
    _, connect = backend
    records._enroll()
    goal_id = records._start(connect())
    report = records._report()
    before = records._meter()
    attempts = []

    write = xa._write_sidecar_payload

    def fail_once(entries):
        attempts.append(True)
        if len(attempts) == 1:
            raise OSError("fixture spend write unavailable")
        return write(entries)

    monkeypatch.setattr(xa, "_write_sidecar_payload", fail_once)
    with pytest.raises(xa.ExternalLiveFinishPending):
        records._finish(connect(), goal_id, report)

    assert connect().get_goal(goal_id).status == "done"
    assert records._counts(connect(), goal_id) == (1, 1, 0)
    assert records._meter() == before
    assert _audit_rows(goal_id) == []
    with pytest.raises(xa.ExternalAgentsError) as changed:
        records._finish(connect(), goal_id, report | {"input_tokens": 100})
    assert not isinstance(changed.value, xa.ExternalLiveFinishPending)

    # The next spend write would succeed. Until delivery can be reconciled,
    # the terminal receipt must not trigger a second settlement attempt.
    with pytest.raises(xa.ExternalLiveFinishPending):
        records._finish(connect(), goal_id, report)
    assert len(attempts) == 1
    assert records._meter() == before
    assert _audit_rows(goal_id) == []


@pytest.mark.parametrize("signed_before_failure", [False, True], ids=["not-written", "ack-lost"])
def test_lost_live_finish_leaves_uncertain_signed_audit_pending(
    backend, monkeypatch, signed_before_failure,
):
    _, connect = backend
    records._enroll()
    goal_id = records._start(connect())
    report = records._report()
    write = AuditSigner.write

    def unavailable(signer, event, **kwargs):
        if event.get("kind") == audit.EventKind.EXTERNAL_RUN_INGESTED and event.get("live"):
            if signed_before_failure:
                assert write(signer, event, **kwargs) is True
            # A failed acknowledgement does not establish whether the audit
            # actually reached its durable destination.
            return False
        return write(signer, event, **kwargs)

    with monkeypatch.context() as fix:
        fix.setattr(AuditSigner, "write", unavailable)
        with pytest.raises(xa.ExternalLiveFinishPending):
            records._finish(connect(), goal_id, report)

    assert connect().get_goal(goal_id).status == "done"
    assert records._counts(connect(), goal_id) == (1, 1, 0)
    assert records._meter()[:2] == (report["cost_dollars"], 1)
    assert len(_audit_rows(goal_id)) == int(signed_before_failure)

    with pytest.raises(xa.ExternalLiveFinishPending):
        records._finish(connect(), goal_id, report)
    assert records._counts(connect(), goal_id) == (1, 1, 0)
    assert records._meter()[:2] == (report["cost_dollars"], 1)
    assert len(_audit_rows(goal_id)) == int(signed_before_failure)


def test_gateway_pending_finish_is_503_but_changed_request_is_403(backend, monkeypatch):
    from fastapi.testclient import TestClient

    from maverick_dashboard import external_gateway
    from maverick_dashboard.app import app

    _, connect = backend
    records._enroll()
    token = xa.mint_token(records._AGENT, "rest")
    world = connect()
    monkeypatch.setattr(external_gateway, "_world", lambda: world)
    goal_id = records._start(world)
    write = AuditSigner.write

    def unavailable(signer, event, **kwargs):
        if event.get("kind") == audit.EventKind.EXTERNAL_RUN_INGESTED and event.get("live"):
            return False
        return write(signer, event, **kwargs)

    report = records._report()
    del report["idempotency_key"]
    path = f"/api/v1/external/runs/{goal_id}/finish"
    client = TestClient(app, base_url="http://127.0.0.1", headers={
        "Authorization": f"Bearer {token}", "Origin": "http://127.0.0.1",
    })
    with monkeypatch.context() as fix:
        fix.setattr(AuditSigner, "write", unavailable)
        assert client.post(path, json=report).status_code == 503
    assert client.post(path, json=report).status_code == 503
    assert client.post(path, json=report | {"summary": "Changed synthetic work"}).status_code == 403
    assert records._counts(world, goal_id) == (1, 1, 0)
    assert records._meter()[:2] == (report["cost_dollars"], 1)
    assert _audit_rows(goal_id) == []
