"""The Settings page and its API: who may open and change, the same-origin check, confirmation, locked
settings, secrets, escaping, and that a change reaches the rest of the product without a restart.

Hermetic. Each person signs in as in ``signin_kit``; every answer comes from the real routes."""
from __future__ import annotations

import json

import markupsafe
import pytest
from fastapi.testclient import TestClient

from tests.new import signin_kit as kit
from tests.new.signin_kit import ROLES

API = "/api/v1/settings"


@pytest.fixture(scope="module")
def signing_key():
    return kit.new_key()


@pytest.fixture(autouse=True)
def installation(tmp_path, monkeypatch, request, signing_key):
    from maverick import governed_records

    governed_records._reset_process_authority_pin_for_testing()
    stop = kit.start(tmp_path, monkeypatch, request, signing_key)
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "0")
    monkeypatch.setenv("MAVERICK_PG_RLS", "0")
    for name in ("MAVERICK_GOVERNED_RECORDS_BACKEND", "MAVERICK_PG_DSN", "MAVERICK_REPLICA_COUNT",
                 "MAVERICK_WORLD_BACKEND", "MAVERICK_AGENT_DRIFT", "MAVERICK_AGENT_WATCH", "MAVERICK_EKKO",
                 "MAVERICK_ENTRA_DIRECTORY"):
        monkeypatch.delenv(name, raising=False)
    yield tmp_path
    governed_records._reset_process_authority_pin_for_testing()
    stop()


@pytest.fixture
def app():
    from maverick_dashboard.app import app

    return app


@pytest.fixture
def person(app, signing_key):
    def client(role: str) -> TestClient:
        return kit.client_for(app, signing_key, role)
    return client


def deployment(tmp_path, body: str) -> None:
    kit.configure(tmp_path, body)


def audit_rows(tmp_path) -> list[dict]:
    """The settings entries in this test's audit folder, as written."""
    rows = []
    for path in sorted((tmp_path / "audit").glob("*.ndjson")):
        for line in path.read_text(encoding="utf-8").splitlines():
            row = json.loads(line) if line.strip() else {}
            if str(row.get("kind", "")).startswith("setting_"):
                rows.append(row)
    return rows


# ---------------------------------------------------------------- permissions

@pytest.mark.parametrize("role", [r for r in ROLES if r != "admin"])
def test_only_an_administrator_sees_or_changes_settings(person, role):
    who = person(role)
    assert who.get("/settings").status_code == 403
    assert who.get(API).status_code == 403
    assert who.post(f"{API}/alerts.enabled", json={"value": True, "confirmed": True}).status_code == 403
    assert who.post(f"{API}/alerts.enabled/reset", json={"confirmed": True}).status_code == 403
    assert person("admin").get(API).json()  # and nothing was changed
    row = next(s for sec in person("admin").get(API).json()["sections"] for s in sec["settings"] if s["key"] == "alerts.enabled")
    assert row["source"] == "default"


def test_the_page_is_not_offered_in_the_sidebar_to_anyone_but_administrators(person):
    for role in ROLES:
        page = person(role).get("/")
        assert page.status_code == 200
        assert ('href="/settings"' in page.text) == (role == "admin"), role


def test_the_page_registry_says_admin_only():
    from maverick_dashboard import ui_visibility

    page = next(p for p in ui_visibility.PAGES if p["path"] == "/settings")
    assert page["floor"] == "admin" and page["default"] == "admin"
    assert ("/settings", "admin") in ui_visibility.LOCKED


# ----------------------------------------------------------------- rendering

