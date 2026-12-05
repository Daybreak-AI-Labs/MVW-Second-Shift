"""Signed API tests for exact immediate and timed Fleet Isolate reviews."""
from __future__ import annotations

import json
from contextlib import contextmanager

import pytest

from maverick import agent_control_plane, agent_trust, external_agents, record_documents, revocation
from maverick_dashboard import rbac, ui_visibility
from tests.new import test_workspace_copilot as copilot_tests
from tests.new.test_workspace_copilot import control_rows

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key

SELECT = "/api/v1/agent-control-plane/bulk/select"
APPLY = "/api/v1/agent-control-plane/bulk/actions"
SCOPE = {"platform": "custom", "verb": "contain"}
REASON = "Investigate activity from the reviewed group"
TIMED = {"release_after_seconds": 60, "idempotency_key": "example-fleet-timer"}
A, B, C = "agent:helpdesk", "agent:helpdesk-staging", "agent:helpdesk-third"


def _review(admin, expected, *, reason=REASON, timed=False):
    request = {**SCOPE, "reason": reason, **(TIMED if timed else {})}
    answer = admin.post(SELECT, json=request)
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"
    selection = answer.json()
    assert selection["verb"] == "contain" and selection["principals"] == expected
    assert set(selection) == {"tenant", "platform", "principals", "snapshot_sha256", "captured_at", "schema", "verb"}
    assert reason.strip() not in answer.text and TIMED["idempotency_key"] not in answer.text
    return {"verb": "contain", "reason": reason.strip(), "selection": selection, **(TIMED if timed else {})}


def test_immediate_isolate_requires_exact_admin_review_and_creates_no_schedule(control_backend, person):
    admin, responder = person("admin"), person("responder")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    assert agent_control_plane.suspend(B, reason="Ordinary operator pause", actor="user:responder").ok
    assert external_agents.contain("helpdesk-third")
    before = revocation.shared().revoked()
    audits = control_rows()
    foreign = {"Origin": "https://other.example.test"}

    assert responder.post(SELECT, json={**SCOPE, "reason": REASON}).status_code == 403
    assert admin.post(SELECT, json={**SCOPE, "reason": REASON}, headers=foreign).status_code == 403
    command = _review(admin, [A], reason="  " + REASON + "  ")
    assert control_rows() == audits and revocation.shared().revoked() == before
    assert responder.post(APPLY, json=command).status_code == 403
    assert admin.post(APPLY, json=command, headers=foreign).status_code == 403
    assert admin.post(APPLY, json={**command, "reason": "A different reason"}).status_code == 409
    assert admin.post(APPLY, json={**command, **TIMED}).status_code == 409
    generic = admin.post(SELECT, json={"platform": "custom"})
    assert generic.status_code == 200 and "verb" not in generic.json()
    assert admin.post(APPLY, json={**command, "selection": generic.json()}).status_code == 409
    assert control_rows() == audits and revocation.shared().revoked() == before

    reply = admin.post(APPLY, json=command)
    assert reply.status_code == 200, reply.text
    receipt = reply.json()
    assert receipt["selection"] == command["selection"] and receipt["ok"] and receipt["audit_written"]
    row, = receipt["results"]
    assert row["principal"] == A and row["ok"] and row["audit_written"]
    assert "release_after_seconds" not in receipt and "release_scheduled" not in row
    current = revocation.shared().revoked()
    assert current[A].protected and REASON in current[A].reason and current[B] == before[B]
    assert external_agents.containment_state("helpdesk-third") is True
    assert agent_control_plane.timeboxed_containments() == []


def test_timed_review_binds_mode_duration_key_and_current_page(control_backend, person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    admin = person("admin")
    record_documents.at(rbac.store_path()).write_text(json.dumps({**rbac.list_users(), "user:other-admin": "admin"}))
    other_admin = person("other-admin")
    command = _review(admin, [A, B], timed=True)
    assert _review(other_admin, [A, B], timed=True)["selection"]["snapshot_sha256"] != command["selection"]["snapshot_sha256"]
    assert other_admin.post(APPLY, json=command).status_code == 409
    for change in ({"release_after_seconds": 180}, {"idempotency_key": "other-command"}, {"reason": "Other reason"}):
        assert admin.post(APPLY, json={**command, **change}).status_code == 409
    immediate = {key: value for key, value in command.items() if key not in TIMED}
    assert admin.post(APPLY, json=immediate).status_code == 409
    assert agent_control_plane.timeboxed_containments() == [] and revocation.shared().revoked() == {}

    @contextmanager
    def hide_page_while_waiting():
        record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"admin":false}}')
        yield

    monkeypatch.setattr(agent_control_plane_api, "reviewed_control_admission", hide_page_while_waiting)
    assert admin.post(APPLY, json=command).status_code == 403
    assert agent_control_plane.timeboxed_containments() == [] and revocation.shared().revoked() == {}


