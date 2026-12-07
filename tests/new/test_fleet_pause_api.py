"""Signed API tests for exact Fleet Pause reviews and partial results."""
from __future__ import annotations

from contextlib import contextmanager

from maverick import agent_control_plane, agent_trust, external_agents, record_documents, revocation
from maverick_dashboard import ui_visibility
from tests.new import test_workspace_copilot as copilot_tests
from tests.new.test_workspace_copilot import control_rows

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key

SELECT = "/api/v1/agent-control-plane/bulk/select"
APPLY = "/api/v1/agent-control-plane/bulk/actions"
SCOPE = {"platform": "custom", "verb": "suspend"}
REASON = "Review the overnight activity"
A, B, C = "agent:helpdesk", "agent:helpdesk-staging", "agent:helpdesk-third"


def _review(responder, expected, reason=REASON):
    response = responder.post(SELECT, json={**SCOPE, "reason": reason})
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    selection = response.json()
    assert selection["principals"] == expected and selection["verb"] == "suspend"
    assert set(selection) == {"tenant", "platform", "principals", "snapshot_sha256", "captured_at", "schema", "verb"}
    assert reason.strip() not in response.text
    return {"verb": "suspend", "selection": selection, "reason": reason.strip()}


def test_responder_reviews_exact_active_targets_and_reason_before_any_pause(control_backend, person):
    responder, admin, viewer = person("responder"), person("admin"), person("viewer")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    assert admin.post("/api/v1/trust/agents/helpdesk-staging/revoke", json={"revoked": True}).status_code == 200
    assert agent_control_plane.contain(C, reason="Protected incident", actor="user:admin").ok
    before = revocation.shared().revoked()
    audit_before = control_rows()
    foreign = {"Origin": "https://other.example.test"}

    assert viewer.post(SELECT, json={**SCOPE, "reason": REASON}).status_code == 403
    assert responder.post(SELECT, json={**SCOPE, "reason": REASON}, headers=foreign).status_code == 403
    command = _review(responder, [A], "  " + REASON + "  ")
    assert revocation.shared().revoked() == before and control_rows() == audit_before
    assert viewer.post(APPLY, json=command).status_code == 403
    assert responder.post(APPLY, json=command, headers=foreign).status_code == 403
    generic = responder.post(SELECT, json={"platform": "custom"})
    assert generic.status_code == 200 and "verb" not in generic.json()
    assert responder.post(APPLY, json={**command, "selection": generic.json()}).status_code == 409
    assert responder.post(APPLY, json={**command, "reason": "A different reason"}).status_code == 409
    assert responder.post(APPLY, json={**command, "verb": "resume", "reason": None}).status_code == 409
    assert responder.post(APPLY, json={**command, "release_after_seconds": 60, "idempotency_key": "not-a-timer"}).status_code == 422
    assert revocation.shared().revoked() == before and control_rows() == audit_before

    outcome = responder.post(APPLY, json=command)
    assert outcome.status_code == 200, outcome.text
    assert outcome.headers["Cache-Control"] == "private, no-store" and REASON not in outcome.text
    receipt = outcome.json()
    assert receipt["ok"] is True and receipt["audit_written"] is True and receipt["selection"] == command["selection"]
    row, = receipt["results"]
    assert row["verb"] == "suspend" and row["principal"] == A and row["ok"] is True and row["audit_written"] is True
    current = revocation.shared().revoked()
    assert A in current and not current[A].protected and REASON in current[A].reason
    assert B not in current and agent_trust.lookup("helpdesk-staging").revoked
    assert current[C] == before[C] and agent_control_plane.timeboxed_containments() == []


def test_pause_review_binds_responder_and_checks_page_after_admission(control_backend, person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    responder, operator = person("responder"), person("operator")
    command = _review(responder, [A, B])
    assert _review(operator, [A, B])["selection"]["snapshot_sha256"] != command["selection"]["snapshot_sha256"]
    assert operator.post(APPLY, json=command).status_code == 409

    @contextmanager
    def hide_page_while_waiting():
        record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"responder":false}}')
        yield

    monkeypatch.setattr(agent_control_plane_api, "reviewed_control_admission", hide_page_while_waiting)
    assert responder.post(APPLY, json=command).status_code == 403
    assert responder.post(SELECT, json={**SCOPE, "reason": REASON}).status_code == 403
    assert revocation.shared().revoked() == {}


def test_partial_pause_preserves_newer_isolation_and_only_its_own_pauses_are_resumable(control_backend, person, monkeypatch):
    responder = person("responder")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    command = _review(responder, [A, B, C])
    audit = agent_control_plane._audit
    start = len(control_rows())
    protected = []

    def isolate_after_first(verb, principal, actor, ok, detail, **extra):
        wrote = audit(verb, principal, actor, ok, detail, **extra)
        if verb == "suspend" and ok and principal == A:
            assert agent_control_plane.contain(B, reason="New incident", actor="user:admin").ok
            protected.append((revocation.shared().revoked()[B], external_agents.find_enrollment("helpdesk-staging")))
        return wrote

    monkeypatch.setattr(agent_control_plane, "_audit", isolate_after_first)
    answer = responder.post(APPLY, json=command)
    assert answer.status_code == 409, answer.text
    receipt = answer.json()
    assert receipt["selection"] == command["selection"] and receipt["audit_written"] is True
    assert [(row["principal"], row["ok"], row["audit_written"]) for row in receipt["results"]] == [
        (A, True, True), (B, False, True), (C, True, True),
    ]
    assert receipt["results"][1]["code"] == "stale_selection"
    current = revocation.shared().revoked()
    assert A in current and C in current and current[B] == protected[0][0] and current[B].protected
    assert external_agents.find_enrollment("helpdesk-staging") == protected[0][1]
    applied = [row for row in control_rows()[start:] if row["verb"] == "suspend" and row["ok"]]
    assert [(row["principal"], row["actor"], bool(row["sig"])) for row in applied] == [
        (A, "user:responder", True), (C, "user:responder", True),
    ]
    followup = responder.post(SELECT, json={"platform": "custom", "verb": "resume"})
    assert followup.status_code == 200 and followup.json()["principals"] == [A, C]
    assert agent_control_plane.timeboxed_containments() == []


def test_invalid_reason_is_private_on_review_and_apply(person):
    responder = person("responder")
    command = _review(responder, [A, B])
    fake_key = "sk-proj-" + "this-is-an-example-key-for-tests"
    for reason in ("  ", "Text\nwith a control character", fake_key, "x" * 501):
        for route, payload in ((SELECT, SCOPE), (APPLY, command)):
            response = responder.post(route, json={**payload, "reason": reason})
            assert response.status_code == 422, response.text
            assert response.headers["Cache-Control"] == "private, no-store"
            assert fake_key not in response.text and "x" * 501 not in response.text
    assert revocation.shared().revoked() == {}


def test_audit_uncertainty_after_one_pause_stops_before_next_target(control_backend, person, monkeypatch):
    responder = person("responder")
    command = _review(responder, [A, B])
    audit = agent_control_plane._audit

    def refuse(verb, *args, **kwargs):
        return False if verb == "suspend" else audit(verb, *args, **kwargs)

    monkeypatch.setattr(agent_control_plane, "_audit", refuse)
    answer = responder.post(APPLY, json=command)
    assert answer.status_code == 503 and answer.headers["Cache-Control"] == "private, no-store"
    assert answer.json()["detail"]["applied"] == "unknown"
    current = revocation.shared().revoked()
    assert A in current and B not in current
    assert responder.post(APPLY, json=command).status_code == 409