def test_every_section_renders_its_settings_with_value_and_source(person, installation):
    deployment(installation, "[agent_drift]\nlearning_days = 30\n")
    page = person("admin").get("/settings")
    assert page.status_code == 200 and "private, no-store" in page.headers["cache-control"]
    for title in ("Alerts", "Approvals", "Drift", "Platform checks", "Teams", "Copilot Studio gate", "Entra directory",
                  "Ekko", "Agent factory", "Access keys", "Models"):
        assert f">{title}</h2>" in page.text, title
    from maverick import editable_settings as es
    for setting in es.SETTINGS:
        assert f'data-key="{setting.key}"' in page.text, setting.key
        assert str(markupsafe.escape(setting.label)) in page.text, setting.label
    assert "From the settings file" in page.text and "Default" in page.text
    assert 'value="30"' in page.text
    assert "Send a test alert" in page.text and "Send a test Teams card" in page.text and "Run a platform check now" in page.text
    assert page.text.count("Second Shift") > 3 and "Lightwork" not in page.text and "Maverick" not in page.text


def test_the_api_lists_the_same_settings(person, installation):
    shown = person("admin").get(API).json()
    assert [s["id"] for s in shown["sections"]][0] == "alerts"
    keys = [r["key"] for s in shown["sections"] for r in s["settings"]]
    from maverick import editable_settings as es
    assert keys == [s.key for s in es.SETTINGS if True] or set(keys) == {s.key for s in es.SETTINGS}
    assert shown["layer_problem"] == ""
    assert "settings-layer.toml" == shown["layer_file"]


def test_secrets_never_appear_only_whether_a_variable_is_set(person, installation, monkeypatch):
    monkeypatch.setenv("SS_MS_CLIENT_SECRET", "the-actual-secret-value")  # pragma: allowlist secret
    monkeypatch.setenv("TEAMS_BOT_SECRET", "bot-secret-value")  # pragma: allowlist secret
    deployment(installation, '[agent_watch.foundry]\nclient_secret_env = "SS_MS_CLIENT_SECRET"\n'
                             '[notifications]\nteams_webhook = "https://hook.example.com/very-secret"\n'
                             '[notifications.email]\npassword = "mail-pass"\n')
    admin = person("admin")
    for body in (admin.get("/settings").text, admin.get(API).text):
        for secret in ("the-actual-secret-value", "bot-secret-value", "very-secret", "mail-pass", "hook.example.com"):
            assert secret not in body
    assert "SS_MS_CLIENT_SECRET" in admin.get("/settings").text
    assert "Yes, set" in admin.get("/settings").text and "That variable is not set." in admin.get("/settings").text


def test_what_is_typed_in_a_setting_is_escaped(person, installation):
    deployment(installation, '[teams]\nchannel_id = "<script>alert(1)</script>"\n[factory]\ndeployment = "<img src=x onerror=alert(1)>"\n')
    page = person("admin").get("/settings").text
    assert "<script>alert(1)</script>" not in page and "<img src=x" not in page
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page


def test_a_section_whose_feature_is_missing_says_so(person, monkeypatch):
    import maverick.factory as factory
    monkeypatch.setattr(factory, "runtime_available", lambda: False)
    page = person("admin").get("/settings").text
    assert "Not installed" in page
    assert 'data-key="factory.max_test_cases"' not in page
    changed = person("admin").post(f"{API}/factory.max_test_cases", json={"value": 5, "confirmed": True})
    assert changed.status_code == 409 and "not installed" in changed.json()["detail"]


# ------------------------------------------------------------------- changes

def test_a_change_is_confirmed_saved_audited_and_applied_without_a_restart(person, installation):
    admin = person("admin")
    made = admin.post(f"{API}/agent_drift.learning_days", json={"value": 3, "confirmed": True})
    assert made.status_code == 200, made.text
    assert made.json()["value"] == 3 and made.json()["source"] == "settings"
    from maverick import agent_drift
    assert agent_drift.settings()["learning_days"] == 3
    rows = audit_rows(installation)
    assert len(rows) == 1
    payload = rows[0].get("payload", rows[0])
    assert payload["setting"] == "agent_drift.learning_days" and payload["old"] == 14 and payload["new"] == 3
    assert "user:admin" in str(payload["actor"])
    again = admin.post(f"{API}/agent_drift.learning_days/reset", json={"confirmed": True})
    assert again.status_code == 200 and again.json()["value"] == 14 and again.json()["source"] == "default"
    assert agent_drift.settings()["learning_days"] == 14
    assert len(audit_rows(installation)) == 2


