"""Copilot approval uses the exact screened operation, current authority and native audit."""
from __future__ import annotations

import json
import re

import pytest

from maverick import external_agents, record_documents
from maverick.approval_cards import decode_approval_detail, encode_operation_approval_detail
from maverick_dashboard import ui_visibility
from maverick_dashboard._shared import _world
from tests.new import signin_kit

LOOKUP = "/api/v1/workspace-copilot/approval"
APPROVE = f"{LOOKUP}/approve"
REJECT = f"{LOOKUP}/reject"


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        external_agents.enroll("helpdesk", "custom", max_risk="high", approval_at="low")
        yield lambda role: signin_kit.client_for(app, signing_key, role)
    finally:
        stop()


def _park(*, risk="high", tool="send_contract"):
    assert risk in {"low", "high"}
    result = external_agents.screen("helpdesk", tool, risk=risk, world_factory=_world)
    assert result["requires_approval"] is True, result
    return result["approval_id"], result["approval_binding_sha256"]


def _critical_screen():
    # The current screen producer classifies through High. Exercise the native
    # Critical decision contract on an otherwise ordinary exact screening card.
    action = "external:helpdesk:send_contract"
    detail = encode_operation_approval_detail(
        action=action, summary="Review external agent action send_contract",
        target_label="External agent helpdesk: send_contract",
        target={"agent_id": "helpdesk", "tool": "send_contract"}, parameters={"detail": "", "risk": "critical"},
        parameter_summary=["Resolved risk: critical", "Request detail digest is bound to agent helpdesk."],
        actor="agent:helpdesk", role="external_agent_operator",
        known_effects=["Records a human decision for this exact screened action."],
        unresolved_assumptions=["This screening approval does not execute the external action."],
        before="The screened external action remains blocked.",
        after="The approval decision is available to the requesting agent.", irreversible=False,
    )
    approval_id = _world().create_approval(action, risk="critical", detail=detail,
        provenance="external_agents", requested_by="agent:helpdesk")
    return approval_id, decode_approval_detail(detail)["binding_sha256"]


def _lookup(client, approval_id):
    return client.get(LOOKUP, params={"approval_id": approval_id})


def _review(client, approval_id, binding):
    lookup = _lookup(client, approval_id)
    assert lookup.status_code == 200, lookup.text
    assert binding not in lookup.text
    packet = lookup.json()
    assert packet["id"] == approval_id
    review = packet["approval"]
    assert set(review) == {"review_revision", "summary", "acknowledgement_required",
                          "typed_confirmation_required", "approved_count", "approvals_required"}
    assert re.fullmatch(r"[0-9a-f]{64}", review["review_revision"])
    assert review["summary"].strip()
    return {"approval_id": approval_id, "review_revision": review["review_revision"], "confirmed": True}, review


def _poll(approval_id, binding):
    return external_agents.approval_status(
        "helpdesk", approval_id, expected_binding_sha256=binding, world_factory=_world,
    )


def _assert_no_vote(approval_id):
    world = _world()
    assert world.get_approval(approval_id).status == "pending"
    assert world.approval_state(approval_id)["approved_count"] == 0
    assert world.pending_approval_audit_events(approval_id=approval_id) == []


def _audit_rows(tmp_path):
    return [json.loads(line) for path in (tmp_path / "audit").glob("*.ndjson")
            for line in path.read_text().splitlines()]


def _standalone_acknowledgements(tmp_path, approval_id):
    return [row for row in _audit_rows(tmp_path)
            if row.get("action") == "approval_confirmation" and row.get("approval_id") == approval_id]


def _decision_row(tmp_path, approval_id, event_id):
    rows = [row for row in _audit_rows(tmp_path) if row.get("approval_event_id") == event_id]
    assert len(rows) == 1
    row = rows[0]
    assert (row["kind"], row["approval_id"], row["status"]) == ("approval_decision", approval_id, "approved")
    return row


