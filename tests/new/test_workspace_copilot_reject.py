"""A confirmed Copilot rejection stays tied to the exact native screening vote."""
from __future__ import annotations

import json
import re
import time
from types import SimpleNamespace

import pytest

from maverick import external_agents, record_documents
from maverick.approval_cards import encode_operation_approval_detail
from maverick.world_model import _enc_field
from maverick_dashboard import ui_visibility
from maverick_dashboard._shared import _world
from tests.new import signin_kit

LOOKUP = "/api/v1/workspace-copilot/approval"
REJECT = f"{LOOKUP}/reject"
APPROVE = f"{LOOKUP}/approve"
REASON = "Wait for the contract review."


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture
def person(tmp_path, monkeypatch, request, signing_key):
    from maverick_dashboard.app import app

    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        external_agents.enroll("helpdesk", "custom", max_risk="high", approval_at="high")
        yield lambda role: signin_kit.client_for(app, signing_key, role)
    finally:
        stop()


def _park(tool="send_contract", *, detail=""):
    reply = external_agents.screen("helpdesk", tool, risk="high", detail=detail, world_factory=_world)
    assert reply["requires_approval"] is True, reply
    return reply


def _lookup(client, approval_id):
    return client.get(LOOKUP, params={"approval_id": approval_id})


def _review(client, parked):
    approval_id = parked["approval_id"]
    result = _lookup(client, approval_id)
    assert result.status_code == 200, result.text
    summary = result.json()
    assert summary["id"] == approval_id
    assert summary["href"] == f"/approvals#approval-{approval_id}"
    rejection = summary["rejection"]
    assert set(rejection) == {"review_revision", "summary"}
    assert re.fullmatch(r"[a-f0-9]{64}", rejection["review_revision"])
    assert rejection["summary"].strip()
    assert parked["approval_binding_sha256"] not in result.text
    return {"approval_id": approval_id, "review_revision": rejection["review_revision"], "confirmed": True}


def _assert_pending(*approval_ids):
    world = _world()
    for approval_id in approval_ids:
        assert world.get_approval(approval_id).status == "pending"
        assert world.pending_approval_audit_events(approval_id=approval_id) == []


def test_exact_rejection_and_retry_use_one_native_decision(person, tmp_path):
    first = _park()
    selected = _park()
    target_id = selected["approval_id"]
    approver = person("approver")
    body = _review(approver, selected)
    assert approver.post(REJECT, json={**body, "receipt_only": True}).status_code == 409
    _assert_pending(first["approval_id"], target_id)
    accepted = approver.post(REJECT, json={**body, "reason": "  Wait for the\ncontract review.  "})
    assert accepted.status_code == 204, accepted.text
    event_id = accepted.headers["X-Second-Shift-Decision-Id"]
    assert accepted.headers["X-Second-Shift-Approval-State"] == "denied"
    assert accepted.headers["X-Second-Shift-Approval-Audit"] == "delivered"
    world = _world()
    event = world.get_approval_audit_event(event_id)
    assert event is not None and event.delivered_at is not None
    assert (event.approval_id, event.status, event.decided_by) == (target_id, "denied", "user:approver")
    assert event.rejection_reason == REASON
    assert _lookup(approver, target_id).status_code == 404
    retry = person("approver").post(REJECT, json={**body, "reason": "An edited reason."})
    assert retry.status_code == 204, retry.text
    assert retry.headers["X-Second-Shift-Decision-Id"] == event_id
    assert world.get_approval_audit_event(event_id) == event
    receipt = approver.post(REJECT, json={**body, "receipt_only": True})
    assert receipt.status_code == 204, receipt.text
    assert receipt.headers["X-Second-Shift-Decision-Id"] == event_id
    _assert_pending(first["approval_id"])
    result = external_agents.approval_status(
        "helpdesk", target_id, expected_binding_sha256=selected["approval_binding_sha256"], world_factory=_world,
    )
    assert result["status"] == "denied"
    with pytest.raises(external_agents.ApprovalBindingMismatch):
        external_agents.approval_status(
            "helpdesk", target_id, expected_binding_sha256=first["approval_binding_sha256"], world_factory=_world,
        )
    rows = [json.loads(line) for path in (tmp_path / "audit").glob("*.ndjson")
            for line in path.read_text().splitlines()]
    (decision,) = [row for row in rows if row.get("approval_event_id") == event_id]
    assert decision["reason"] == REASON


