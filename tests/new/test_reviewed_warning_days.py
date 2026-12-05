"""The warning-days review is exact, deployment-scoped, and safe against stale writes."""
from __future__ import annotations

import json
import re
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, Event

import pytest

from maverick import editable_settings, record_documents
from maverick_dashboard import rbac, ui_visibility
from tests.new import test_settings_page as settings_tests

signing_key = settings_tests.signing_key
installation = settings_tests.installation
app = settings_tests.app
person = settings_tests.person

KEY = "agent_keys.expiry_warning_days"
LABEL = "Warn before an access key ends"
ROOT = "/api/v1/settings/" + KEY
REVIEW = ROOT + "/review"
APPLY = ROOT + "/apply"
PRIVATE = "private, no-store"


def review(client, value):
    response = client.post(REVIEW, json={"value": value})
    assert response.status_code == 200, response.text
    assert response.headers["Cache-Control"] == PRIVATE
    return response.json()


def apply(client, reviewed, **change):
    body = {"value": reviewed["after"]["value"], "confirmed": True, "review_revision": reviewed["review_revision"]}
    return client.post(APPLY, json={**body, **change})


def set_role(name, role):
    doc = record_documents.at(rbac.store_path())
    current = json.loads(doc.read_text() or "{}")
    current["user:" + name] = role
    doc.write_text(json.dumps(current))


def test_review_is_narrow_and_apply_uses_the_native_audit_and_layer(person, installation, monkeypatch):
    def must_not_describe():
        pytest.fail("Review must not request all settings or platform readiness.")

    monkeypatch.setattr(editable_settings, "describe", must_not_describe)
    admin = person("admin")
    drafted = review(admin, 0)
    revision = drafted.pop("review_revision")
    assert re.fullmatch(r"[a-f0-9]{64}", revision)
    assert drafted == {"key": KEY, "label": LABEL, "before": {"value": 14, "source": "default",
                        "source_text": "Built-in default."}, "after": {"value": 0}}
    assert settings_tests.audit_rows(installation) == [] and not editable_settings.layer_path().exists()
    answer = apply(admin, {**drafted, "review_revision": revision})
    assert answer.status_code == 200, answer.text
    assert answer.headers["Cache-Control"] == PRIVATE
    assert answer.json() == {"key": KEY, "label": LABEL, "value": 0, "source": "settings",
                              "source_text": "Changed here.", "changed": True}
    rows = settings_tests.audit_rows(installation)
    assert len(rows) == 1 and rows[0]["old"] == 14 and rows[0]["new"] == 0 and rows[0]["setting"] == KEY
    assert review(admin, 2)["before"]["value"] == 0


def test_changed_reviewed_value_actor_and_workspace_never_reuse_a_confirmation(person, monkeypatch):
    set_role("second", "admin")
    first, second = person("admin"), person("second")
    monkeypatch.setenv("MAVERICK_TENANT", "review-workspace-one")
    drafted = review(first, 28)
    assert apply(second, drafted).status_code == 409
    assert apply(first, drafted, value=29).status_code == 409
    monkeypatch.setenv("MAVERICK_TENANT", "review-workspace-two")
    assert apply(first, drafted).status_code == 409
    monkeypatch.setenv("MAVERICK_TENANT", "review-workspace-one")
    assert apply(first, drafted).status_code == 200


@pytest.mark.parametrize("initial_saved", [False, True])
def test_native_legacy_writes_and_resets_invalidate_review_even_after_aba(person, initial_saved):
    admin = person("admin")
    if initial_saved:
        assert admin.post(ROOT, json={"value": 14, "confirmed": True}).status_code == 200
    old = review(admin, 25)
    assert admin.post(ROOT, json={"value": 15, "confirmed": True}).status_code == 200
    if initial_saved:
        assert admin.post(ROOT, json={"value": 14, "confirmed": True}).status_code == 200
    else:
        assert admin.post(ROOT + "/reset", json={"confirmed": True}).status_code == 200
    refreshed = review(admin, 25)
    assert refreshed["before"] == old["before"]
    assert refreshed["review_revision"] != old["review_revision"]
    assert apply(admin, old).status_code == 409
    assert apply(admin, refreshed).status_code == 200


def test_same_value_keeps_original_source_without_file_write_or_audit(person, installation):
    admin = person("admin")
    drafted = review(admin, 14)
    saved = apply(admin, drafted)
    assert saved.status_code == 200 and saved.json()["value"] == 14
    assert saved.json()["source"] == "default" and saved.json()["changed"] is False
    assert not editable_settings.layer_path().exists() and settings_tests.audit_rows(installation) == []


def test_review_observes_dashboard_reset_and_refuses_unusable_saved_numbers(person, installation):
    from maverick.config import dashboard_overrides_path

    admin = person("admin")
    settings_tests.deployment(installation, "[agent_keys]\nexpiry_warning_days = 40\n")
    assert review(admin, 25)["before"]["value"] == 40
    dashboard_overrides_path().write_text(
        '[\u005fdashboard_resets.warning]\npath = ["agent_keys", "expiry_warning_days"]\nkeep = []\n'
        'entries = false\npreserve_tables = false\nremove_value = true\n', encoding="utf-8",
    )
    assert review(admin, 25)["before"]["value"] == 14
    editable_settings.layer_path().write_text("[agent_keys]\nexpiry_warning_days = 450\n", encoding="utf-8")
    assert admin.post(REVIEW, json={"value": 25}).status_code == 503