def test_the_home_page_warning_follows_the_alerts_setting(person, installation):
    admin = person("admin")
    before = admin.get("/").text
    assert admin.post(f"{API}/alerts.enabled", json={"value": True, "confirmed": True}).status_code == 200
    assert admin.get("/").text != before
    assert admin.post(f"{API}/alerts.enabled/reset", json={"confirmed": True}).status_code == 200


def test_the_second_person_rule_changes_for_the_next_request(person):
    from maverick.safety import dual_control
    assert dual_control.separate_approver_mode() == "always"
    assert person("admin").post(f"{API}/approval.separate_approver", json={"value": "never", "confirmed": True}).status_code == 200
    assert dual_control.separate_approver_mode() == "never"


def test_a_change_needs_the_confirmation(person):
    admin = person("admin")
    for body in ({"value": True}, {"value": True, "confirmed": False}, {"value": True, "confirmed": "yes"},
                 {"confirmed": True}, {"value": True, "confirmed": True, "extra": 1}):
        assert admin.post(f"{API}/alerts.enabled", json=body).status_code == 422, body
    assert admin.post(f"{API}/alerts.enabled/reset", json={}).status_code == 422


def test_refused_values_unknown_keys_and_secrets(person, installation):
    admin = person("admin")
    assert admin.post(f"{API}/agent_drift.learning_days", json={"value": 9999, "confirmed": True}).status_code == 422
    assert admin.post(f"{API}/agent_drift.learning_days", json={"value": "3", "confirmed": True}).status_code == 422
    assert admin.post(f"{API}/alerts.enabled", json={"value": "true", "confirmed": True}).status_code == 422
    unknown = admin.post(f"{API}/providers.anthropic.api_key", json={"value": "sk-x", "confirmed": True})
    assert unknown.status_code == 404
    secret = admin.post(f"{API}/agent_watch.foundry.client_secret_env", json={"value": "abc123SecretValue", "confirmed": True})
    assert secret.status_code == 422 and "abc123SecretValue" not in secret.text
    assert not audit_rows(installation)


def test_a_locked_setting_cannot_be_changed(person, installation, monkeypatch):
    deployment(installation, '[settings]\nlocked = ["agent_drift.learning_days"]\n[agent_drift]\nlearning_days = 21\n')
    admin = person("admin")
    refused = admin.post(f"{API}/agent_drift.learning_days", json={"value": 1, "confirmed": True})
    assert refused.status_code == 409 and "Change it there" in refused.json()["detail"]
    monkeypatch.setenv("MAVERICK_ALERTS", "1")
    assert admin.post(f"{API}/alerts.enabled", json={"value": False, "confirmed": True}).status_code == 409
    page = admin.get("/settings").text
    assert "Set by the deployment" in page and "MAVERICK_ALERTS" in page
    from maverick import agent_drift
    assert agent_drift.settings()["learning_days"] == 21


def test_an_unreadable_layer_fails_closed_like_an_unreadable_settings_file(person, installation):
    admin = person("admin")
    assert admin.post(f"{API}/alerts.enabled", json={"value": True, "confirmed": True}).status_code == 200
    from maverick import editable_settings as es
    es.layer_path().write_bytes(b"[alerts")
    # The sign-in check refuses everyone while any settings source cannot be read, as it does for the file.
    refused = admin.post(f"{API}/alerts.enabled", json={"value": False, "confirmed": True})
    assert refused.status_code >= 400
    assert admin.get("/settings").status_code >= 400
    assert es.layer_path().read_bytes() == b"[alerts"
    with pytest.raises(es.SettingRefused) as direct:
        es.change("alerts.enabled", False, actor="user:admin")
    assert direct.value.status == 503