def test_pending_audit_returns_a_durable_receipt_and_can_retry(person, monkeypatch, tmp_path):
    from maverick import audit
    from maverick.audit import AuditRefused

    parked = _park()
    approval_id = parked["approval_id"]
    body = _review(person("approver"), parked)
    synthetic_token = "glpat-" + "0123456789abcdefabcd"
    record = audit.record
    attempts = []

    def unavailable(kind, **fields):
        if event_id := fields.get("approval_event_id"):
            attempts.append(event_id)
            raise AuditRefused("Synthetic temporary signer failure")
        return record(kind, **fields)

    with monkeypatch.context() as m:
        m.setattr(audit, "record", unavailable)
        initial = person("approver").post(REJECT, json={**body, "reason": f"Hold for review {synthetic_token}"})
    assert initial.status_code == 202, initial.text
    event_id = initial.headers["X-Second-Shift-Decision-Id"]
    assert initial.headers["X-Second-Shift-Approval-Audit"] == "pending"
    assert initial.json()["retry_safe"] is True
    assert initial.json()["effective"] is False
    assert attempts == [event_id]
    world = _world()
    assert world.get_approval(approval_id).status == "pending"
    queued = world.pending_approval_audit_events(approval_id=approval_id)
    assert len(queued) == 1 and queued[0].event_id == event_id and queued[0].delivered_at is None
    saved_reason = queued[0].rejection_reason
    assert "Hold for review" in saved_reason and synthetic_token not in saved_reason
    assert saved_reason not in initial.text and synthetic_token not in initial.text

    wrong_review = {**body, "review_revision": "0" * 64, "receipt_only": True}
    assert person("approver").post(REJECT, json=wrong_review).status_code == 409
    assert world.get_approval(approval_id).status == "pending"

    retry = person("approver").post(REJECT, json={**body, "receipt_only": True})
    assert retry.status_code == 204, retry.text
    assert retry.headers["X-Second-Shift-Decision-Id"] == event_id
    assert retry.headers["X-Second-Shift-Approval-State"] == "denied"
    assert world.get_approval(approval_id).status == "denied"
    assert world.pending_approval_audit_events(approval_id=approval_id) == []
    rows = [json.loads(line) for path in (tmp_path / "audit").glob("*.ndjson")
            for line in path.read_text().splitlines()]
    (decision,) = [row for row in rows if row.get("approval_event_id") == event_id]
    assert decision["reason"] == saved_reason
    assert all(synthetic_token not in json.dumps(row) for row in rows)


def test_origin_actor_page_and_exact_target_are_rechecked(person):
    selected = _park()
    second = _park("read_contract")
    approver = person("approver")
    approval_id = selected["approval_id"]
    body = {**_review(approver, selected), "reason": REASON}
    for headers in ({"Origin": "https://other.example.test"}, {"Origin": "https://127.0.0.1"}):
        assert approver.post(REJECT, json=body, headers=headers).status_code == 403
    assert person("viewer").post(REJECT, json=body).status_code == 403
    assert person("operator").post(REJECT, json=body).status_code in {403, 409}
    assert approver.post(REJECT, json={**body, "approval_id": second["approval_id"]}).status_code == 409
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({"/approvals": {"approver": False}}))
    assert approver.post(REJECT, json=body).status_code == 403
    _assert_pending(approval_id, second["approval_id"])


@pytest.mark.parametrize("reason", [{}, {"reason": " \t\n "}])
def test_blank_or_omitted_rejection_reason_does_not_enter_audit(person, tmp_path, reason):
    parked = _park()
    approver = person("approver")
    accepted = approver.post(REJECT, json={**_review(approver, parked), **reason})
    assert accepted.status_code == 204, accepted.text
    event_id = accepted.headers["X-Second-Shift-Decision-Id"]
    assert _world().get_approval_audit_event(event_id).rejection_reason is None
    rows = [json.loads(line) for path in (tmp_path / "audit").glob("*.ndjson")
            for line in path.read_text().splitlines()]
    (decision,) = [row for row in rows if row.get("approval_event_id") == event_id]
    assert "reason" not in decision


@pytest.mark.parametrize("during_commit", [False, True])
def test_changed_native_card_is_refused_at_preflight_or_commit(person, monkeypatch, during_commit):
    parked = _park()
    approval_id = parked["approval_id"]
    approver = person("approver")
    body = _review(approver, parked)
    world = _world()

    def edit_target():
        with world._writing() as conn:
            conn.execute("UPDATE approvals SET scope=? WHERE id=?",
                         (_enc_field("The original card changed", "approvals.scope"), approval_id))

    if during_commit:
        original = type(world).decide_approval_audited
        entered = []

        def change_then_vote(self, *args, **kwargs):
            edit_target()
            entered.append(True)
            return original(self, *args, **kwargs)

        monkeypatch.setattr(type(world), "decide_approval_audited", change_then_vote)
    else:
        edit_target()
    refusal = approver.post(REJECT, json=body)
    assert refusal.status_code == 409, refusal.text
    if during_commit:
        assert entered == [True]
    _assert_pending(approval_id)
    fresh = _review(approver, parked)
    assert fresh["review_revision"] != body["review_revision"]



