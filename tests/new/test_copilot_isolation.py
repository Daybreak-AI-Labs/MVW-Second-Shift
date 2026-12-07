"""Signed exact-card isolation uses the native review and apply authorities."""
from __future__ import annotations

import json
import re

import pytest

from maverick import agent_control_plane, external_agents, record_documents, revocation
from maverick.audit import AuditRefused
from maverick_dashboard import ui_visibility
from tests.new import test_workspace_copilot as copilot_tests
from tests.new.test_reviewed_isolation_api import APPLY, ISOLATE, RELEASE, REVIEW, TARGET, _landed, _review
from tests.new.test_workspace_copilot import CONTROLS, control_rows, lookup

control_backend = copilot_tests.control_backend
person = copilot_tests.person
signing_key = copilot_tests.signing_key


def _selection(client, *, agent_id="helpdesk", verb="contain"):
    found = lookup(client, agent_id)
    assert found.status_code == 200, found.text
    assert found.headers["Cache-Control"] == "private, no-store"
    assert found.json()["id"] == agent_id
    selection = found.json().get("isolation")
    assert selection is not None, "an eligible signed admin must see the exact isolation selection"
    revision = selection["selection_revision"]
    assert re.fullmatch(r"[0-9a-f]{64}", revision)
    assert selection == {"principal": f"agent:{agent_id}", "verb": verb, "selection_revision": revision}
    return selection


def _proposal(client, *, verb="contain"):
    proposal = _selection(client, verb=verb)
    return {**proposal, "reason": ISOLATE["reason"]} if verb == "contain" else proposal


def test_isolation_cancel_and_exact_signed_only_round_trip(control_backend, person):
    admin = person("admin")
    proposal = _proposal(admin)
    neighbor = _selection(admin, agent_id="helpdesk-staging")
    assert proposal["selection_revision"] != neighbor["selection_revision"]
    before = control_rows()
    _review(admin, proposal)  # Abandon this review without applying.
    assert TARGET not in revocation.shared().revoked()
    assert not external_agents.containment_state("helpdesk")
    assert control_rows() == before

    confirmed = _review(admin, proposal)
    _landed(admin.post(APPLY, json=confirmed), ISOLATE)
    protected = revocation.shared().revoked()[TARGET]
    assert protected.protected and re.fullmatch(r"[0-9a-f]{32}", protected.generation)
    assert external_agents.containment_state("helpdesk") is True
    assert external_agents.containment_state("helpdesk-staging") is False
    assert "agent:helpdesk-staging" not in revocation.shared().revoked()
    assert admin.post(APPLY, json=confirmed).status_code == 409

    end = _review(admin, _proposal(admin, verb="release"))
    assert revocation.shared().revoked()[TARGET] == protected
    _landed(admin.post(APPLY, json=end), RELEASE)
    assert TARGET not in revocation.shared().revoked()
    assert external_agents.containment_state("helpdesk") is False
    assert admin.post(APPLY, json=end).status_code == 409
    assert admin.post(REVIEW, json=proposal).status_code == 409
    assert _selection(admin)["selection_revision"] != proposal["selection_revision"]
    assert [(row["verb"], row["principal"], row["actor"], bool(row["sig"]))
            for row in control_rows()[len(before):]] == [
        ("contain", TARGET, "user:admin", True), ("release", TARGET, "user:admin", True),
    ]


def test_only_protected_current_generation_can_offer_end_isolation(control_backend, person):
    admin = person("admin")
    assert admin.post(f"{CONTROLS}/suspend", json={"principal": TARGET, "reason": "Maintenance"}).status_code == 200
    assert not revocation.shared().revoked()[TARGET].protected
    assert _selection(admin)["verb"] == "contain"
    assert external_agents.contain("helpdesk-staging")
    assert _selection(admin, agent_id="helpdesk-staging")["verb"] == "contain"
    assert revocation.shared().revoked().get("agent:helpdesk-staging") is None

    _landed(admin.post(APPLY, json=_review(admin, _proposal(admin))), ISOLATE)
    end_proposal = _proposal(admin, verb="release")
    end_review = _review(admin, end_proposal)
    registry = revocation.shared()
    original = registry.revoked()[TARGET]
    registry.revoke_subtree(
        "agent:ancestor-fixture", {"agent:ancestor-fixture": [TARGET]},
        protected=True, reason="Independent incident",
    )
    replacement = registry.revoked()[TARGET]
    assert replacement.generation != original.generation
    before = control_rows()
    assert admin.post(REVIEW, json=end_proposal).status_code == 409
    assert admin.post(APPLY, json=end_review).status_code == 409
    assert registry.revoked()[TARGET] == replacement
    assert external_agents.containment_state("helpdesk") is True
    assert control_rows() == before
    _landed(admin.post(APPLY, json=_review(admin, _proposal(admin, verb="release"))), RELEASE)
    registry._write({TARGET: revocation.Revocation(TARGET, 1.0, protected=True)})
    found = lookup(admin)
    assert found.status_code == 200 and found.json().get("isolation") is None


def test_same_timestamp_replacement_rejects_selection_before_review(control_backend, person):
    admin = person("admin")
    old = _proposal(admin)
    before = control_rows()
    original = external_agents.find_enrollment("helpdesk")
    sidecar = external_agents._load_sidecar(strict=True)
    sidecar["helpdesk"]["enrollment_generation"] = "a" * 32
    external_agents._save_sidecar(sidecar)
    replaced = external_agents.find_enrollment("helpdesk")
    assert replaced["enrolled_at"] == original["enrolled_at"]
    assert replaced["enrollment_generation"] != original.get("enrollment_generation")
    assert admin.post(REVIEW, json=old).status_code == 409
    assert TARGET not in revocation.shared().revoked()
    assert control_rows() == before
    fresh = _proposal(admin)
    assert fresh["selection_revision"] != old["selection_revision"]
    _review(admin, fresh)


