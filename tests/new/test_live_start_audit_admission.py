"""Do not acknowledge a live start when its own audit write is unconfirmed."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from maverick import audit
from tests.new import test_run_reports_and_links as run_fixtures

# Use the same real local enrollment/credential fixtures as ordinary live runs.
app = run_fixtures.app
client = run_fixtures.client
agent = run_fixtures.agent

_DIAGNOSTIC = "fixture-only audit sink diagnostic"
_ADMISSION = "external_run_start_admission_recorded"
_START = "/api/v1/external/runs/start"
_INPUT = {"title": "Recover a synthetic audited run", "idempotency_key": "local-start-retry-001"}


def _world():
    from maverick_dashboard._shared import _world as world

    return world()


def _saved():
    rows = _world().query("SELECT id,status,heartbeat_at FROM goals WHERE owner=? ORDER BY id",
                          ("agent:helpdesk",), system=True)
    return [tuple(row) for row in rows]


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
@pytest.mark.parametrize("fault", ["write-false", "audit-refused"])
def test_enrolled_agent_gets_no_live_start_success_if_own_audit_fails(backend, fault, request, monkeypatch):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    else:
        monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    enrolled = request.getfixturevalue("agent")
    audit_attempts = []
    original = audit.audit_event

    def attempt(kind, **payload):
        if kind not in {audit.EventKind.EXTERNAL_RUN_STARTED, _ADMISSION}:
            return original(kind, **payload)
        audit_attempts.append(payload.get("external_agent"))
        if fault == "audit-refused":
            raise audit.AuditRefused(_DIAGNOSTIC)
        return False

    monkeypatch.setattr(audit, "audit_event", attempt)
    caller = TestClient(enrolled.app, base_url="http://127.0.0.1", headers=enrolled.headers,
                        raise_server_exceptions=False)
    try:
        reply = caller.post(_START, json={"title": "Synthetic live audit check"})
    finally:
        caller.close()

    assert audit_attempts == ["helpdesk"]
    assert reply.status_code == 503
    assert _DIAGNOSTIC not in reply.text
    body = reply.json()
    assert body.get("ok") is not True
    assert body.keys().isdisjoint({"goal_id", "heartbeat_seconds"})
    assert reply.headers["Cache-Control"] == "no-store"
    [goal_id, status, stamp], = _saved()
    assert (status, stamp) == ("blocked", None)
    assert enrolled.post(f"/api/v1/external/runs/{goal_id}/heartbeat").json()["continue"] is False
    assert enrolled.post(f"/api/v1/external/runs/{goal_id}/finish", json={"outcome": "success"}).status_code == 403


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_exact_keyed_retry_recovers_once_after_a_real_lost_audit_ack(backend, request, monkeypatch):
    from maverick.audit.signing import verify_chain

    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "60")
    monkeypatch.setenv("MAVERICK_AUDIT_SIGN", "1")
    caller = request.getfixturevalue("agent")
    original = audit.audit_event
    attempts = []

    def lose_first(kind, **payload):
        if kind != _ADMISSION:
            return original(kind, **payload)
        assert original(kind, **payload) is True
        attempts.append(dict(payload))
        return len(attempts) > 1

    monkeypatch.setattr(audit, "audit_event", lose_first)
    first = caller.post(_START, json=_INPUT)
    assert first.status_code == 503, first.text
    [goal_id, state, stamp], = _saved()
    assert (state, stamp) == ("blocked", None)
    assert caller.post(_START, json={**_INPUT, "title": "A different task"}).status_code == 409
    assert _saved() == [(goal_id, "blocked", None)]

    recovered = caller.post(_START, json=_INPUT)
    assert recovered.status_code == 201, recovered.text
    assert recovered.json() == {"ok": True, "goal_id": goal_id, "heartbeat_seconds": 15.0}
    [saved_id, state, stamp], = _saved()
    assert (saved_id, state) == (goal_id, "active") and stamp > 0
    assert caller.post(_START, json=_INPUT).json() == recovered.json()
    assert _saved() == [(goal_id, "active", stamp)]
    assert attempts[0] == attempts[1] and len(attempts) == 2

    admissions = []
    for path in audit.default_audit_log().audit_dir.glob("*.ndjson"):
        assert verify_chain(path) == []
        admissions.extend(row for row in map(json.loads, path.read_text().splitlines()) if row["kind"] == _ADMISSION)
    [saved] = admissions
    assert saved["goal_id"] == goal_id
    assert saved["live_start_event_id"] == attempts[0]["live_start_event_id"]
    assert _INPUT["idempotency_key"] not in json.dumps(admissions)

    completed = caller.post(f"/api/v1/external/runs/{goal_id}/finish", json={"outcome": "success"})
    assert completed.status_code == 200, completed.text
    assert caller.post(_START, json=_INPUT).status_code == 409
    assert len(_saved()) == 1


def test_exact_retry_rejects_overdue_active_run_without_refreshing_liveness(agent, monkeypatch):
    from maverick import live_start_delivery

    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "60")
    assert agent.post(_START, json=_INPUT).status_code == 201
    before = _saved()
    _, _, stamp = before[0]
    monkeypatch.setattr(live_start_delivery, "time", SimpleNamespace(time=lambda: stamp + 62))
    assert agent.post(_START, json=_INPUT).status_code == 409
    assert _saved() == before


@pytest.mark.parametrize("change", ["halt", "containment", "new enrollment"])
def test_current_authority_can_stop_activation_after_a_valid_audit(agent, monkeypatch, change):
    from maverick import external_agents as xa

    original_gate, original_read, original_audit = xa._emergency_stop_on, xa._live_run_authority, audit.audit_event
    admitted = False

    def change_after_audit(kind, **payload):
        nonlocal admitted
        result = original_audit(kind, **payload)
        if kind == _ADMISSION:
            assert result is True
            admitted = True
        return result

    def current_gate(factory=None, *, force_refresh=False):
        if admitted:
            assert force_refresh
            if change == "halt":
                return True
        return original_gate(factory, force_refresh=force_refresh)

    def read_current(agent_id):
        decision, meta = original_read(agent_id)
        if admitted and change == "containment":
            meta = {**meta, "contained": True}
        if admitted and change == "new enrollment":
            meta = {**meta, "enrollment_generation": "6" * 32}
        return decision, meta

    monkeypatch.setattr(audit, "audit_event", change_after_audit)
    monkeypatch.setattr(xa, "_emergency_stop_on", current_gate)
    monkeypatch.setattr(xa, "_live_run_authority", read_current)
    reply = agent.post(_START, json=_INPUT)
    assert admitted
    assert reply.status_code == (409 if change == "new enrollment" else 403)
    _, status, heartbeat = _saved()[0]
    assert (status, heartbeat) == ("blocked", None)


@pytest.mark.parametrize("key", ["", "x" * 129, "a key with spaces", 8, {"key": "private test value"}])
def test_invalid_retry_key_does_not_open_run_or_echo_input(agent, key):
    response = agent.post(_START, json={**_INPUT, "idempotency_key": key})
    assert response.status_code == 422
    assert "private test value" not in response.text
    assert _saved() == []