def _assert_acknowledged(tmp_path, approval_id, event_id, risk):
    assert _standalone_acknowledgements(tmp_path, approval_id) == []
    row = _decision_row(tmp_path, approval_id, event_id)
    assert row["risk"] == risk and row["acknowledged"] is True
    assert row["typed_confirmation"] is (risk == "critical")
    assert row["channel"] == "dashboard"


def test_high_risk_requires_explicit_acknowledgement_and_approves_exact_bound_poll(person, tmp_path):
    approval_id, binding = _park()
    unrelated, unrelated_binding = _park()
    approver = person("approver")
    body, review = _review(approver, approval_id, binding)
    assert review["acknowledgement_required"] is True and review["typed_confirmation_required"] is False
    assert (review["approved_count"], review["approvals_required"]) == (0, 1)
    assert approver.post(APPROVE, json={**body, "receipt_only": True}).status_code == 409
    refused = approver.post(APPROVE, json=body)
    assert refused.status_code in {400, 409, 422}, refused.text
    _assert_no_vote(approval_id)
    assert _standalone_acknowledgements(tmp_path, approval_id) == []

    confirmed = {**body, "acknowledged": True}
    approved = approver.post(APPROVE, json=confirmed)
    assert approved.status_code == 204, approved.text
    assert approved.headers["X-Second-Shift-Approval-State"] == "approved"
    assert approved.headers["X-Second-Shift-Approval-Audit"] == "delivered"
    event_id = approved.headers["X-Second-Shift-Decision-Id"]
    event = _world().get_approval_audit_event(event_id)
    assert (event.approval_id, event.status, event.decided_by) == (approval_id, "approved", "user:approver")
    assert _poll(approval_id, binding)["status"] == "approved"
    assert _poll(unrelated, unrelated_binding)["status"] == "pending"
    with pytest.raises(external_agents.ApprovalBindingMismatch):
        _poll(approval_id, unrelated_binding)

    retry = person("approver").post(APPROVE, json=confirmed)
    receipt = person("approver").post(APPROVE, json={**body, "receipt_only": True})
    for result in (retry, receipt):
        assert result.status_code == 204, result.text
        assert result.headers["X-Second-Shift-Decision-Id"] == event_id
    _assert_acknowledged(tmp_path, approval_id, event_id, "high")


def test_low_risk_does_not_invent_an_acknowledgement(person, tmp_path):
    approval_id, binding = _park(risk="low", tool="read_contract")
    approver = person("approver")
    body, review = _review(approver, approval_id, binding)
    assert review["acknowledgement_required"] is False and review["typed_confirmation_required"] is False
    approved = approver.post(APPROVE, json=body)
    assert approved.status_code == 204, approved.text
    assert _poll(approval_id, binding)["status"] == "approved"
    assert _standalone_acknowledgements(tmp_path, approval_id) == []
    row = _decision_row(tmp_path, approval_id, approved.headers["X-Second-Shift-Decision-Id"])
    assert "acknowledged" not in row and "typed_confirmation" not in row


def test_critical_risk_requires_acknowledgement_and_typed_word(person, tmp_path):
    approval_id, binding = _critical_screen()
    approver = person("approver")
    body, review = _review(approver, approval_id, binding)
    assert review["acknowledgement_required"] is True and review["typed_confirmation_required"] is True
    for fields in ({"confirmation": "APPROVE"}, {"acknowledged": True},
                   {"acknowledged": True, "confirmation": "continue"}):
        refused = approver.post(APPROVE, json={**body, **fields})
        assert refused.status_code in {400, 409, 422}, refused.text
    _assert_no_vote(approval_id)

    approved = approver.post(APPROVE, json={**body, "acknowledged": True, "confirmation": "APPROVE"})
    assert approved.status_code == 204, approved.text
    _assert_acknowledged(tmp_path, approval_id, approved.headers["X-Second-Shift-Decision-Id"], "critical")


