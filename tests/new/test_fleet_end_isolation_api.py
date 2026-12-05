"""Signed API tests for exact Fleet End isolation reviews and receipts."""
from __future__ import annotations

import json
import re
from contextlib import contextmanager

import pytest

from maverick import agent_control_plane, external_agents, record_documents, revocation
from maverick.audit import AuditRefused
from maverick_dashboard import rbac, ui_visibility
from tests.new import test_workspace_copilot as copilot_tests
from tests.new.test_workspace_copilot import control_rows

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key

SELECT = "/api/v1/agent-control-plane/bulk/select"
APPLY = "/api/v1/agent-control-plane/bulk/actions"
SCOPE = {"platform": "custom", "verb": "release"}
A, B, C = "agent:helpdesk", "agent:helpdesk-staging", "agent:helpdesk-third"


def _protect(*principals):
    for principal in principals:
        assert agent_control_plane.contain(principal, reason="Temporary isolation", actor="user:admin").ok


def _review(admin, expected):
    response = admin.post(SELECT, json=SCOPE)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    body = response.json()
    assert body["verb"] == "release" and body["principals"] == expected
    assert re.fullmatch(r"[a-f0-9]{64}", body["snapshot_sha256"])
    assert set(body) == {"tenant", "platform", "principals", "snapshot_sha256", "captured_at", "schema", "verb"}
    return {"verb": "release", "selection": body}


def test_review_only_offers_protected_targets_and_cannot_downgrade(control_backend, person):
    admin, responder = person("admin"), person("responder")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    _protect(A)
    assert agent_control_plane.suspend(B, reason="Ordinary maintenance", actor="user:responder").ok
    assert external_agents.contain("helpdesk-third")  # A gateway block is not protected isolation.
    before = revocation.shared().revoked()
    audits = control_rows()

    assert responder.post(SELECT, json=SCOPE).status_code == 403
    assert admin.post(SELECT, json=SCOPE, headers={"Origin": "https://other.example.test"}).status_code == 403
    command = _review(admin, [A])
    assert revocation.shared().revoked() == before and control_rows() == audits
    assert responder.post(APPLY, json=command).status_code == 403
    assert admin.post(APPLY, json=command, headers={"Origin": "https://other.example.test"}).status_code == 403
    legacy = responder.post(SELECT, json={"platform": "custom"})
    assert legacy.status_code == 200 and "verb" not in legacy.json()
    assert admin.post(APPLY, json={"verb": "release", "selection": legacy.json()}).status_code == 409
    assert admin.post(APPLY, json={**command, "verb": "resume"}).status_code == 409
    assert revocation.shared().revoked() == before and control_rows() == audits

    outcome = admin.post(APPLY, json=command)
    assert outcome.status_code == 200, outcome.text
    assert outcome.headers["Cache-Control"] == "private, no-store"
    assert outcome.json()["ok"] is True and outcome.json()["audit_written"] is True
    row, = outcome.json()["results"]
    assert row["principal"] == A and row["ok"] and row["audit_written"]
    assert A not in revocation.shared().revoked()
    assert revocation.shared().revoked()[B] == before[B]
    assert external_agents.containment_state("helpdesk-third") is True


def test_apply_is_bound_to_reviewing_actor_and_current_page(control_backend, person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    admin = person("admin")
    _protect(A)
    command = _review(admin, [A])
    before = revocation.shared().revoked()[A]
    roles = record_documents.at(rbac.store_path())
    bindings = json.loads(roles.read_text())
    roles.write_text(json.dumps({**bindings, "user:another-reviewer": "admin"}))
    other = person("another-reviewer")
    assert _review(other, [A])["selection"]["snapshot_sha256"] != command["selection"]["snapshot_sha256"]
    assert other.post(APPLY, json=command).status_code == 409

    @contextmanager
    def hide_page_while_waiting():
        record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"admin":false}}')
        yield

    monkeypatch.setattr(agent_control_plane_api, "reviewed_control_admission", hide_page_while_waiting)
    assert admin.post(APPLY, json=command).status_code == 403
    assert admin.post(SELECT, json=SCOPE).status_code == 403
    assert revocation.shared().revoked()[A] == before