def test_timed_partial_never_schedules_an_independently_blocked_target(control_backend, person, monkeypatch):
    admin = person("admin")
    external_agents.enroll("helpdesk-third", "custom", description="Help desk")
    command = _review(admin, [A, B, C], timed=True)
    audit = agent_control_plane._audit
    changed = []

    def block_after_first(verb, principal, actor, ok, detail, **extra):
        wrote = audit(verb, principal, actor, ok, detail, **extra)
        if verb == "timebox-contain" and principal == A and ok:
            with revocation.shared().containment_authority(B):
                external_agents.advance_control_generation("helpdesk-staging")
                assert agent_trust.set_revoked("helpdesk-staging", True, actor="user:another-admin")
                changed.append(external_agents.find_enrollment("helpdesk-staging"))
        return wrote

    monkeypatch.setattr(agent_control_plane, "_audit", block_after_first)
    started = len(control_rows())
    answer = admin.post(APPLY, json=command)
    assert answer.status_code == 409, answer.text
    body = answer.json()
    assert body["selection"] == command["selection"] and body["audit_written"] is True
    assert body["release_after_seconds"] == 60 and TIMED["idempotency_key"] not in answer.text
    assert [(row["principal"], row["ok"], row["release_scheduled"], row["audit_written"]) for row in body["results"]] == [
        (A, True, True, True), (B, False, False, True), (C, True, True, True),
    ]
    assert body["results"][1]["code"] == "stale_selection"
    current = revocation.shared().revoked()
    assert current[A].protected and current[C].protected and B not in current
    assert external_agents.find_enrollment("helpdesk-staging") == changed[0]
    assert agent_trust.lookup("helpdesk-staging").revoked
    scheduled = agent_control_plane.timeboxed_containments()
    assert {row["principal"] for row in scheduled} == {A, C}
    assert all(row["status"] == "scheduled" and row["generation"] == current[row["principal"]].generation for row in scheduled)
    successful = [row for row in control_rows()[started:] if row["verb"] == "timebox-contain" and row["ok"]]
    assert [(row["principal"], row["actor"], bool(row["sig"])) for row in successful] == [(A, "user:admin", True), (C, "user:admin", True)]
    assert admin.post(APPLY, json=command).status_code == 409
    assert agent_control_plane.timeboxed_containments() == scheduled


def test_validation_with_a_timer_never_returns_private_reason_or_key(person):
    admin = person("admin")
    command = _review(admin, [A, B], timed=True)
    fake_key = "sk-proj-" + "this-is-an-example-key-for-tests"
    invalid = [
        {"reason": fake_key}, {"reason": "x" * 463}, {"reason": "Text\nwith control character"},
        {"release_after_seconds": None}, {"idempotency_key": "invalid key space"},
    ]
    for change in invalid:
        for route, payload in ((SELECT, {**SCOPE, **TIMED, "reason": REASON}), (APPLY, command)):
            result = admin.post(route, json={**payload, **change})
            assert result.status_code == 422, result.text
            assert result.headers["Cache-Control"] == "private, no-store"
            assert fake_key not in result.text and "x" * 463 not in result.text and "invalid key space" not in result.text
    assert agent_control_plane.timeboxed_containments() == [] and revocation.shared().revoked() == {}


