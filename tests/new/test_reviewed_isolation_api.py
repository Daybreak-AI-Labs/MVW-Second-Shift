"""Exact, role-bound native isolation reviews against signed dashboard sessions."""
from __future__ import annotations

import re
from types import SimpleNamespace

import pytest

from maverick import agent_control_plane, agent_trust, external_agents, record_documents, revocation
from maverick.audit import AuditRefused
from maverick_dashboard import ui_visibility
from tests.new import test_workspace_copilot as copilot_tests
from tests.new.test_workspace_copilot import CONTROLS, control_rows

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key

REVIEW = f"{CONTROLS}/isolation-review"
APPLY = f"{CONTROLS}/isolation-apply"
TARGET = "agent:helpdesk"
ISOLATE = {"principal": TARGET, "verb": "contain", "reason": "Review suspicious behavior"}
RELEASE = {"principal": TARGET, "verb": "release"}


def _review(client, proposal):
    response = client.post(REVIEW, json=proposal)
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == "private, no-store"
    revision = response.json()["review_revision"]
    assert re.fullmatch(r"[a-f0-9]{64}", revision)
    assert response.json() == {"principal": proposal["principal"], "verb": proposal["verb"],
                               "review_revision": revision}
    return {**proposal, "review_revision": revision}


def _landed(response, proposal):
    assert response.status_code == 200, response.text
    assert response.json() == {"principal": proposal["principal"], "verb": proposal["verb"],
                               "ok": True, "audit_written": True}


def test_isolation_review_is_read_only_exact_and_old_review_dies_after_full_cycle(control_backend, person):
    admin = person("admin")
    before = control_rows()
    isolation = _review(admin, ISOLATE)
    assert TARGET not in revocation.shared().revoked() and control_rows() == before
    _landed(admin.post(APPLY, json=isolation), ISOLATE)
    protected = revocation.shared().revoked()[TARGET]
    assert protected.protected and protected.generation
    assert external_agents.containment_state("helpdesk") is True
    assert external_agents.containment_state("helpdesk-staging") is False
    assert "agent:helpdesk-staging" not in revocation.shared().revoked()
    assert person("responder").post(f"{CONTROLS}/resume", json={"principal": TARGET}).status_code == 409
    release = _review(admin, RELEASE)
    assert revocation.shared().revoked()[TARGET] == protected
    _landed(admin.post(APPLY, json=release), RELEASE)
    assert TARGET not in revocation.shared().revoked()
    assert external_agents.containment_state("helpdesk") is False
    assert admin.post(APPLY, json=isolation).status_code == 409
    assert admin.post(APPLY, json=release).status_code == 409
    changed = [row for row in control_rows()[len(before):] if row["verb"] in {"contain", "release"}]
    assert [(row["verb"], row["actor"], row["principal"], bool(row["sig"])) for row in changed] == [
        ("contain", "user:admin", TARGET, True), ("release", "user:admin", TARGET, True),
    ]


def test_release_cannot_apply_to_a_newer_isolation_or_to_an_ordinary_pause(control_backend, person):
    admin = person("admin")
    pause = {"principal": TARGET, "reason": "Ordinary maintenance"}
    assert admin.post(f"{CONTROLS}/suspend", json=pause).status_code == 200
    assert admin.post(REVIEW, json=RELEASE).status_code == 409
    assert not revocation.shared().revoked()[TARGET].protected
    _landed(admin.post(APPLY, json=_review(admin, ISOLATE)), ISOLATE)
    old = _review(admin, RELEASE)
    refresh = admin.post(f"{CONTROLS}/contain", json={"principal": TARGET, "reason": "New incident"})
    assert refresh.status_code == 200 and refresh.json()["ok"], refresh.text
    newer = revocation.shared().revoked()[TARGET]
    before = control_rows()
    assert admin.post(APPLY, json=old).status_code == 409
    assert revocation.shared().revoked()[TARGET] == newer and control_rows() == before
    _landed(admin.post(APPLY, json=_review(admin, RELEASE)), RELEASE)


def test_roster_distinguishes_trust_only_gateway_block_and_protected_isolation(control_backend, person):
    admin = person("admin")
    agent_trust.put_agent({"id": "trust-only", "direction": "both", "max_risk": "low"})
    assert external_agents.contain("helpdesk") is True

    def rows():
        result = admin.get(f"{CONTROLS.removesuffix('/principals')}/agents")
        assert result.status_code == 200, result.text
        return {row["principal"]: row for row in result.json()["items"]}

    records = rows()
    assert records["agent:trust-only"]["enrolled_outside_agent"] is False
    assert records[TARGET]["enrolled_outside_agent"] is True
    assert records[TARGET]["contained"] is True and records[TARGET]["protected_containment"] is False
    legacy = {"principal": "agent:trust-only", "reason": "Retain native trust-only controls", "unenrolled_only": True}
    assert admin.post(f"{CONTROLS}/contain", headers={"Origin": "https://foreign.example"}, json=legacy).status_code == 403
    assert admin.post(f"{CONTROLS}/contain", json=legacy).json()["ok"] is True
    release = {"principal": legacy["principal"], "unenrolled_only": True}
    assert admin.post(f"{CONTROLS}/release", json=release).json()["ok"] is True
    assert admin.post(f"{CONTROLS}/contain", json={**legacy, "principal": TARGET}).status_code == 409
    assert admin.post(f"{CONTROLS}/release", json={**release, "principal": TARGET}).status_code == 409
    unknown = "agent:no-such-trust-row"
    assert admin.post(f"{CONTROLS}/contain", json={**legacy, "principal": unknown}).status_code == 409
    assert unknown not in revocation.shared().revoked()
    assert admin.post(REVIEW, json=RELEASE).status_code == 409
    _landed(admin.post(APPLY, json=_review(admin, ISOLATE)), ISOLATE)
    assert rows()[TARGET]["protected_containment"] is True
    _landed(admin.post(APPLY, json=_review(admin, RELEASE)), RELEASE)
    assert rows()[TARGET]["contained"] is False


