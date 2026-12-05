"""Accepted web votes never substitute guessed progress for a failed current read."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from maverick_dashboard._shared import _world
from tests.new import test_workspace_copilot_approve as copilot_tests

signing_key = copilot_tests.signing_key
person = copilot_tests.person

STATE = "X-Second-Shift-Approval-State"
READ = "X-Second-Shift-Approval-State-Read"
COUNT = "X-Second-Shift-Approval-Count"
REQUIRED = "X-Second-Shift-Approval-Required"
AUDIT = "X-Second-Shift-Approval-Audit"
DECISION = "X-Second-Shift-Decision-Id"
PRIVATE_DIAGNOSTIC = "private storage diagnostic from the post-vote read"


def _one_unavailable_response_read(monkeypatch, world, approval_id):
    """Fault the first actual response read, only after the real vote and audit path."""
    from maverick_dashboard import api

    calls = []
    real_response = api._approval_decision_response
    real_state = type(world).approval_state
    inside_response = False

    def response(store, event, delivered, **kwargs):
        nonlocal inside_response
        assert event.approval_id == approval_id
        assert store.get_approval_audit_event(event.event_id) is not None
        inside_response = True
        try:
            return real_response(store, event, delivered, **kwargs)
        finally:
            inside_response = False

    def state(store, requested):
        if inside_response and requested == approval_id and not calls:
            calls.append(requested)
            raise OSError(PRIVATE_DIAGNOSTIC)
        return real_state(store, requested)

    monkeypatch.setattr(api, "_approval_decision_response", response)
    monkeypatch.setattr(type(world), "approval_state", state)
    return calls


def _assert_unavailable(reply, *, status, state):
    body = reply.text if hasattr(reply, "text") else reply.body.decode()
    assert reply.status_code == status, body
    assert reply.headers[READ] == "unavailable"
    assert reply.headers[STATE] == state
    assert COUNT not in reply.headers and REQUIRED not in reply.headers
    assert PRIVATE_DIAGNOSTIC not in body


@pytest.mark.parametrize("pending_audit", [False, True])
def test_first_native_vote_in_two_person_approval_never_guesses_progress(person, monkeypatch, tmp_path, caplog, pending_audit):
    from maverick import audit

    monkeypatch.setenv("MAVERICK_APPROVALS_REQUIRED", "2")
    approval_id, binding = copilot_tests._park(risk="low")
    approval_path = f"/api/v1/approvals/{approval_id}"
    world = _world()
    first = person("approver")
    native = {"headers": {"X-Second-Shift-Approval-Binding": binding}, "json": {}}
    assert world.approval_state(approval_id)["approvals_required"] == 2
    calls = _one_unavailable_response_read(monkeypatch, world, approval_id)
    write = audit.record

    def delayed(kind, **fields):
        if fields.get("approval_event_id") and fields.get("approval_id") == approval_id:
            return False
        return write(kind, **fields)

    with monkeypatch.context() as temporary:
        if pending_audit:
            temporary.setattr(audit, "record", delayed)
        received = first.post(f"{approval_path}/approve", **native)
    _assert_unavailable(received, status=202 if pending_audit else 204, state="pending")
    assert calls == [approval_id] and PRIVATE_DIAGNOSTIC not in caplog.text
    decision_id = received.headers[DECISION]
    vote = world.get_approval_audit_event(decision_id)
    assert vote.status == "approved" and vote.final_status is None
    assert received.headers[AUDIT] == ("pending" if pending_audit else "delivered")
    if pending_audit:
        assert received.json() == {"decision": "accepted", "decision_id": decision_id, "audit": "pending",
                                   "approval_status": "pending", "effective": False, "retry_safe": True}
        assert received.headers["Retry-After"] == "1" and vote.delivered_at is None
        assert not [row for row in copilot_tests._audit_rows(tmp_path) if row.get("approval_event_id") == decision_id]
    next_read = first.get(f"{approval_path}/state")
    assert next_read.status_code == 200
    assert (next_read.json()["approved_count"], next_read.json()["approvals_required"]) == (1, 2)
    assert next_read.json()["your_approval_recorded"] is True

    recovered = first.post(f"{approval_path}/approve", **native)
    assert recovered.status_code == 204 and recovered.headers[DECISION] == decision_id
    assert (recovered.headers[READ], recovered.headers[STATE], recovered.headers[AUDIT]) == ("current", "pending", "delivered")
    assert (recovered.headers[COUNT], recovered.headers[REQUIRED]) == ("1", "2")
    assert world.get_approval_audit_event(decision_id).delivered_at is not None
    copilot_tests._decision_row(tmp_path, approval_id, decision_id)

    final = person("operator").post(f"{approval_path}/approve", **native)
    assert final.status_code == 204 and final.headers[DECISION] != decision_id
    assert (final.headers[READ], final.headers[STATE], final.headers[COUNT], final.headers[REQUIRED]) == (
        "current", "approved", "2", "2")


def test_copilot_rejection_receipt_also_reports_unavailable_without_guessing(person, monkeypatch, tmp_path):
    approval_id, _ = copilot_tests._park(risk="low")
    world = _world()
    approver = person("approver")
    reviewed = copilot_tests._lookup(approver, approval_id).json()["rejection"]
    body = {"approval_id": approval_id, "review_revision": reviewed["review_revision"], "confirmed": True}
    calls = _one_unavailable_response_read(monkeypatch, world, approval_id)
    accepted = approver.post(copilot_tests.REJECT, json=body)
    _assert_unavailable(accepted, status=204, state="denied")
    assert accepted.headers[AUDIT] == "delivered" and calls == [approval_id]
    retry = approver.post(copilot_tests.REJECT, json={**body, "receipt_only": True})
    assert retry.status_code == 204 and retry.headers[DECISION] == accepted.headers[DECISION]
    assert (retry.headers[READ], retry.headers[STATE], retry.headers[COUNT], retry.headers[REQUIRED]) == (
        "current", "denied", "0", "1")
    rows = [row for row in copilot_tests._audit_rows(tmp_path) if row.get("approval_event_id") == accepted.headers[DECISION]]
    assert len(rows) == 1 and rows[0]["status"] == "denied"


@pytest.mark.parametrize("snapshot", [
    None, {}, [],
    {"status": "denied", "approved_count": True, "approvals_required": 2},
    {"status": "denied", "approved_count": "1", "approvals_required": 2},
    {"status": "denied", "approved_count": -1, "approvals_required": 2},
    {"status": "denied", "approved_count": 1, "approvals_required": 0},
    {"status": "denied", "approved_count": 1},
    {"status": "untrusted state value", "approved_count": 1, "approvals_required": 1},
])
def test_http_projection_never_claims_invalid_counts_but_preserves_known_status(snapshot):
    from maverick.world_records import ApprovalAuditEvent
    from maverick_dashboard.api import _approval_decision_response

    event = ApprovalAuditEvent("approval-v1-" + "a" * 64, 5, "approved", "user:admin", "approved", 1.0, 2.0)
    world = SimpleNamespace(approval_state=lambda _: snapshot, get_approval=lambda _: None)
    # A valid current terminal state may be known even when its tally is not,
    # e.g. a previously approved decision was undone and then denied.
    expected = "denied" if isinstance(snapshot, dict) and snapshot.get("status") == "denied" else "approved"
    _assert_unavailable(_approval_decision_response(world, event, True), status=204, state=expected)