def test_acknowledgement_flags_follow_deployment_policy(person, tmp_path):
    signin_kit.configure(tmp_path, "[approval]\nrequire_acknowledgement = false\n")
    approval_id, binding = _critical_screen()
    approver = person("approver")
    body, review = _review(approver, approval_id, binding)
    assert review["acknowledgement_required"] is False and review["typed_confirmation_required"] is False
    result = approver.post(APPROVE, json=body)
    assert result.status_code == 204, result.text
    assert _world().get_approval(approval_id).status == "approved"
    assert _standalone_acknowledgements(tmp_path, approval_id) == []
    row = _decision_row(tmp_path, approval_id, result.headers["X-Second-Shift-Decision-Id"])
    assert "acknowledged" not in row and "typed_confirmation" not in row


def test_quorum_requires_distinct_reviewers_and_rejects_a_stale_review(person, monkeypatch):
    monkeypatch.setenv("MAVERICK_APPROVALS_REQUIRED", "2")
    approval_id, binding = _park()
    first, second = person("approver"), person("operator")
    first_body, first_review = _review(first, approval_id, binding)
    stale_body, second_review = _review(second, approval_id, binding)
    assert first_review["approvals_required"] == second_review["approvals_required"] == 2
    assert first_body["review_revision"] != stale_body["review_revision"]

    accepted = first.post(APPROVE, json={**first_body, "acknowledged": True})
    assert accepted.status_code == 204, accepted.text
    first_id = accepted.headers["X-Second-Shift-Decision-Id"]
    assert accepted.headers["X-Second-Shift-Approval-State"] == "pending"
    assert accepted.headers["X-Second-Shift-Approval-Audit"] == "delivered"
    assert accepted.headers["X-Second-Shift-Approval-Count"] == "1"
    assert _poll(approval_id, binding)["status"] == "pending"
    repeated = first.post(APPROVE, json={**first_body, "acknowledged": True})
    assert repeated.status_code == 204 and repeated.headers["X-Second-Shift-Decision-Id"] == first_id
    assert second.post(APPROVE, json={**stale_body, "acknowledged": True}).status_code == 409
    assert _world().approval_state(approval_id)["approved_count"] == 1

    fresh_body, fresh_review = _review(second, approval_id, binding)
    assert fresh_review["approved_count"] == 1 and fresh_body["review_revision"] != stale_body["review_revision"]
    final = second.post(APPROVE, json={**fresh_body, "acknowledged": True})
    assert final.status_code == 204, final.text
    assert final.headers["X-Second-Shift-Decision-Id"] != first_id
    assert final.headers["X-Second-Shift-Approval-Count"] == "2"
    assert final.headers["X-Second-Shift-Approval-State"] == "approved"
    assert _poll(approval_id, binding)["status"] == "approved"
    old_receipt = first.post(APPROVE, json={**first_body, "receipt_only": True})
    assert old_receipt.status_code == 204, old_receipt.text
    assert old_receipt.headers["X-Second-Shift-Decision-Id"] == first_id
    assert old_receipt.headers["X-Second-Shift-Approval-State"] == "approved"


def test_pending_audit_and_receipt_retry_do_not_record_a_second_acknowledgement(person, monkeypatch, tmp_path):
    from maverick import audit
    from maverick.audit import AuditRefused

    approval_id, binding = _park()
    approver = person("approver")
    body, _ = _review(approver, approval_id, binding)
    record = audit.record

    def unavailable(kind, **fields):
        if fields.get("approval_event_id"):
            raise AuditRefused("Synthetic unavailable decision-signing service")
        return record(kind, **fields)

    with monkeypatch.context() as m:
        m.setattr(audit, "record", unavailable)
        initial = approver.post(APPROVE, json={**body, "acknowledged": True})
    assert initial.status_code == 202, initial.text
    assert initial.json()["retry_safe"] is True and initial.json()["effective"] is False
    event_id = initial.headers["X-Second-Shift-Decision-Id"]
    pending = _world().pending_approval_audit_events(approval_id=approval_id)
    assert [event.event_id for event in pending] == [event_id]
    assert _poll(approval_id, binding)["status"] == "pending"

    retry = person("approver").post(APPROVE, json={**body, "receipt_only": True})
    assert retry.status_code == 204, retry.text
    assert retry.headers["X-Second-Shift-Decision-Id"] == event_id
    assert retry.headers["X-Second-Shift-Approval-State"] == "approved"
    assert _poll(approval_id, binding)["status"] == "approved"
    _assert_acknowledged(tmp_path, approval_id, event_id, "high")