@pytest.mark.parametrize("timed", [False, True])
def test_missing_leaf_audit_is_uncertain_without_trying_the_next_isolate(control_backend, person, monkeypatch, timed):
    admin = person("admin")
    command = _review(admin, [A, B], timed=timed)
    audit = agent_control_plane._audit

    def refuse(verb, *args, **kwargs):
        return False if verb == "contain" else audit(verb, *args, **kwargs)

    monkeypatch.setattr(agent_control_plane, "_audit", refuse)
    answer = admin.post(APPLY, json=command)
    assert answer.status_code == 503 and answer.headers["Cache-Control"] == "private, no-store"
    assert answer.json()["detail"]["applied"] == "unknown"
    current = revocation.shared().revoked()
    assert current[A].protected and B not in current
    assert admin.post(APPLY, json=command).status_code == 409
    if timed:
        schedules = agent_control_plane.timeboxed_containments()
        assert all(row["status"] != "scheduled" for row in schedules)
        assert agent_control_plane.sweep_timeboxed_releases(now=10**10) == []
        assert revocation.shared().revoked() == current


def test_replayed_timed_receipt_must_still_match_the_saved_isolations(control_backend, person):
    admin = person("admin")
    command = _review(admin, [A, B], reason="r" * 462, timed=True)
    reply = admin.post(APPLY, json=command)
    assert reply.status_code == 200, reply.text
    assert [row["release_scheduled"] for row in reply.json()["results"]] == [True, True]
    protected = revocation.shared().revoked()
    schedules = agent_control_plane.timeboxed_containments()
    projected = admin.get("/api/v1/agent-control-plane/timeboxes")
    assert projected.status_code == 200 and projected.headers["Cache-Control"] == "private, no-store"
    assert {row["principal"] for row in projected.json()["items"]} == {A, B}
    assert all(str(row[field]) not in projected.text for row in schedules
               for field in ("fleet_root_sha256", "fleet_review_sha256", "fleet_release_identity"))
    replay = admin.post(APPLY, json=command)
    assert replay.status_code == 200, replay.text
    assert all(row["release_scheduled"] is True and row["detail"].startswith("Already isolated.")
               for row in replay.json()["results"])
    assert revocation.shared().revoked() == protected and agent_control_plane.timeboxed_containments() == schedules

    reviewed_release = admin.post(SELECT, json={"platform": "custom", "verb": "release"})
    assert reviewed_release.status_code == 200, reviewed_release.text
    ended = admin.post(APPLY, json={"verb": "release", "selection": reviewed_release.json()})
    assert ended.status_code == 200, ended.text
    retained = agent_control_plane.timeboxed_containments()
    stale = admin.post(APPLY, json=command)
    assert stale.status_code == 409 and "results" not in stale.json()
    assert agent_control_plane.timeboxed_containments() == retained and not revocation.shared().revoked()


def test_due_release_keeps_a_deployment_block_added_between_targets(control_backend, person, monkeypatch, tmp_path):
    admin = person("admin")
    command = _review(admin, [A, B], timed=True)
    initial = admin.post(APPLY, json=command)
    assert initial.status_code == 200, initial.text
    protected = revocation.shared().revoked()
    schedules = agent_control_plane.timeboxed_containments()
    audit = agent_control_plane._audit
    sweep = agent_control_plane.sweep_timeboxed_releases

    def pin_after_first(verb, principal, actor, ok, detail, **extra):
        wrote = audit(verb, principal, actor, ok, detail, **extra)
        if verb == "timebox-release" and principal == A and ok:
            (tmp_path / "config.toml").write_text('[[agent_trust.agents]]\nid = "helpdesk-staging"\nrevoked = true\n')
        return wrote

    monkeypatch.setattr(agent_control_plane, "_audit", pin_after_first)
    monkeypatch.setattr(agent_control_plane, "sweep_timeboxed_releases",
                        lambda **options: sweep(now=max(row["release_at"] for row in schedules) + 1, **options))
    response = admin.post("/api/v1/agent-control-plane/timeboxes/sweep")
    assert response.status_code == 200, response.text
    assert response.json()["summary"] == {"released": 1, "already_ended": 0, "superseded": 1}
    assert response.json()["items"][1]["detail"] == "The isolation or its controls changed. No release was applied."
    assert revocation.shared().revoked() == {B: protected[B]}
    assert agent_trust.lookup("helpdesk-staging").revoked
    assert {row["principal"]: row["status"] for row in agent_control_plane.timeboxed_containments()} == {
        A: "released", B: "superseded",
    }
