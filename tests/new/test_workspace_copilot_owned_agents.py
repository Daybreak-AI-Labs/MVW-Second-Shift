"""Copilot opens only the exact current card a signed person owns in My agents."""
from __future__ import annotations

import json
import logging

import pytest

from maverick import agent_owners, agent_trust, external_agents, record_documents
from maverick_dashboard import ui_visibility
from tests.new import test_my_agents_page as owner_page
from tests.new.test_workspace_copilot_loading import Shell

signing_key = owner_page.signing_key
installation = owner_page.installation
app = owner_page.app
person = owner_page.person

API = "/api/v1/workspace-copilot/owned-agent"
TARGET = "support-east"
NEIGHBOR = "support-west"
NAME = "Shared support"
OWNER_EMAIL = "owner@example.test"
OTHER_EMAIL = "neighbor@example.test"


def enroll(agent_id=TARGET, *, owner=OWNER_EMAIL, owner_object_id="", description=NAME):
    external_agents.enroll(agent_id, "custom", description=description, owner=owner,
                           owner_object_id=owner_object_id)


def lookup(client, agent_id=TARGET):
    return client.get(API, params={"agent_id": agent_id})


def exact_link(result, agent_id):
    assert result.status_code == 200, result.status_code
    assert result.headers["Cache-Control"] == "private, no-store"
    row = result.json()
    assert set(row) == {"id", "label", "href"}
    assert row["id"] == agent_id
    assert isinstance(row["label"], str) and row["label"].strip()
    assert row["href"] == f"/my-agents#agent-{agent_id}"
    assert OWNER_EMAIL not in result.text and OTHER_EMAIL not in result.text
    return row["href"]


def refusal(result, status):
    assert result.status_code == status, result.status_code
    assert "no-store" in result.headers["Cache-Control"]
    assert set(result.json()) == {"detail"}


def test_signed_owner_finds_each_exact_same_name_card_without_building_the_owner_dashboard(person, monkeypatch):
    enroll()
    enroll(NEIGHBOR)
    owner = person("viewer", email=OWNER_EMAIL, email_verified=True)

    def unexpected(*args, **kwargs):
        pytest.fail("The Copilot lookup should not build the full My agents summaries.")

    with monkeypatch.context() as patch:
        patch.setattr(agent_owners, "_views", unexpected)
        links = [exact_link(lookup(owner, agent_id), agent_id) for agent_id in (TARGET, NEIGHBOR)]
        refusal(lookup(owner, "missing-agent"), 404)

    native = owner.get(links[0].split("#", 1)[0])
    assert native.status_code == 200
    assert all(f'id="{href.split("#", 1)[1]}"' in native.text for href in links)
    assert native.text.count(f">{NAME}</a>") == 2
    assert native.text.count('data-fact="agent-id"') == 2
    assert all(f'<code>{agent_id}</code>' in native.text for agent_id in (TARGET, NEIGHBOR))
    shell = Shell(native.text)
    assert shell.elements[f"agent-{TARGET}-title"]["tabindex"] == "-1"
    anchor = shell.elements["my-agents-anchor"]
    assert "src" not in anchor
    assert anchor["nonce"] and f"'nonce-{anchor['nonce']}'" in native.headers["Content-Security-Policy"]


def test_shell_offers_a_lazy_owned_agent_choice_only_for_an_admitted_person(person, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Rendering the shell should not look up any owned agents.")

    monkeypatch.setattr(agent_owners, "_roster", unexpected)
    monkeypatch.setattr(agent_owners, "navigation_label", unexpected)
    owner = person("viewer", oid=owner_page.OID)
    response = owner.get("/")
    assert response.status_code == 200
    assert 'value="owned-agent">Agent I own</option>' in response.text
    shell = Shell(response.text)
    assert shell.elements["workspace-copilot-owned-agent-help"]["href"] == "/my-agents"
    assert "/static/second-shift-workspace-copilot.js" not in shell.scripts
    no_identity = person("viewer", email=OWNER_EMAIL, email_verified=False)
    assert 'value="owned-agent"' not in no_identity.get("/").text
    with monkeypatch.context() as disabled:
        disabled.setenv("MAVERICK_EXTERNAL_AGENTS", "0")
        assert 'value="owned-agent"' not in owner.get("/").text
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({"/my-agents": {"viewer": False}}))
    assert 'value="owned-agent"' not in owner.get("/").text


def test_shell_can_offer_my_agents_as_its_only_type_for_a_verified_person(person):
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({
        path: {"viewer": False} for path in ("/external-agents", "/approvals", "/audit", "/models")
    }))
    shell = Shell(person("viewer", email=OWNER_EMAIL, email_verified=True).get("/").text)
    assert shell.elements["workspace-copilot-find"]["data-default-kind"] == "owned-agent"
    assert "workspace-copilot-kind" not in shell.elements
    assert "hidden" not in shell.elements["workspace-copilot-owned-agent-help"]


@pytest.mark.parametrize("prefix", ["", "/second-shift"])
def test_owned_agent_lookup_query_is_not_logged(prefix):
    from maverick_dashboard.app import _CallbackAccessLogFilter

    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 0, "%s %s %s %s %s",
                               ("local", "GET", f"{prefix}{API}?agent_id=private-input-fixture", "1.1", 422), None)
    assert _CallbackAccessLogFilter().filter(record)
    assert record.getMessage() == f"local GET {prefix}{API}?[redacted] 1.1 422"