def test_approval_rechecks_exact_verb_reviewer_origin_visibility_and_role(person):
    approval_id, binding = _park()
    unrelated, _ = _park(tool="read_contract")
    approver = person("approver")
    body, _ = _review(approver, approval_id, binding)
    reject_review = _lookup(approver, approval_id).json()["rejection"]["review_revision"]
    assert reject_review != body["review_revision"]
    assert approver.post(REJECT, json=body).status_code == 409
    confirmed = {**body, "acknowledged": True}
    assert approver.post(APPROVE, json={**confirmed, "review_revision": reject_review}).status_code == 409
    assert approver.post(APPROVE, json={**confirmed, "approval_id": unrelated}).status_code == 409
    assert person("operator").post(APPROVE, json=confirmed).status_code in {403, 409}
    assert person("viewer").post(APPROVE, json=confirmed).status_code == 403
    assert approver.post(APPROVE, json=confirmed, headers={"Origin": "https://127.0.0.1"}).status_code == 403
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({"/approvals": {"approver": False}}))
    assert approver.post(APPROVE, json=confirmed).status_code == 403
    _assert_no_vote(approval_id)
    _assert_no_vote(unrelated)


def test_malformed_approval_command_has_no_input_echo(person):
    approval_id, binding = _park()
    approver = person("approver")
    body, _ = _review(approver, approval_id, binding)
    for mutation in ({"approval_id": str(approval_id)}, {"confirmed": False}, {"confirmed": 1},
                     {"acknowledged": "true"}, {"confirmation": {"private": "sensitive placeholder"}},
                     {"receipt_only": 1}, {"actor": "sensitive placeholder"},
                     {"review_revision": "sensitive placeholder"}, {"decision": "denied"}):
        response = approver.post(APPROVE, json={**body, **mutation})
        assert response.status_code == 422, (mutation, response.text)
        assert "sensitive placeholder" not in response.text
    response = approver.post(APPROVE, headers={"Content-Type": "application/json"},
                             content=b'{"approval_id":,"private":"sensitive placeholder"}')
    assert response.status_code == 422 and "sensitive placeholder" not in response.text
    _assert_no_vote(approval_id)


def test_approval_review_is_invalid_after_acknowledgement_policy_changes(person, tmp_path):
    signin_kit.configure(tmp_path, "[approval]\nrequire_acknowledgement = false\n")
    approval_id, binding = _park()
    approver = person("approver")
    stale, earlier = _review(approver, approval_id, binding)
    assert earlier["acknowledgement_required"] is False

    signin_kit.configure(tmp_path, "[approval]\nrequire_acknowledgement = true\n")
    refused = approver.post(APPROVE, json={**stale, "acknowledged": True})
    assert refused.status_code == 409, refused.text
    _assert_no_vote(approval_id)
    assert _standalone_acknowledgements(tmp_path, approval_id) == []

    fresh, current = _review(approver, approval_id, binding)
    assert fresh["review_revision"] != stale["review_revision"]
    assert current["acknowledgement_required"] is True
    accepted = approver.post(APPROVE, json={**fresh, "acknowledged": True})
    assert accepted.status_code == 204, accepted.text
    _assert_acknowledged(tmp_path, approval_id, accepted.headers["X-Second-Shift-Decision-Id"], "high")