def test_an_audit_log_that_cannot_take_the_entry_stops_the_change(person, monkeypatch):
    import maverick.audit as audit_pkg
    from maverick.audit.errors import AuditRefused

    def refuse(kind, **payload):
        if kind == "setting_changed":
            raise AuditRefused("no")
        return True
    monkeypatch.setattr(audit_pkg, "record", refuse)
    answer = person("admin").post(f"{API}/alerts.enabled", json={"value": True, "confirmed": True})
    assert answer.status_code == 503 and "audit log" in answer.json()["detail"]
    from maverick import editable_settings as es
    assert not es.layer_path().exists()


# ------------------------------------------------------------- same-origin

def test_a_change_from_another_site_is_refused(app, signing_key, installation):
    token = kit.mint(signing_key, "admin")
    for headers in ({"Origin": "https://evil.example.com"}, {}, {"Referer": "https://evil.example.com/x"}):
        foreign = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + token, **headers})
        assert foreign.post(f"{API}/alerts.enabled", json={"value": True, "confirmed": True}).status_code == 403, headers
        assert foreign.post(f"{API}/alerts.enabled/reset", json={"confirmed": True}).status_code == 403, headers
    same = TestClient(app, base_url="http://127.0.0.1", headers={"Authorization": "Bearer " + token, "Origin": "http://127.0.0.1"})
    assert same.post(f"{API}/alerts.enabled", json={"value": True, "confirmed": True}).status_code == 200
    from maverick import ops_alert
    assert ops_alert.alerts_enabled() is True


# ------------------------------------------------------------ test buttons

def test_the_test_buttons_call_the_existing_endpoints(person):
    from maverick import editable_settings as es

    posted = {url for section in es.SECTIONS for _label, url, _what in section.tests}
    assert posted == {"/api/v1/alerts/test", "/api/v1/teams/test", "/api/v1/agent-watch/sync"}
    admin = person("admin")
    page = admin.get("/settings").text
    for url in posted:
        assert f'data-settings-test="{url}"' in page
    assert admin.post("/api/v1/alerts/test").status_code == 200
    assert person("viewer").post("/api/v1/alerts/test").status_code == 403


def test_the_page_script_uses_the_shared_helpers_and_confirms(person):
    page = person("admin").get("/settings").text
    assert "window.mvConfirm" in page and "window.mvFetchJSON" in page and "confirmed: true" in page


def test_azure_policy_is_shown_and_cannot_be_changed_or_reset(person, installation, monkeypatch):
    from pathlib import Path

    from maverick import config, copilot_studio_gate

    overlay = Path(__file__).resolve().parents[2] / "deploy" / "azure" / "service.toml"
    monkeypatch.setenv(config.CONFIG_OVERLAY_ENV, str(overlay))
    deployment(installation, '[approval]\nseparate_approver = "never"\nseparate_approver_all_requests = false\n'
               '[copilot_studio_gate]\non_error = "allow"\nunenrolled = "allow"\n'
               '[external_agents]\nallow_legacy_signatures = true\n')
    admin = person("admin")
    page = admin.get("/settings")
    assert page.status_code == 200
    view = admin.get(API)
    assert view.status_code == 200
    rows = {row["key"]: row for section in view.json()["sections"] for row in section["settings"]}
    values = {
        "approval.separate_approver": ("always", "never"),
        "approval.separate_approver_all_requests": (True, False),
        "copilot_studio_gate.on_error": ("block", "allow"),
        "copilot_studio_gate.unenrolled": ("block", "allow"),
        "external_agents.allow_legacy_signatures": (False, True),
    }
    for key, (fixed, attempted) in values.items():
        row = rows[key]
        assert (row["locked"], row["source"], row["value"]) == (True, "deployment", fixed), key
        form = page.text.split(f'data-key="{key}"', 1)[1].split("</form>", 1)[0]
        assert "Set by the deployment" in form and "disabled" in form and "data-settings-reset" not in form
        assert admin.post(f"{API}/{key}", json={"value": attempted, "confirmed": True}).status_code == 409
        assert admin.post(f"{API}/{key}/reset", json={"confirmed": True}).status_code == 409
    assert not audit_rows(installation)
    gate = copilot_studio_gate.load_settings()
    assert (gate.on_error, gate.unenrolled) == ("block", "block")
    assert config.get_external_agents()["allow_legacy_signatures"] is False