def test_partial_release_preserves_changed_middle_target_with_signed_receipts(control_backend, person, monkeypatch):
    admin = person("admin")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    _protect(A, B, C)
    command = _review(admin, [A, B, C])
    history_before = len(control_rows())
    release = agent_control_plane.release
    newly_protected = []

    def change_after_first(principal, **kwargs):
        result = release(principal, **kwargs)
        if principal == A:
            assert agent_control_plane.contain(B, reason="New incident", actor="user:another-reviewer").ok
            newly_protected.append(revocation.shared().revoked()[B])
        return result

    monkeypatch.setattr(agent_control_plane, "release", change_after_first)
    answer = admin.post(APPLY, json=command)
    assert answer.status_code == 409, answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"
    receipt = answer.json()
    assert receipt["selection"] == command["selection"] and receipt["audit_written"] is True
    assert [(row["principal"], row["ok"], row["audit_written"]) for row in receipt["results"]] == [
        (A, True, True), (B, False, True), (C, True, True),
    ]
    assert receipt["results"][1]["code"] == "stale_selection"
    current = revocation.shared().revoked()
    assert A not in current and C not in current and current[B] == newly_protected[0]
    recent = control_rows()[history_before:]
    successful = [row for row in recent if row["verb"] == "release" and row["ok"]]
    assert [(row["principal"], row["actor"], bool(row["sig"])) for row in successful] == [(A, "user:admin", True), (C, "user:admin", True)]
    assert admin.post(APPLY, json=command).status_code == 409


@pytest.mark.parametrize("fail_verb,strict", [
    ("release", False), ("release", True), ("bulk-release", False), ("bulk-release", True),
])
def test_applied_release_with_missing_audit_is_uncertain(control_backend, person, monkeypatch, fail_verb, strict):
    admin = person("admin")
    _protect(A, B)
    command = _review(admin, [A, B])
    initial_b = revocation.shared().revoked()[B]
    audit = agent_control_plane._audit
    private = "private test signing detail"

    def refuse(verb, *args, **kwargs):
        if verb != fail_verb:
            return audit(verb, *args, **kwargs)
        if strict:
            raise AuditRefused(private)
        return False

    monkeypatch.setattr(agent_control_plane, "_audit", refuse)
    answer = admin.post(APPLY, json=command)
    assert answer.status_code == 503, answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"
    assert answer.json()["detail"]["applied"] == "unknown"
    current = revocation.shared().revoked()
    assert private not in answer.text and A not in current
    if fail_verb == "release":
        assert current[B] == initial_b  # Do not start another release after losing the audit sink.
    else:
        assert B not in current
    assert admin.post(APPLY, json=command).status_code == 409


def test_invalid_fleet_review_does_not_echo_private_input(person):
    admin = person("admin")
    value = "private invalid release selection"
    answer = admin.post(SELECT, json={"platform": "custom", "verb": value})
    assert answer.status_code == 422 and value not in answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"


def test_control_plane_disabling_mid_batch_does_not_claim_no_release(control_backend, person, monkeypatch):
    admin = person("admin")
    _protect(A, B)
    command = _review(admin, [A, B])
    release = agent_control_plane.release

    def stopped_after_first(principal, **kwargs):
        if principal == B:
            raise agent_control_plane.ControlPlaneDisabled("private switch diagnostic")
        return release(principal, **kwargs)

    monkeypatch.setattr(agent_control_plane, "release", stopped_after_first)
    result = admin.post(APPLY, json=command)
    assert result.status_code == 503 and result.json()["detail"]["applied"] == "unknown"
    assert "private switch diagnostic" not in result.text
    assert A not in revocation.shared().revoked() and revocation.shared().revoked()[B].protected
