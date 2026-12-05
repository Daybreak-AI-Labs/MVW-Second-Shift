"""Copilot offers exact, read-only links to the native administrator Settings."""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from maverick import agent_watch, editable_settings, record_documents
from maverick_dashboard import rbac, ui_visibility
from tests.new import test_settings_page as settings_tests
from tests.new.signin_kit import ROLES
from tests.new.test_workspace_copilot_loading import Shell

signing_key = settings_tests.signing_key
installation = settings_tests.installation
app = settings_tests.app
person = settings_tests.person

API = "/api/v1/workspace-copilot/settings"


def _get(client, target):
    return client.get(API, params={"target": target})


def test_only_admin_can_find_settings_and_sees_the_exact_choices(person):
    for role in ROLES:
        client = person(role)
        shell = Shell(client.get("/").text)
        answer = _get(client, "foundry")
        if role == "admin":
            assert answer.status_code == 200, answer.text
            assert "workspace-copilot-setting" in shell.elements
            assert "hidden" in shell.elements["workspace-copilot-setting-label"]
            assert "disabled" in shell.elements["workspace-copilot-setting"]
        else:
            assert answer.status_code == 403, answer.text
            assert "href" not in answer.json()
            assert "workspace-copilot-setting" not in shell.elements
    with TestClient(client.app, base_url="http://127.0.0.1", follow_redirects=False) as anonymous:
        assert _get(anonymous, "foundry").status_code in {401, 403}


def test_every_allowed_link_matches_native_settings_without_reading_any_values(person, monkeypatch):
    admin = person("admin")
    native = Shell(admin.get("/settings").text)
    menu = admin.get("/").text

    def forbidden(*args, **kwargs):
        pytest.fail("Navigation cannot read Settings values or call platforms.")

    monkeypatch.setattr(editable_settings, "describe", forbidden)
    monkeypatch.setattr(agent_watch, "test_connection", forbidden)
    targets = [(item.id, item.title, "section-" + item.id) for item in editable_settings.SECTIONS]
    targets += [(key, label, "platform-title-" + key)
                for key, (label, _credentials) in editable_settings._PLATFORMS.items()]
    for key, label, anchor in targets:
        answer = _get(admin, key)
        assert answer.status_code == 200, answer.text
        assert answer.headers["Cache-Control"] == "private, no-store"
        path = f"/settings#{anchor}"
        assert answer.json() == {"id": key, "label": label, "href": path}
        assert urlsplit(path).fragment in native.elements
        assert f'value="{key}" data-settings-href="{path}"' in menu
        if anchor.startswith("platform-title-"):
            assert native.elements[anchor]["tabindex"] == "-1"
    assert re.search(r'<optgroup label="Settings sections">', menu)
    assert re.search(r'<optgroup label="Platform checks">', menu)


@pytest.mark.parametrize(("params", "status"), [
    ({}, 422),
    ({"target": "Foundry"}, 422),
    ({"target": "foundry "}, 422),
    ({"target": "platform-title-foundry"}, 422),
    ({"target": "/settings#section-alerts"}, 422),
    ({"target": "z" * 65}, 422),
    ({"target": "alerts", "extra": "workday"}, 422),
    ([("target", "alerts"), ("target", "foundry")], 422),
    ({"target": "unsupported_platform"}, 404),
])
def test_missing_noncanonical_or_unknown_targets_never_become_links(person, params, status):
    answer = person("admin").get(API, params=params)
    assert answer.status_code == status, answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"
    assert set(answer.json()) == {"detail"}
    assert all(value not in answer.text.lower() for key, value in dict(params).items()
               if len(value) > 12 and key == "target")


def test_open_tab_does_not_preserve_revoked_settings_access(person):
    admin = person("admin")
    assert _get(admin, "alerts").status_code == 200
    saved = record_documents.at(rbac.store_path())
    saved.write_text(json.dumps({"user:admin": "operator"}))
    assert _get(admin, "alerts").status_code == 403
    assert admin.get("/settings#section-alerts").status_code == 403
    assert "workspace-copilot-setting" not in Shell(admin.get("/").text).elements


def test_lookup_and_native_page_follow_the_active_workspace_role(person, monkeypatch):
    monkeypatch.setenv("MAVERICK_TENANT", "east")
    roles = record_documents.at(rbac.tenant_store_path())
    roles.write_text(json.dumps({"east": {"user:admin": "viewer", "user:viewer": "admin"}}))
    workspace_admin = person("viewer")
    assert _get(workspace_admin, "workday").status_code == 200
    assert workspace_admin.get("/settings#platform-title-workday").status_code == 200
    assert "workspace-copilot-setting" in Shell(workspace_admin.get("/").text).elements
    global_admin = person("admin")
    assert _get(global_admin, "workday").status_code == 403
    assert global_admin.get("/settings#platform-title-workday").status_code == 403
    assert "workspace-copilot-setting" not in Shell(global_admin.get("/").text).elements


def test_custom_admin_must_still_be_allowed_to_open_settings(person):
    record_documents.at(rbac.custom_roles_path()).write_text(json.dumps({
        "integration-admin": {"permissions": ["admin", "view"]}
    }))
    record_documents.at(rbac.store_path()).write_text(json.dumps({"user:admin": "integration-admin"}))
    admin = person("admin")
    assert _get(admin, "workday").status_code == 200
    visibility = record_documents.at(ui_visibility.store_path())
    visibility.write_text(json.dumps({"/settings": {"integration-admin": False}}))
    assert _get(admin, "workday").status_code == 403
    assert admin.get("/settings").status_code == 403
    visibility.write_text("unreadable-policy-fixture")
    refused = _get(admin, "workday")
    assert refused.status_code == 503
    assert refused.headers["Cache-Control"] == "private, no-store"
    assert "unreadable-policy-fixture" not in refused.text and "href" not in refused.json()
