"""Signed Fleet Resume review, authorization and partial receipt tests."""
from __future__ import annotations

import json
from contextlib import contextmanager

import pytest

from maverick import agent_control_plane, external_agents, record_documents, revocation
from maverick_dashboard import rbac
from tests.new import test_workspace_copilot as copilot_tests
from tests.new.test_workspace_copilot import control_rows

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key

SELECT = "/api/v1/agent-control-plane/bulk/select"
APPLY = "/api/v1/agent-control-plane/bulk/actions"
SCOPE = {"platform": "custom", "verb": "resume"}
A, B, C = "agent:helpdesk", "agent:helpdesk-staging", "agent:helpdesk-third"


def _pause(*principals):
    for principal in principals:
        assert agent_control_plane.suspend(principal, reason="Ordinary maintenance", actor="user:responder").ok


def _review(client, principals):
    reply = client.post(SELECT, json=SCOPE)
    assert reply.status_code == 200, reply.text
    assert reply.headers["Cache-Control"] == "private, no-store"
    reviewed = reply.json()
    assert reviewed["principals"] == principals and reviewed["verb"] == "resume"
    assert set(reviewed) == {"tenant", "platform", "principals", "snapshot_sha256", "captured_at", "schema", "verb"}
    return {"verb": "resume", "selection": reviewed}


def test_review_is_responder_only_and_resume_cannot_use_generic_or_mixed_review(control_backend, person):
    responder, viewer = person("responder"), person("viewer")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    _pause(A)
    assert agent_control_plane.contain(B, reason="Security isolation", actor="user:admin").ok
    assert external_agents.contain("helpdesk-third")
    baseline = revocation.shared().revoked()
    audits = control_rows()
    foreign = {"Origin": "https://other.example.test"}

    assert viewer.post(SELECT, json=SCOPE).status_code == 403
    assert responder.post(SELECT, json=SCOPE, headers=foreign).status_code == 403
    command = _review(responder, [A])
    assert revocation.shared().revoked() == baseline and control_rows() == audits
    assert viewer.post(APPLY, json=command).status_code == 403
    assert responder.post(APPLY, json=command, headers=foreign).status_code == 403
    generic = responder.post(SELECT, json={"platform": "custom"})
    assert generic.status_code == 200 and "verb" not in generic.json()
    assert responder.post(APPLY, json={"verb": "resume", "selection": generic.json()}).status_code == 409
    assert responder.post(APPLY, json={**command, "verb": "suspend", "reason": "another pause"}).status_code == 409
    assert revocation.shared().revoked() == baseline and control_rows() == audits

    answer = responder.post(APPLY, json=command)
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"
    outcome = answer.json()
    assert outcome["ok"] is True and outcome["audit_written"] is True and outcome["selection"] == command["selection"]
    row, = outcome["results"]
    assert row["verb"] == "resume" and row["principal"] == A and row["ok"] is True and row["audit_written"] is True
    current = revocation.shared().revoked()
    assert A not in current and current[B] == baseline[B]
    assert external_agents.containment_state("helpdesk-third") is True