def test_first_vote_receipt_preserves_the_vote_after_another_reviewer_denies(person, monkeypatch, tmp_path):
    monkeypatch.setenv("MAVERICK_APPROVALS_REQUIRED", "2")
    approval_id, binding = _park()
    first, second = person("approver"), person("operator")
    first_body, _ = _review(first, approval_id, binding)
    vote = first.post(APPROVE, json={**first_body, "acknowledged": True})
    assert vote.status_code == 204, vote.text
    assert vote.headers["X-Second-Shift-Approval-State"] == "pending"
    event_id = vote.headers["X-Second-Shift-Decision-Id"]

    denied = second.post(f"/api/v1/approvals/{approval_id}/deny", json={})
    assert denied.status_code == 204, denied.text
    assert _poll(approval_id, binding)["status"] == "denied"
    receipt = first.post(APPROVE, json={**first_body, "receipt_only": True})
    assert receipt.status_code == 204, receipt.text
    assert receipt.headers["X-Second-Shift-Decision-Id"] == event_id
    assert receipt.headers["X-Second-Shift-Approval-State"] == "denied"
    assert receipt.headers["X-Second-Shift-Approval-Count"] == "1"
    event = _world().get_approval_audit_event(event_id)
    assert event.status == "approved" and event.final_status is None
    assert event.decided_by == "user:approver" and event.delivered_at is not None
    _assert_acknowledged(tmp_path, approval_id, event_id, "high")


def test_simultaneous_same_actor_approvals_record_one_acknowledgement_and_vote(person, monkeypatch, tmp_path):
    approval_id, binding = _park()
    approver = person("approver")
    body, _ = _review(approver, approval_id, binding)
    command = {**body, "acknowledged": True}
    world = _world()
    decide = type(world).decide_approval_audited
    started = False
    winner = []

    def second_tab_votes_before_lock(self, *args, **kwargs):
        nonlocal started
        if not started:
            started = True
            winner.append(person("approver").post(APPROVE, json=command))
        return decide(self, *args, **kwargs)

    monkeypatch.setattr(type(world), "decide_approval_audited", second_tab_votes_before_lock)
    racing = approver.post(APPROVE, json=command)
    assert len(winner) == 1
    committed = winner[0]
    assert committed.status_code == 204, committed.text
    assert racing.status_code == 204, racing.text
    event_id = committed.headers["X-Second-Shift-Decision-Id"]
    assert racing.headers["X-Second-Shift-Decision-Id"] == event_id
    _assert_acknowledged(tmp_path, approval_id, event_id, "high")


def test_unreadable_tally_does_not_hide_a_committed_vote_or_supply_a_count(person, monkeypatch, tmp_path):
    approval_id, binding = _park()
    approver = person("approver")
    body, _ = _review(approver, approval_id, binding)
    world = _world()
    read_state = type(world).approval_state

    def unavailable_after_vote(self, identifier):
        if identifier == approval_id and self.get_approval(identifier).status == "approved":
            raise OSError("Private diagnostic from the tally store")
        return read_state(self, identifier)

    monkeypatch.setattr(type(world), "approval_state", unavailable_after_vote)
    accepted = approver.post(APPROVE, json={**body, "acknowledged": True})
    assert accepted.status_code == 204, accepted.text
    event_id = accepted.headers["X-Second-Shift-Decision-Id"]
    receipt = approver.post(APPROVE, json={**body, "receipt_only": True})
    for result in (accepted, receipt):
        assert result.status_code == 204, result.text
        assert result.headers["X-Second-Shift-Decision-Id"] == event_id
        assert result.headers["X-Second-Shift-Approval-State-Read"] == "unavailable"
        assert "X-Second-Shift-Approval-Count" not in result.headers
        assert "X-Second-Shift-Approval-Required" not in result.headers
        assert "Private diagnostic" not in result.text
    assert world.get_approval_audit_event(event_id).delivered_at is not None
    assert _poll(approval_id, binding)["status"] == "approved"
    _assert_acknowledged(tmp_path, approval_id, event_id, "high")


def test_manual_high_risk_approval_keeps_its_native_confirmation_audit(person, tmp_path):
    approval_id, binding = _park()
    original = person("approver").post(f"/api/v1/approvals/{approval_id}/approve",
        headers={"X-Second-Shift-Approval-Binding": binding}, json={"acknowledged": True})
    assert original.status_code == 204, original.text
    marks = _standalone_acknowledgements(tmp_path, approval_id)
    assert len(marks) == 1 and marks[0]["acknowledged"] is True
    vote = _decision_row(tmp_path, approval_id, original.headers["X-Second-Shift-Decision-Id"])
    assert "acknowledged" not in vote