@pytest.mark.parametrize("risk,quorum", [("low", 1), ("medium", 1), ("high", 2)])
def test_azure_policy_always_requires_a_different_person(installation, monkeypatch, risk, quorum):
    from pathlib import Path
    from types import SimpleNamespace

    from maverick import config
    from maverick.channel_approvals import separate_approver_refusal

    monkeypatch.setenv(config.CONFIG_OVERLAY_ENV, str(Path(__file__).resolve().parents[2] / "deploy" / "azure" / "service.toml"))
    approval = SimpleNamespace(risk=risk, approvals_required=quorum, requested_by="user:alice")
    assert "someone else must approve" in separate_approver_refusal(None, approval, "user:alice")
    assert separate_approver_refusal(None, approval, "user:bob") == ""


def test_platform_cards_show_setup_gaps_and_only_safe_history(person, installation, monkeypatch):
    from maverick import agent_watch

    deployment(installation, '[agent_watch.foundry]\nendpoints = ["https://example.services.ai.azure.com/api/projects/sales"]\n')
    page = person("admin").get("/settings").text
    assert "data-settings-navigation" in page
    assert "data-platform-card" in page and page.count("Not set up") >= 1
    assert "Missing something" in page and "Foundry client secret" in page

    monkeypatch.setenv("SECOND_SHIFT_CHECK_TENANT_ID", "tenant")
    monkeypatch.setenv("SECOND_SHIFT_CHECK_CLIENT_ID", "application")
    monkeypatch.setenv("SECOND_SHIFT_CHECK_CLIENT_SECRET", "test-secret-should-never-appear")
    monkeypatch.setattr(agent_watch, "_load_store", lambda: {
        "platforms": {"foundry": {"last_success_at": 1700000000, "listed": 14}}, "unenrolled": {}, "agents": {}})
    page = person("admin").get("/settings").text
    assert "Working" in page and "14 agents" in page
    assert "test-secret-should-never-appear" not in page
    copilot = page.split('data-platform-card="copilot_studio"', 1)[1].split("</article>", 1)[0]
    assert "Not set up" in copilot and "Missing something" not in copilot


def test_platform_connection_test_refuses_before_any_network_access(person, installation, monkeypatch):
    from maverick import agent_watch

    def forbidden(*args, **kwargs):
        pytest.fail("a refused request tried to reach a platform")

    monkeypatch.setattr(agent_watch, "_request", forbidden)
    endpoint = "/api/v1/agent-watch/entra_agent_id/test"
    assert person("view").post(endpoint, json={}).status_code == 403
    assert person("admin").post(endpoint, json={}, headers={"Origin": "https://foreign.example"}).status_code == 403
    assert person("admin").post("/api/v1/agent-watch/not_a_platform/test", json={}).status_code == 404
    assert person("admin").post(endpoint, json={"endpoint": "https://foreign.example"}).status_code == 422
    from maverick import editable_settings

    layer = editable_settings.layer_path()
    layer.parent.mkdir(parents=True, exist_ok=True)
    layer.write_text("[bad", encoding="utf-8")
    response = person("admin").post(endpoint, json={})
    assert response.status_code == 503, response.text
    assert response.json() == {"detail": "tenant isolation policy unavailable"}