def test_current_owner_matches_verified_identity_and_hides_other_same_name_card(person):
    enroll(owner_object_id=owner_page.OID)
    enroll(NEIGHBOR, owner=OTHER_EMAIL, owner_object_id=owner_page.OTHER_OID)
    owner = person("viewer", oid=owner_page.OID)
    exact_link(lookup(owner), TARGET)

    # A conflicting verified object ID cannot inherit ownership through email.
    neighbor = person("viewer", oid=owner_page.OTHER_OID, email=OWNER_EMAIL, email_verified=True)
    exact_link(lookup(neighbor, NEIGHBOR), NEIGHBOR)
    hidden = lookup(neighbor)
    refusal(hidden, 404)
    assert hidden.json() == lookup(neighbor, "missing-agent").json()
    assert f'id="agent-{TARGET}"' not in neighbor.get("/my-agents").text

    unverified = person("viewer", email=OWNER_EMAIL, email_verified=False, name=NAME)
    refusal(lookup(unverified), 404)
    assert "my-agents-anchor" not in Shell(unverified.get("/my-agents").text).elements


def test_owned_agent_label_redacts_saved_secret_shaped_text(person):
    example = "sk-proj-" + "fake" * 12
    enroll(description=f"Help desk {example}")
    result = lookup(person("viewer", email=OWNER_EMAIL, email_verified=True))
    exact_link(result, TARGET)
    assert "Help desk" in result.json()["label"]
    assert example not in result.text


def test_owned_agent_label_has_a_safe_display_when_saved_title_has_controls(person):
    enroll(description="\u200fHelp\u202e desk\u0080")
    result = lookup(person("viewer", email=OWNER_EMAIL, email_verified=True))
    exact_link(result, TARGET)
    assert result.json()["label"] == "Help desk"


def test_unavailable_my_agents_refuses_before_enrollment_reads(person, monkeypatch):
    owner = person("viewer", email=OWNER_EMAIL, email_verified=True)
    enroll()
    enrollment_files = {external_agents.registry_path().name, agent_trust.managed_path().name}
    original_one = record_documents.RecordDocument.read_text
    original_many = record_documents.read_texts

    def guard_one(document):
        if document.path.name in enrollment_files:
            pytest.fail("The enrollment was read before native page permission was established.")
        return original_one(document)

    def guard_many(*paths):
        if any(path.name in enrollment_files for path in paths):
            pytest.fail("The enrollment was read before native page permission was established.")
        return original_many(*paths)

    monkeypatch.setattr(record_documents.RecordDocument, "read_text", guard_one)
    monkeypatch.setattr(record_documents, "read_texts", guard_many)
    visibility = record_documents.at(ui_visibility.store_path())

    refusal(lookup(person("viewer", email=OWNER_EMAIL, email_verified=False)), 404)
    with monkeypatch.context() as disabled:
        disabled.setenv("MAVERICK_EXTERNAL_AGENTS", "0")
        refusal(lookup(owner), 404)

    visibility.write_text(json.dumps({"/my-agents": {"viewer": False}}))
    refusal(lookup(owner), 403)
    visibility.write_text("unreadable-page-permissions-fixture")
    unavailable = lookup(owner)
    refusal(unavailable, 503)
    assert "unreadable-page-permissions-fixture" not in unavailable.text


def test_bad_legacy_trust_record_does_not_offer_a_link_from_sidecar_alone(person):
    owner = person("viewer", email=OWNER_EMAIL, email_verified=True)
    enroll()
    record_documents.at(agent_trust.managed_path()).write_text("unreadable-agent-trust-fixture")
    result = lookup(owner)
    refusal(result, 503)
    assert "unreadable-agent-trust-fixture" not in result.text
    assert owner.get("/my-agents").status_code == 503


def test_same_agent_id_in_another_workspace_cannot_borrow_ownership(person, monkeypatch):
    owner = person("viewer", email=OWNER_EMAIL, email_verified=True)
    monkeypatch.setenv("MAVERICK_TENANT", "my-agents-east")
    enroll()
    exact_link(lookup(owner), TARGET)
    monkeypatch.setenv("MAVERICK_TENANT", "my-agents-west")
    enroll(owner=OTHER_EMAIL)
    refusal(lookup(owner), 404)
    native = owner.get("/my-agents")
    assert native.status_code == 200
    assert f'id="agent-{TARGET}"' not in native.text


@pytest.mark.parametrize("params", [
    {}, {"agent_id": NAME}, {"agent_id": TARGET + "/other"},
    [("agent_id", TARGET), ("agent_id", NEIGHBOR)],
    {"agent_id": TARGET, "unexpected": "private-input-fixture"},
])
def test_invalid_or_ambiguous_target_has_no_link_or_echo(person, params):
    owner = person("viewer", email=OWNER_EMAIL, email_verified=True)
    result = owner.get(API, params=params)
    refusal(result, 422)
    assert "private-input-fixture" not in result.text