def test_new_lock_or_unreadable_source_refuses_even_a_valid_prior_review(person, installation):
    admin = person("admin")
    drafted = review(admin, 28)
    settings_tests.deployment(installation, '[settings]\nlocked = ["agent_keys.expiry_warning_days"]\n')
    assert admin.post(REVIEW, json={"value": 14}).status_code == 409
    assert apply(admin, drafted).status_code == 409
    path = editable_settings.layer_path()
    path.write_text("[private-unreadable-marker", encoding="utf-8")
    refused = apply(admin, drafted)
    assert refused.status_code in (401, 403, 503) and "private-unreadable-marker" not in refused.text
    assert path.read_text() == "[private-unreadable-marker"
    assert settings_tests.audit_rows(installation) == []


def test_origin_visibility_and_both_admin_permissions_precede_settings_io(person, monkeypatch):
    admin = person("admin")
    set_role("second", "viewer")
    monkeypatch.setenv("MAVERICK_TENANT", "review-workspace-one")
    record_documents.at(rbac.tenant_store_path()).write_text(json.dumps({"review-workspace-one": {"user:second": "admin"}}))

    def must_not_read(*args, **kwargs):
        pytest.fail("A refused operation tried to review or apply a setting.")

    monkeypatch.setattr(editable_settings, "review_warning_days", must_not_read)
    monkeypatch.setattr(editable_settings, "apply_warning_days", must_not_read)
    body = {"value": 28, "confirmed": True, "review_revision": "a" * 64}
    for url, data in [(REVIEW, {"value": 28}), (APPLY, body)]:
        assert person("viewer").post(url, json=data).status_code == 403
        assert person("second").post(url, json=data).status_code == 403
        assert admin.post(url, json=data, headers={"Origin": "https://example.test"}).status_code == 403
    assert person("second").get("/settings").status_code == 200
    visibility = record_documents.at(ui_visibility.store_path())
    visibility.write_text("incomplete-ui-policy")
    refused = admin.post(REVIEW, json={"value": 28})
    assert refused.status_code == 503 and "incomplete-ui-policy" not in refused.text


@pytest.mark.parametrize("value", [None, True, "private bad value", 1.5, -1, 366])
def test_invalid_review_conceals_submitted_values(person, value):
    response = person("admin").post(REVIEW, json={"value": value})
    assert response.status_code == 422 and response.headers["Cache-Control"] == PRIVATE
    assert "private bad value" not in response.text


@pytest.mark.parametrize("change", [{"confirmed": 1}, {"confirmed": False}, {"review_revision": "private bad value"},
                                    {"private unusual field": "unaccepted"}])
def test_invalid_apply_is_not_permissive_or_an_echo(person, change):
    admin = person("admin")
    response = apply(admin, review(admin, 28), **change)
    assert response.status_code == 422 and response.headers["Cache-Control"] == PRIVATE
    assert "private bad value" not in response.text and "private unusual field" not in response.text


def test_concurrent_confirmations_for_different_values_cannot_both_win(person, installation):
    set_role("second", "admin")
    barrier = Barrier(2)
    clients = [person("admin"), person("second")]
    options = [review(client, value) for client, value in zip(clients, (28, 29), strict=True)]

    def submit(pair):
        client, drafted = pair
        barrier.wait(timeout=4)
        return apply(client, drafted).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        statuses = list(pool.map(submit, zip(clients, options, strict=True)))
    assert sorted(statuses) == [200, 409]
    assert len(settings_tests.audit_rows(installation)) == 1


def test_losing_admin_while_waiting_for_the_layer_lock_refuses_before_effect(person, installation, monkeypatch):
    from maverick.file_lock import cross_process_lock
    from maverick_dashboard import settings_api

    admin = person("admin")
    drafted = review(admin, 28)
    preflight = Event()
    original = settings_api._warning_authority

    def observe(request):
        result = original(request)
        preflight.set()
        return result

    monkeypatch.setattr(settings_api, "_warning_authority", observe)
    with ThreadPoolExecutor(max_workers=1) as pool:
        with cross_process_lock(editable_settings.layer_path(), strict=True):
            result = pool.submit(apply, admin, drafted)
            assert preflight.wait(3)
            set_role("admin", "viewer")
        assert result.result(timeout=4).status_code == 403
    assert not editable_settings.layer_path().exists() and settings_tests.audit_rows(installation) == []


def test_an_unconfirmed_audit_refuses_before_the_settings_layer_changes(person, installation, monkeypatch):
    from maverick import audit

    admin = person("admin")
    drafted = review(admin, 28)
    monkeypatch.setattr(audit, "audit_event", lambda *args, **kwargs: False)
    refused = apply(admin, drafted)
    assert refused.status_code == 503 and refused.headers["Cache-Control"] == PRIVATE
    assert "Check the current setting and Audit trail" in refused.json()["detail"]
    assert not editable_settings.layer_path().exists() and settings_tests.audit_rows(installation) == []