@pytest.mark.parametrize("newer_review", [False, True])
def test_same_actor_race_matches_only_the_winning_review(person, monkeypatch, newer_review):
    parked = _park()
    approval_id = parked["approval_id"]
    approver = person("approver")
    original_body = _review(approver, parked)
    world = _world()
    decide = type(world).decide_approval_audited
    started = False
    winner = []

    def race_before_commit(self, *args, **kwargs):
        nonlocal started
        if not started:
            started = True
            another_tab = person("approver")
            winning_body = original_body
            if newer_review:
                with world._writing() as conn:
                    conn.execute("UPDATE approvals SET scope=? WHERE id=?",
                                 (_enc_field("Edited before the other tab confirmed", "approvals.scope"), approval_id))
                winning_body = _review(another_tab, parked)
            winner.append((winning_body, another_tab.post(REJECT, json={**winning_body, "reason": REASON})))
        return decide(self, *args, **kwargs)

    monkeypatch.setattr(type(world), "decide_approval_audited", race_before_commit)
    racing = approver.post(REJECT, json={**original_body, "reason": "Wait for the original decision."})
    assert len(winner) == 1
    winning_body, recorded = winner[0]
    assert recorded.status_code == 204, recorded.text
    event_id = recorded.headers["X-Second-Shift-Decision-Id"]
    event = world.get_approval_audit_event(event_id)
    assert event.review_revision == winning_body["review_revision"]
    assert event.rejection_reason == REASON
    assert world.get_approval(approval_id).status == "denied"
    if newer_review:
        assert event.review_revision != original_body["review_revision"]
        assert racing.status_code == 409, racing.text
        assert "X-Second-Shift-Decision-Id" not in racing.headers
    else:
        assert racing.status_code == 204, racing.text
        assert racing.headers["X-Second-Shift-Decision-Id"] == event_id


def test_card_expiring_during_native_vote_leaves_no_receipt(person, monkeypatch):
    from maverick import approval_cards

    parked = _park()
    approval_id = parked["approval_id"]
    approver = person("approver")
    body = _review(approver, parked)
    world = _world()
    card = approval_cards.decode_approval_detail(world.get_approval(approval_id).detail)
    decide = type(world).decide_approval_audited
    entered = []

    def clock_reaches_expiry(self, *args, **kwargs):
        entered.append(True)
        with monkeypatch.context() as m:
            m.setattr(approval_cards, "time", SimpleNamespace(time=lambda: card["expires_at"]))
            return decide(self, *args, **kwargs)

    monkeypatch.setattr(type(world), "decide_approval_audited", clock_reaches_expiry)
    refusal = approver.post(REJECT, json=body)
    assert entered == [True]
    assert refusal.status_code == 409, refusal.text
    _assert_pending(approval_id)
    assert approver.post(REJECT, json={**body, "receipt_only": True}).status_code == 409


@pytest.mark.parametrize("show", [True, False])
def test_rejection_summary_uses_only_policy_permitted_redacted_card_detail(person, tmp_path, monkeypatch, show):
    from maverick_dashboard import workspace_copilot_approvals

    signin_kit.configure(tmp_path, f"[external_agents]\nshow_request_detail = {str(show).lower()}\n")
    example_key = "sk-ant-" + "a" * 40
    parked = _park(detail=f"Send the sample contract for invoice 5082 using {example_key}")
    revision = "5082" + "a" * 60
    digest = workspace_copilot_approvals.digest

    def digest_with_overlapping_digits(value):
        if isinstance(value, dict) and value.get("kind") == "workspace-copilot-rejection-v1":
            return revision
        return digest(value)

    monkeypatch.setattr(workspace_copilot_approvals, "digest", digest_with_overlapping_digits)
    response = _lookup(person("approver"), parked["approval_id"])
    assert response.status_code == 200, response.text
    display = response.json()
    rejection = display["rejection"]
    assert set(rejection) == {"review_revision", "summary"}
    assert rejection["review_revision"] == revision
    assert example_key not in response.text
    assert ("The agent says: Send the sample contract for invoice 5082" in rejection["summary"]) is show
    if not show:
        # Opaque SHA-256 revisions can coincidentally contain invoice digits.
        # Check their format and exclude only those two fields from the content check.
        for control in ("rejection", "approval"):
            if control in display:
                assert re.fullmatch(r"[a-f0-9]{64}", display[control].pop("review_revision"))
        assert "5082" not in json.dumps(display)

