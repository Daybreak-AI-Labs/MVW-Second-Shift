"""Signed tests for inspecting and manually running scheduled isolation releases."""
from __future__ import annotations

from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from maverick import agent_control_plane, external_agents, record_documents, revocation
from maverick.audit import AuditRefused
from maverick_dashboard import ui_visibility
from tests.new import test_workspace_copilot as copilot_tests

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key

BASE = "/api/v1/agent-control-plane"
LIST = BASE + "/timeboxes"
SWEEP = LIST + "/sweep"
ARM = BASE + "/principals/contain-timeboxed"
TARGET = "agent:helpdesk"
NEIGHBOR = "agent:helpdesk-staging"


def _arm(admin, principal=TARGET):
    answer = admin.post(ARM, json={"principal": principal, "reason": "Temporary investigation",
                                 "release_after_seconds": 60, "idempotency_key": "timer-" + principal})
    assert answer.status_code == 200, answer.text
    assert answer.json()["status"] == "scheduled"
    return answer.json()["release_at"]


def _at(monkeypatch, now):
    monkeypatch.setattr(agent_control_plane, "time", SimpleNamespace(time=lambda: now))


def test_schedule_permissions_origin_and_server_clock(control_backend, person, monkeypatch):
    admin = person("admin")
    auditor = person("auditor")
    viewer = person("viewer")
    foreign = {"Origin": "https://other.example.test"}
    assert admin.post(ARM, headers=foreign, json={"principal": TARGET, "reason": "Temporary investigation",
                                                 "release_after_seconds": 60, "idempotency_key": "foreign"}).status_code == 403
    deadline = _arm(admin)
    _at(monkeypatch, deadline - 1)

    assert viewer.get(LIST).status_code == 403
    visible = auditor.get(LIST)
    assert visible.status_code == 200 and visible.headers["Cache-Control"] == "private, no-store"
    entry, = visible.json()["items"]
    assert entry["principal"] == TARGET and entry["release_at"] == deadline and entry["status"] == "scheduled"
    assert "reason_sha256" not in entry and "idempotency_sha256" not in entry
    assert auditor.post(SWEEP).status_code == 403
    assert admin.post(SWEEP, headers=foreign).status_code == 403
    assert admin.post(SWEEP, params={"now": deadline + 60}, json={"now": deadline + 60}).json() == {
        "items": [], "count": 0,
    }
    assert revocation.shared().revoked()[TARGET].protected

    record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"admin":false,"auditor":false}}')
    assert admin.post(SWEEP).status_code == 403
    assert auditor.get(LIST).status_code == 403
    assert revocation.shared().revoked()[TARGET].protected


def test_sweep_reports_retained_newer_isolation_and_releases_other_due_schedule(control_backend, person, monkeypatch):
    admin = person("admin")
    deadline = max(_arm(admin), _arm(admin, NEIGHBOR))
    assert agent_control_plane.contain(TARGET, reason="Separate incident", actor="user:other-admin").ok
    original = revocation.shared().revoked()[TARGET]
    _at(monkeypatch, deadline + 1)

    outcome = admin.post(SWEEP)
    assert outcome.status_code == 200, outcome.text
    assert outcome.headers["Cache-Control"] == "private, no-store"
    body = outcome.json()
    assert body["count"] == 2
    assert body["summary"] == {"released": 1, "already_ended": 0, "superseded": 1}
    entries = {row["principal"]: row for row in body["items"]}
    assert entries[TARGET]["code"] == "superseded" and entries[TARGET]["audit_written"] is True
    assert entries[NEIGHBOR]["ok"] is True and entries[NEIGHBOR]["audit_written"] is True
    assert revocation.shared().revoked()[TARGET] == original
    assert NEIGHBOR not in revocation.shared().revoked()
    assert external_agents.containment_state("helpdesk-staging") is False
    assert admin.post(SWEEP).json() == {"items": [], "count": 0}


def test_invalid_schedule_request_does_not_echo_private_input(person):
    admin = person("admin")
    invalid = "private invalid case reference"
    scheduled = {"principal": TARGET, "reason": "Temporary investigation", "release_after_seconds": 60,
                 "idempotency_key": "valid-case"}
    result = admin.post(ARM, json={**scheduled, "idempotency_key": invalid})
    assert result.status_code == 422 and invalid not in result.text
    assert result.headers["Cache-Control"] == "private, no-store"
    fake_key = "sk-proj-" + "this-is-an-example-key-for-tests"
    for unsafe_reason in (fake_key, "Reason with\ncontrol character"):
        result = admin.post(ARM, json={**scheduled, "reason": unsafe_reason})
        assert result.status_code == 422 and unsafe_reason not in result.text
        assert result.headers["Cache-Control"] == "private, no-store"
    assert TARGET not in revocation.shared().revoked()


def test_sweep_rechecks_page_permission_after_waiting_for_admission(control_backend, person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    admin = person("admin")
    _at(monkeypatch, _arm(admin) + 1)

    @contextmanager
    def admission_with_new_visibility():
        record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"admin":false}}')
        yield

    monkeypatch.setattr(agent_control_plane_api, "reviewed_control_admission", admission_with_new_visibility)
    assert admin.post(SWEEP).status_code == 403
    assert revocation.shared().revoked()[TARGET].protected


@pytest.mark.parametrize("strict_refusal", [False, True])
def test_post_write_timebox_audit_gap_is_uncertain_not_success(control_backend, person, monkeypatch, strict_refusal):
    admin = person("admin")
    _at(monkeypatch, _arm(admin) + 1)
    audit = agent_control_plane._audit
    private_diagnostic = "private signing diagnostic"

    def fail_terminal_audit(verb, *args, **kwargs):
        if verb == "timebox-release":
            if strict_refusal:
                raise AuditRefused(private_diagnostic)
            return False
        return audit(verb, *args, **kwargs)

    monkeypatch.setattr(agent_control_plane, "_audit", fail_terminal_audit)
    outcome = admin.post(SWEEP)
    assert outcome.status_code == 503, outcome.text
    assert outcome.headers["Cache-Control"] == "private, no-store"
    assert outcome.json()["detail"]["applied"] == "unknown"
    assert private_diagnostic not in outcome.text
    assert TARGET not in revocation.shared().revoked()
    assert external_agents.containment_state("helpdesk") is False
    assert admin.post(SWEEP).json() == {"items": [], "count": 0}
