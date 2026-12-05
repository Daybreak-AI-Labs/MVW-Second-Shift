"""Copilot finds one exact model without running the register's sync or returning its details."""
from __future__ import annotations

import json
import logging

import pytest
from fastapi.testclient import TestClient

from maverick import model_register, record_documents
from maverick_dashboard import ui_visibility
from tests.new import test_model_api as model_api_tests
from tests.new.test_workspace_copilot_loading import Shell

signing_key = model_api_tests.signing_key
installation = model_api_tests.installation
app = model_api_tests.app
person = model_api_tests.person

API = "/api/v1/workspace-copilot/model"
EAST = "請求 Route / East"
WEST = "請求 Route / West"


def _lookup(client, name=EAST):
    return client.get(API, params={"name": name})


def test_signed_viewer_gets_one_exact_link_without_model_details_or_sync(person, monkeypatch):
    ids = {name: model_api_tests._model(person, name=name, provider="Private provider fixture",
                                       owner="reviewer@example.test", purpose="Private purpose fixture")
           for name in [EAST, WEST]}
    viewer = person("viewer")
    assert 'value="model">Model</option>' in viewer.get("/").text
    reads = []
    original = model_register.STORE.get

    def unexpected(*args, **kwargs):
        pytest.fail("Copilot must not sync or read all models.")

    def exact(model):
        reads.append(model)
        return original(model)

    with monkeypatch.context() as patch:
        patch.setattr(model_register, "sync", unexpected)
        patch.setattr(model_register, "get", unexpected)
        patch.setattr(model_register.STORE, "list", unexpected)
        patch.setattr(model_register.STORE, "get", exact)
        for name, model_id in ids.items():
            reply = _lookup(viewer, " " + name.replace(" ", "  ") + " ")
            assert reply.status_code == 200, reply.text
            assert reply.headers["Cache-Control"] == "private, no-store"
            assert reply.json() == {"id": model_id, "label": name, "href": f"/models/{model_id}"}
    assert reads == list(ids.values())
    native = viewer.get(f"/models/{ids[EAST]}")
    assert native.status_code == 200 and f'data-model="{ids[EAST]}"' in native.text and WEST not in native.text
    assert "disabled" in Shell(native.text).elements["model-edit"]


@pytest.mark.parametrize(("params", "status"), [
    ({}, 422),
    ({"name": "    "}, 422),
    ({"name": "https://fixture.test?private-example-value"}, 422),
    ({"name": "z" * 121}, 422),
    ({"name": "z" * 241}, 422),
    ({"name": EAST, "extra": "private-example-value"}, 422),
    ([("name", EAST), ("name", WEST)], 422),
    ({"name": "請求 Route"}, 404),
])
def test_malformed_unknown_or_inexact_names_do_not_echo_or_find_a_neighbor(person, params, status):
    answer = person("viewer").get(API, params=params)
    assert answer.status_code == status, answer.text
    assert answer.headers["Cache-Control"] == "private, no-store"
    assert answer.json() == {"detail": "Enter one exact model name from Models." if status == 422 else
                             "No model has that exact name. Check Models and try again."}


def test_exact_name_requires_saved_spelling_and_saved_id(person, monkeypatch):
    model_id = model_api_tests._model(person, EAST)
    viewer = person("viewer")
    assert _lookup(viewer, EAST.lower()).status_code == 404
    with monkeypatch.context() as patch:
        patch.setattr(model_register.STORE, "get", lambda _model: {"id": model_id, "name": WEST})
        mismatched_name = _lookup(viewer)
    with monkeypatch.context() as patch:
        patch.setattr(model_register.STORE, "get", lambda _model: {"id": "MDL-" + "0" * 20, "name": EAST})
        mismatched_id = _lookup(viewer)
    for reply in (mismatched_name, mismatched_id):
        assert reply.status_code == 503
        assert reply.json() == {"detail": "The model register could not be read. Try again."}


def test_authorization_and_visibility_are_checked_before_the_model_store(person, monkeypatch):
    viewer = person("viewer")
    model_api_tests._model(person, EAST)

    def unexpected(*args, **kwargs):
        pytest.fail("Model lookup touched the register without current authority.")

    monkeypatch.setattr(model_register.STORE, "get", unexpected)
    with TestClient(viewer.app, base_url="http://127.0.0.1", follow_redirects=False) as anonymous:
        assert _lookup(anonymous).status_code in {401, 403}
    visibility = record_documents.at(ui_visibility.store_path())
    visibility.write_text(json.dumps({"/models": {"viewer": False}}))
    refused = _lookup(viewer)
    assert refused.status_code == 403 and "href" not in refused.json()
    assert 'value="model">Model</option>' not in viewer.get("/").text
    visibility.write_text("private-unreadable-visibility-fixture")
    refused = _lookup(viewer)
    assert refused.status_code == 503 and "private-unreadable-visibility-fixture" not in refused.text


def test_unreadable_workspace_refuses_before_the_model_store(person, monkeypatch):
    from maverick.paths import TenantPolicyError
    from maverick_dashboard import workspace_copilot

    def unreadable():
        raise TenantPolicyError("private-workspace-diagnostic")

    def unexpected(*args, **kwargs):
        pytest.fail("An unknown workspace must not fall back to reading another register.")

    monkeypatch.setattr(workspace_copilot, "current_tenant_id_strict", unreadable)
    monkeypatch.setattr(model_register.STORE, "get", unexpected)
    reply = _lookup(person("viewer"))
    assert reply.status_code == 503 and reply.headers["Cache-Control"] == "private, no-store"
    assert "href" not in reply.json() and "private-workspace-diagnostic" not in reply.text


def test_copilot_can_offer_models_as_the_only_visible_type(person):
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({
        path: {"viewer": False} for path in ("/external-agents", "/approvals", "/audit")
    }))
    page = person("viewer").get("/").text
    shell = Shell(page)
    assert shell.elements["workspace-copilot-find"]["data-default-kind"] == "model"
    assert "workspace-copilot-kind" not in shell.elements
    assert shell.elements["workspace-copilot-model-help"]["href"] == "/models"
    assert "hidden" not in shell.elements["workspace-copilot-model-help"]


def test_model_lookup_query_is_not_logged():
    from maverick_dashboard.app import _CallbackAccessLogFilter

    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 0, '%s %s %s %s %s',
                               ("local", "GET", f"{API}?name=private-input-fixture", "1.1", 422), None)
    assert _CallbackAccessLogFilter().filter(record)
    assert record.getMessage() == f"local GET {API}?[redacted] 1.1 422"


def test_an_unreadable_register_returns_only_a_private_plain_failure(person, monkeypatch):
    def broken(*args, **kwargs):
        raise OSError("private-model-storage-diagnostic")

    monkeypatch.setattr(model_register.STORE, "get", broken)
    reply = _lookup(person("viewer"))
    assert reply.status_code == 503
    assert reply.headers["Cache-Control"] == "private, no-store"
    assert reply.json() == {"detail": "The model register could not be read. Try again."}


def test_model_lookup_and_native_read_follow_the_actual_workspace(person, monkeypatch):
    monkeypatch.setenv("MAVERICK_TENANT", "model-qa-east")
    model_id = model_api_tests._model(person, EAST)
    viewer = person("viewer")
    path = f"/models/{model_id}"
    assert _lookup(viewer).json()["href"] == path
    assert viewer.get(path).status_code == 200
    monkeypatch.setenv("MAVERICK_TENANT", "model-qa-west")
    assert _lookup(viewer).status_code == 404
    assert viewer.get(path).status_code == 404