def test_active_enrolled_agent_has_only_one_authoritative_roster_row(person, monkeypatch):
    client = person("admin")
    goals = [SimpleNamespace(execution_principal=TARGET), SimpleNamespace(execution_principal="user:operator")]
    monkeypatch.setattr("maverick.world_model.open_world", lambda: SimpleNamespace(list_goals=lambda **_kw: goals))
    base = CONTROLS.removesuffix("/principals")
    result = client.get(f"{base}/snapshot")
    assert result.status_code == 200, result.text
    items = result.json()["agents"]["items"]
    outside, = [item for item in items if item["principal"] == TARGET]
    assert outside["kind"] == "external" and outside["enrolled_outside_agent"] is True
    assert outside["running_goals"] == 1
    person_row, = [item for item in items if item["principal"] == "user:operator"]
    assert person_row["kind"] == "native" and person_row["running_goals"] == 1


def test_native_isolation_stays_available_when_the_gateway_is_off(control_backend, person, monkeypatch):
    admin = person("admin")
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "0")
    assert external_agents.enabled() is False
    _landed(admin.post(APPLY, json=_review(admin, ISOLATE)), ISOLATE)
    assert revocation.shared().revoked()[TARGET].protected
    _landed(admin.post(APPLY, json=_review(admin, RELEASE)), RELEASE)
    assert TARGET not in revocation.shared().revoked()


def test_review_binds_actor_proposal_enrollment_and_current_access(person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    admin = person("admin")
    command = _review(admin, ISOLATE)
    before = control_rows()
    for role in ("viewer", "auditor", "responder", "operator"):
        client = person(role)
        assert client.post(REVIEW, json=ISOLATE).status_code == 403
        assert client.post(APPLY, json=command).status_code == 403
    with monkeypatch.context() as isolated:
        isolated.setattr(agent_control_plane_api, "_actor", lambda _request: "user:other-signed-admin")
        assert admin.post(APPLY, json=command).status_code == 409
    foreign = {"Origin": "https://foreign.example"}
    assert admin.post(REVIEW, json=ISOLATE, headers=foreign).status_code == 403
    assert admin.post(APPLY, json=command, headers=foreign).status_code == 403
    changed = [{"principal": "agent:helpdesk-staging"}, {"reason": "Different proposed reason"}]
    for field in changed:
        assert admin.post(APPLY, json={**command, **field}).status_code == 409
    sidecar = external_agents._load_sidecar(strict=True)
    sidecar["helpdesk"]["enrollment_generation"] = "a" * 32
    external_agents._save_sidecar(sidecar)
    assert admin.post(APPLY, json=command).status_code == 409
    fresh = _review(admin, ISOLATE)
    record_documents.at(ui_visibility.store_path()).write_text('{"/agent-control-plane":{"admin":false}}')
    assert admin.post(APPLY, json=fresh).status_code == 403
    assert TARGET not in revocation.shared().revoked() and control_rows() == before


def test_invalid_review_and_audit_diagnostics_are_not_reflected(person):
    client = person("admin")
    private_value = "don't echo this request input"
    for url, body in [(REVIEW, {**ISOLATE, "verb": private_value}),
                      (APPLY, {**ISOLATE, "review_revision": private_value}),
                      (REVIEW, {**RELEASE, "reason": private_value}),
                      (REVIEW, {**ISOLATE, "principal": private_value}),
                      (REVIEW, {**ISOLATE, "reason": "  "})]:
        result = client.post(url, json=body)
        assert result.status_code == 422 and private_value not in result.text, result.text
        assert "no-store" in result.headers["Cache-Control"]


@pytest.mark.parametrize("refuse", [False, True])
def test_applied_isolation_without_terminal_audit_is_uncertain_and_not_replayed(control_backend, person, monkeypatch, refuse):
    client = person("admin")
    before = control_rows()
    command = _review(client, ISOLATE)

    def refuse_audit(*_args, **_kwargs):
        if refuse:
            raise AuditRefused("private signing diagnostic")
        return False

    monkeypatch.setattr(agent_control_plane, "_audit", refuse_audit)
    result = client.post(APPLY, json=command)
    assert result.status_code == 503 and "may have changed" in result.text
    assert "private signing diagnostic" not in result.text
    assert revocation.shared().revoked()[TARGET].protected
    assert client.post(APPLY, json=command).status_code == 409
    assert control_rows() == before