def test_review_binds_responder_and_apply_rechecks_demoted_role_after_queue(control_backend, person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    responder, operator = person("responder"), person("operator")
    _pause(A)
    command = _review(responder, [A])
    assert _review(operator, [A])["selection"]["snapshot_sha256"] != command["selection"]["snapshot_sha256"]
    assert operator.post(APPLY, json=command).status_code == 409
    before = revocation.shared().revoked()[A]

    @contextmanager
    def demote_while_waiting():
        roles = record_documents.at(rbac.store_path())
        members = json.loads(roles.read_text())
        roles.write_text(json.dumps({**members, "user:responder": "viewer"}))
        yield

    monkeypatch.setattr(agent_control_plane_api, "reviewed_control_admission", demote_while_waiting)
    assert responder.post(APPLY, json=command).status_code == 403
    assert responder.post(SELECT, json=SCOPE).status_code == 403
    assert revocation.shared().revoked()[A] == before


@pytest.mark.parametrize("change", ["pause", "pin"])
def test_exact_audited_partial_resume_keeps_the_changed_middle_target(control_backend, person, monkeypatch, tmp_path, change):
    responder = person("responder")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    _pause(A, B, C)
    command = _review(responder, [A, B, C])
    audit = agent_control_plane._audit
    history_start = len(control_rows())
    unchanged_or_replaced = []

    def renew_after_first(verb, principal, actor, ok, detail, **extra):
        wrote = audit(verb, principal, actor, ok, detail, **extra)
        if verb == "resume" and ok and principal == A:
            if change == "pause":
                assert agent_control_plane.suspend(B, reason="New pause", actor="user:operator").ok
            else:
                # No cache reset: the strict write must see new deployment policy.
                (tmp_path / "config.toml").write_text('[[agent_trust.agents]]\nid = "helpdesk-staging"\nrevoked = true\n')
            unchanged_or_replaced.append((revocation.shared().revoked()[B], external_agents.find_enrollment("helpdesk-staging")))
        return wrote

    monkeypatch.setattr(agent_control_plane, "_audit", renew_after_first)
    answer = responder.post(APPLY, json=command)
    assert answer.status_code == 409, answer.text
    receipt = answer.json()
    assert receipt["selection"] == command["selection"] and receipt["audit_written"] is True
    assert [(row["principal"], row["ok"], row["audit_written"]) for row in receipt["results"]] == [
        (A, True, True), (B, False, True), (C, True, True),
    ]
    assert receipt["results"][1]["code"] == "stale_selection"
    current = revocation.shared().revoked()
    assert A not in current and C not in current and current[B] == unchanged_or_replaced[0][0]
    assert external_agents.find_enrollment("helpdesk-staging") == unchanged_or_replaced[0][1]
    applied = [row for row in control_rows()[history_start:] if row["verb"] == "resume" and row["ok"]]
    assert [(row["principal"], row["actor"], bool(row["sig"])) for row in applied] == [
        (A, "user:responder", True), (C, "user:responder", True),
    ]
    stale = responder.post(APPLY, json=command)
    assert stale.status_code == 409 and "results" not in stale.json()


def test_audit_gap_after_first_resume_is_uncertain_and_stops_the_batch(control_backend, person, monkeypatch):
    responder = person("responder")
    _pause(A, B)
    command = _review(responder, [A, B])
    initial_b = revocation.shared().revoked()[B]
    audit = agent_control_plane._audit

    def fail_soft(verb, *args, **kwargs):
        return False if verb == "resume" else audit(verb, *args, **kwargs)

    monkeypatch.setattr(agent_control_plane, "_audit", fail_soft)
    answer = responder.post(APPLY, json=command)
    assert answer.status_code == 503 and answer.headers["Cache-Control"] == "private, no-store"
    assert answer.json()["detail"]["applied"] == "unknown"
    current = revocation.shared().revoked()
    assert A not in current and current[B] == initial_b
    assert responder.post(APPLY, json=command).status_code == 409


def test_fresh_review_cannot_lift_an_independent_admin_block(control_backend, person):
    from maverick import agent_trust

    responder, admin = person("responder"), person("admin")
    _pause(A, B)
    command = _review(responder, [A, B])
    blocked = admin.post("/api/v1/trust/agents/helpdesk-staging/revoke", json={"revoked": True})
    assert blocked.status_code == 200, blocked.text
    still_paused = revocation.shared().revoked()[B]

    assert responder.post(APPLY, json=command).status_code == 409
    fresh = _review(responder, [A])
    result = responder.post(APPLY, json=fresh)
    assert result.status_code == 200, result.text
    assert revocation.shared().revoked()[B] == still_paused and agent_trust.lookup("helpdesk-staging").revoked