def test_selection_requires_signed_admin_same_origin_current_actor_and_both_pages(control_backend, person, monkeypatch):
    from maverick_dashboard import agent_control_plane_api

    admin = person("admin")
    proposal = _proposal(admin)
    command = _review(admin, proposal)
    before = control_rows()
    for role in ("viewer", "auditor", "responder", "operator"):
        other = person(role)
        found = lookup(other)
        assert found.status_code in {200, 403}
        assert found.json().get("isolation") is None
        assert other.post(REVIEW, json=proposal).status_code == 403
        assert other.post(APPLY, json=command).status_code == 403

    foreign = {"Origin": "https://foreign.example"}
    assert admin.post(REVIEW, json=proposal, headers=foreign).status_code == 403
    assert admin.post(APPLY, json=command, headers=foreign).status_code == 403
    with monkeypatch.context() as isolated:
        isolated.setattr(agent_control_plane_api, "_actor", lambda _request: "user:other-signed-admin")
        assert admin.post(REVIEW, json=proposal).status_code == 409
        assert admin.post(APPLY, json=command).status_code == 409
    visibility = record_documents.at(ui_visibility.store_path())
    for path in ("/external-agents", "/agent-control-plane"):
        visibility.write_text(json.dumps({path: {"admin": False}}))
        found = lookup(admin)
        assert found.status_code == (403 if path == "/external-agents" else 200)
        assert found.json().get("isolation") is None
        assert admin.post(REVIEW, json=proposal).status_code == 403
        assert admin.post(APPLY, json=command).status_code == 403
        if path == "/external-agents":
            _review(admin, ISOLATE)  # Native review still belongs to Agent controls.
    assert TARGET not in revocation.shared().revoked()
    assert control_rows() == before


def test_proposal_digest_rejects_target_reason_and_native_downgrade(control_backend, person):
    admin = person("admin")
    proposal = _proposal(admin)
    command = _review(admin, proposal)
    before = control_rows()
    changed = ({"principal": "agent:helpdesk-staging"}, {"reason": "A different reason"},
               {"selection_revision": "0" * 64}, {"selection_revision": None})
    for substitute in changed:
        assert admin.post(APPLY, json={**command, **substitute}).status_code == 409
    without_selection = {k: v for k, v in command.items() if k != "selection_revision"}
    assert admin.post(APPLY, json=without_selection).status_code == 409
    assert TARGET not in revocation.shared().revoked()
    assert control_rows() == before

    native = _review(admin, ISOLATE)
    assert native["review_revision"] != command["review_revision"]
    assert admin.post(APPLY, json={**native, "selection_revision": proposal["selection_revision"]}).status_code == 409
    _landed(admin.post(APPLY, json=native), ISOLATE)


def test_feature_off_and_unreadable_status_offer_no_copilot_mutation(control_backend, person, monkeypatch):
    admin = person("admin")
    proposal = _proposal(admin)
    command = _review(admin, proposal)
    before = control_rows()
    with monkeypatch.context() as isolated:
        isolated.setenv("MAVERICK_EXTERNAL_AGENTS", "0")
        assert lookup(admin).status_code == 404
        assert admin.post(REVIEW, json=proposal).status_code == 409
        assert admin.post(APPLY, json=command).status_code == 409

    private_error = "internal revocation read failed and this text is private"
    with monkeypatch.context() as isolated:
        def unreadable(*_args, **_kwargs):
            raise revocation.RevocationStoreError(private_error)

        isolated.setattr(revocation.RevocationRegistry, "revoked", unreadable)
        found = lookup(admin)
        assert found.status_code in {200, 503}
        assert found.json().get("isolation") is None
        assert private_error not in found.text
        for url, body in ((REVIEW, proposal), (APPLY, command)):
            refused = admin.post(url, json=body)
            assert refused.status_code == 503 and private_error not in refused.text
            assert refused.headers["Cache-Control"] == "private, no-store"
    assert TARGET not in revocation.shared().revoked()
    assert control_rows() == before


@pytest.mark.parametrize("strict_refusal", [False, True])
def test_selection_validation_and_uncertain_post_effect_audit_do_not_replay(
    control_backend, person, monkeypatch, strict_refusal,
):
    admin = person("admin")
    proposal = _proposal(admin)
    command = _review(admin, proposal)
    before = control_rows()
    invalid = "private malformed locator data"
    for url, body in ((REVIEW, proposal), (APPLY, command)):
        result = admin.post(url, json={**body, "selection_revision": invalid})
        assert result.status_code == 422 and invalid not in result.text
        assert result.headers["Cache-Control"] == "private, no-store"

    private_error = "internal audit sink unavailable and this text is private"

    def unavailable(*_args, **_kwargs):
        if strict_refusal:
            raise AuditRefused(private_error)
        return False

    monkeypatch.setattr(agent_control_plane, "_audit", unavailable)
    result = admin.post(APPLY, json=command)
    assert result.status_code == 503 and "may have changed" in result.text
    assert private_error not in result.text
    assert revocation.shared().revoked()[TARGET].protected
    assert external_agents.containment_state("helpdesk") is True
    assert admin.post(APPLY, json=command).status_code == 409
    assert control_rows() == before