def _other_kind(kind, monkeypatch):
    world = _world()
    if kind == "expired":
        from maverick import approval_cards

        with monkeypatch.context() as m:
            m.setattr(approval_cards, "time", SimpleNamespace(time=lambda: time.time() - 7200))
            return _park()["approval_id"]
    if kind == "malformed":
        from maverick.approval_cards import APPROVAL_DETAIL_PREFIX

        return world.create_approval("external:helpdesk:send_contract", risk="high",
            detail=APPROVAL_DETAIL_PREFIX + "damaged", requested_by="agent:helpdesk", provenance="external_agents")
    if kind == "legacy":
        return world.create_approval("external:helpdesk:send_contract", risk="high",
            detail="Old record without the exact card", requested_by="agent:helpdesk", provenance="external_agents")

    action, owner, provenance, target = {
        "key mint": ("mint-credential:helpdesk:rest", "user:admin", "external_agents", {"surface": "rest"}),
        "connected execution": ("external-exec:helpdesk:send:receipt", "agent:helpdesk", "external_agents",
                                {"connector": "contract", "operation": "send", "path": "/synthetic"}),
        "private": ("external:helpdesk:send_contract", "user:operator", "plan", {"tool": "send_contract"}),
    }[kind]
    detail = encode_operation_approval_detail(
        action=action, summary="Different type of approval", target_label="Synthetic contract",
        target={"agent_id": "helpdesk", **target}, parameters={"risk": "high"},
        actor=owner, role="external_agent_operator",
        parameter_summary=["Validate a different type of approval"],
        known_effects=["Record the authorized decision"], unresolved_assumptions=[],
        before="Waiting", after="Decided", irreversible=kind != "private",
    )
    return world.create_approval(action, risk="high", detail=detail, requested_by=owner, provenance=provenance)


@pytest.mark.parametrize("kind", ["legacy", "malformed", "expired", "key mint", "connected execution", "private"])
def test_unsupported_requests_cannot_be_rejected_from_copilot(person, monkeypatch, kind):
    approval_id = _other_kind(kind, monkeypatch)
    approver = person("approver")
    result = _lookup(approver, approval_id)
    assert result.status_code == (404 if kind == "private" else 200), result.text
    assert "rejection" not in result.json()
    refusal = approver.post(REJECT, json={
        "approval_id": approval_id, "review_revision": "0" * 64, "confirmed": True,
    })
    assert refusal.status_code in {403, 404, 409}, refusal.text
    _assert_pending(approval_id)


def test_malformed_decision_and_actor_fields_are_not_echoed(person):
    parked = _park()
    approver = person("approver")
    body = _review(approver, parked)
    for change in (
        {"confirmed": False}, {"confirmed": 1}, {"confirmed": "true"}, {"approval_id": True},
        {"approval_id": str(body["approval_id"])}, {"approval_id": 2147483648},
        {"review_revision": "private malformed value"}, {"actor": "private malformed value"},
        {"decision": "approved"}, {"reason": {"provided": "private malformed value"}},
        {"reason": "private malformed value" + "x" * 2000},
        {"receipt_only": "true"}, {"receipt_only": 1}, {"receipt_only": None},
    ):
        refused = approver.post(REJECT, json={**body, **change})
        assert refused.status_code == 422, (change, refused.text)
        assert "private malformed value" not in refused.text
    for missing in ("confirmed", "review_revision", "approval_id"):
        assert approver.post(REJECT, json={k: v for k, v in body.items() if k != missing}).status_code == 422
    malformed_json = approver.post(REJECT, headers={"Content-Type": "application/json"},
                                   content=b'{"approval_id":, "unknown":"private malformed value"}')
    assert malformed_json.status_code == 422, malformed_json.text
    assert "private malformed value" not in malformed_json.text
    _assert_pending(parked["approval_id"])


def test_rejection_reason_cannot_be_supplied_when_checking_or_approving(person):
    parked = _park()
    approver = person("approver")
    body = _review(approver, parked)
    for endpoint, changes in ((REJECT, {"receipt_only": True}), (APPROVE, {})):
        refusal = approver.post(endpoint, json={**body, **changes, "reason": REASON})
        assert refusal.status_code == 422, refusal.text
        assert REASON not in refusal.text
    _assert_pending(parked["approval_id"])