def test_platform_card_save_is_atomic_and_respects_deployment_locks(person, installation):
    deployment(installation, '[settings]\nlocked = ["agent_watch.foundry.client_secret_env"]\n')
    client = person("admin")
    response = client.post(f"{API}/platform-checks/foundry", json={
        "confirmed": True, "enabled": True, "credentials": {"client_secret_env": "OTHER_SECRET"},
    })
    assert response.status_code == 409
    from maverick import agent_watch
    assert agent_watch.settings()["platforms"] == []
    assert not agent_watch.settings()["enable"]
    assert not audit_rows(installation)


def test_platform_test_uses_one_guarded_list_read_and_hides_provider_errors(person, installation, monkeypatch):
    from maverick import agent_watch

    deployment(installation, '''
[agent_watch.foundry]
endpoints = ["https://first.services.ai.azure.com/api/projects/sales", "https://second.services.ai.azure.com/api/projects/hr"]
''')
    for key in agent_watch.CREDENTIAL_VARIABLES["foundry"].values():
        monkeypatch.setenv(key, "configured-value")
    monkeypatch.setattr(agent_watch, "client_credentials_token", lambda *args, **kwargs: "private-bearer")
    calls = []

    def request(method, url, **kwargs):
        calls.append((method, url, kwargs["timeout"]))
        assert kwargs["headers"]["Authorization"] == "Bearer private-bearer"
        if len(calls) == 1:
            return 200, b'{"data": [], "has_more": true, "last_id": "next-page"}'
        raise agent_watch.WatchError("private-bearer returned inside provider error")

    monkeypatch.setattr(agent_watch, "_request", request)
    client = person("admin")
    endpoint = "/api/v1/agent-watch/foundry/test"
    assert client.post(endpoint, json={}).json()["ok"] is True
    assert len(calls) == 1
    method, url, timeout = calls[0]
    assert method == "GET"
    assert url == "https://first.services.ai.azure.com/api/projects/sales/agents?api-version=v1&limit=1&order=asc"
    assert 0 < timeout <= 10
    bad = client.post(endpoint, json={})
    assert bad.json()["ok"] is False and "private-bearer" not in bad.text
    assert agent_watch.settings()["platforms"] == []
    assert not audit_rows(installation)


def test_platform_card_saves_all_fields_and_preserves_other_platforms(person, installation):
    from maverick import agent_watch

    deployment(installation, '[agent_watch]\nplatforms = ["workday"]\n')
    client = person("admin")
    path = f"{API}/platform-checks/foundry"
    change = {"confirmed": True, "enabled": True, "credentials": {"tenant_id_env": "OTHER_TENANT"},
              "use_managed_identity": True}
    assert client.post(path, json=change).status_code == 200
    assert agent_watch.settings()["platforms"] == ["workday", "foundry"]
    assert agent_watch.settings()["enable"]
    assert agent_watch.platform_settings("foundry")[0]["tenant_id_env"] == "OTHER_TENANT"
    rows = audit_rows(installation)
    assert len(rows) == 1 and rows[0]["setting"] == "agent_watch.foundry"
    assert set(rows[0]["changes"]) == {
        "agent_watch.foundry.tenant_id_env", "agent_watch.foundry.use_managed_identity",
        "agent_watch.enable", "agent_watch.platforms",
    }
    assert client.post(path, json={"confirmed": True, "enabled": False}).status_code == 200
    assert agent_watch.settings()["platforms"] == ["workday"]


def test_platform_validation_does_not_echo_supplied_secret(person):
    secret = "supplied-but-never-echoed"
    client = person("admin")
    reply = client.post(f"{API}/platform-checks/foundry",
                        json={"confirmed": True, "credentials": {"client_secret_env": [secret]}})
    assert reply.status_code == 422 and secret not in reply.text
    reply = client.post("/api/v1/agent-watch/foundry/test", json={"endpoint": secret})
    assert reply.status_code == 422 and secret not in reply.text
