"""The read-only dashboard shares a current role and visibility snapshot."""
from __future__ import annotations

import json
import time
from types import SimpleNamespace

import pytest
from fastapi import FastAPI, Request
from fastapi.testclient import TestClient

from maverick import record_documents
from maverick.paths import reset_tenant, set_tenant
from maverick_dashboard import auth, rbac, strict_reads, ui_visibility
from maverick_dashboard._request_memo import RequestMemoMiddleware

PAGES = ("/", "/external-agents", "/approvals")
PERSON = "user:operator"
TENANT = "display-workspace"


def _role_documents():
    global_roles, workspace_roles = rbac.store_path(), rbac.tenant_store_path()
    return global_roles, rbac._presence_marker(global_roles), workspace_roles, rbac._presence_marker(workspace_roles)


@pytest.fixture
def saved_policy(tmp_path, monkeypatch):
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    global_roles, global_marker, workspace_roles, workspace_marker = _role_documents()
    bodies = {
        global_roles: json.dumps({PERSON: "viewer"}),
        global_marker: "present",
        workspace_roles: json.dumps({TENANT: {PERSON: "operator"}}),
        workspace_marker: "present",
        ui_visibility.store_path(): json.dumps({"/approvals": {"operator": False}}),
    }
    reads = []

    def batch(*paths):
        reads.append(paths)
        return tuple(bodies.get(path) for path in paths)

    def single(document):
        return batch(document.path)[0]

    monkeypatch.setattr(record_documents, "using_postgres", lambda: True)
    monkeypatch.setattr(record_documents, "read_texts", batch)
    monkeypatch.setattr(record_documents.RecordDocument, "read_text", single)
    return bodies, reads


def _client(observe):
    app = FastAPI()
    app.add_middleware(RequestMemoMiddleware)

    def inspect(request: Request):
        request.state.principal = SimpleNamespace(principal=PERSON)
        token = set_tenant(TENANT)
        try:
            return observe(request)
        finally:
            reset_tenant(token)

    for path in (*PAGES, "/other"):
        app.get(path)(inspect)
    return TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1"})


def test_all_three_display_pages_batch_current_role_and_visibility(saved_policy):
    bodies, reads = saved_policy
    visibility_path = ui_visibility.store_path()

    def inspect(request):
        return {
            "workspace": auth.caller_role(request),
            "global": auth._role_of_caller(auth.global_role_for_principal, request, PERSON),
            "visibility": ui_visibility.overrides(),
        }

    client = _client(inspect)
    for path in PAGES:
        reads.clear()
        assert client.get(path).json() == {
            "workspace": "operator", "global": "viewer", "visibility": {"/approvals": {"operator": False}},
        }
        assert reads == [(*_role_documents(), visibility_path)]

    bodies[visibility_path] = json.dumps({"/": {"viewer": False}})
    bodies[rbac.tenant_store_path()] = json.dumps({TENANT: {PERSON: "viewer"}})
    assert client.get("/").json() == {
        "workspace": "viewer", "global": "viewer", "visibility": {"/": {"viewer": False}},
    }

    reads.clear()
    assert client.get("/other").status_code == 200
    assert reads == [_role_documents()[2:], _role_documents()[:2], (visibility_path,)]


def test_strict_visibility_reads_current_storage_during_a_page_snapshot(saved_policy):
    bodies, reads = saved_policy
    visibility_path = ui_visibility.store_path()

    def inspect(request):
        assert auth.caller_role(request) == "operator"
        assert ui_visibility.overrides() == {"/approvals": {"operator": False}}
        bodies[visibility_path] = "{malformed"
        with pytest.raises(ui_visibility.VisibilityStoreError), ui_visibility.display_visibility_reads(strict=True):
            pass
        assert ui_visibility.overrides() == {"/approvals": {"operator": False}}
        return {}

    assert _client(inspect).get("/").status_code == 200
    assert reads == [(*_role_documents(), visibility_path), (visibility_path,)]


def test_batch_failure_leaves_the_role_and_visibility_error_contracts_independent(saved_policy, monkeypatch):
    _, reads = saved_policy
    visibility_path = ui_visibility.store_path()
    batch = record_documents.read_texts

    def unreliable(*paths):
        if visibility_path in paths and len(paths) > 1:
            reads.append(paths)
            raise record_documents.RecordDocumentError("The batched read was interrupted.")
        return batch(*paths)

    monkeypatch.setattr(record_documents, "read_texts", unreliable)

    def inspect(request):
        assert auth.caller_role(request) == "operator"
        assert ui_visibility.overrides() == {"/approvals": {"operator": False}}
        return {}

    assert _client(inspect).get("/").status_code == 200
    assert reads == [(*_role_documents(), visibility_path), _role_documents(), (visibility_path,)]


def test_missing_recorded_workspace_role_still_refuses_strict_lookup(saved_policy):
    bodies, _ = saved_policy
    del bodies[rbac.tenant_store_path()]

    def inspect(request):
        with pytest.raises(rbac.RosterMissingError), strict_reads.strict():
            auth.caller_role(request)
        assert auth.caller_role(request) is None
        return {}

    assert _client(inspect).get("/").status_code == 200


def test_sqlite_display_uses_the_existing_private_files(tmp_path, monkeypatch):
    from maverick import file_lock

    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    record_documents.at(rbac.tenant_store_path()).write_text(json.dumps({TENANT: {PERSON: "operator"}}))
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({"/": {"operator": False}}))
    checked = []
    ensure = file_lock.ensure_private_file

    def ensure_private(path):
        checked.append(path)
        return ensure(path)

    def unexpected_batch(*_):
        pytest.fail("The SQLite display should read its private role files directly.")

    monkeypatch.setattr(record_documents, "read_texts", unexpected_batch)
    monkeypatch.setattr(file_lock, "ensure_private_file", ensure_private)

    def inspect(request):
        return {"role": auth.caller_role(request), "visibility": ui_visibility.overrides()}

    assert _client(inspect).get("/").json() == {"role": "operator", "visibility": {"/": {"operator": False}}}
    assert rbac.tenant_store_path() in checked


def test_signed_dashboard_batches_only_after_admission_with_postgres(
    records_in_postgres, tmp_path, monkeypatch, request,
):
    from maverick.web_session import sign_session
    from maverick_dashboard import _shared
    from maverick_dashboard.app import app
    from tests.new import signin_kit

    stop = signin_kit.start(tmp_path, monkeypatch, request, signin_kit.new_key())
    monkeypatch.setenv("MAVERICK_TENANT", TENANT)
    worlds = {}
    monkeypatch.setattr(_shared, "_world_cache", worlds)
    role_paths = _role_documents()
    visibility_path = ui_visibility.store_path()
    expected = (*role_paths, visibility_path)
    for path, body in zip(expected, ({PERSON: "viewer"}, "present", {TENANT: {PERSON: "operator"}}, "present", {}),
                          strict=True):
        record_documents.at(path).write_text(json.dumps(body))

    reads = []
    original_batch = record_documents.read_texts
    original_single = record_documents.RecordDocument.read_text

    def batch(*paths):
        if set(paths).intersection(expected):
            reads.append(paths)
        return original_batch(*paths)

    def single(document):
        if document.path in expected:
            reads.append((document.path,))
        return original_single(document)

    monkeypatch.setattr(record_documents, "read_texts", batch)
    monkeypatch.setattr(record_documents.RecordDocument, "read_text", single)

    try:
        client = TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1"})
        assert client.get("/").status_code == 401
        assert reads == []
        now = time.time()
        client.cookies.set("ss_session", sign_session({"sub": "operator", "iat": now, "exp": now + 600},
                                                      signin_kit.SESSION_SECRET))
        for path in PAGES:
            reads.clear()
            response = client.get(path)
            assert response.status_code == 200, response.text
            assert reads == [expected]

        reads.clear()
        record_documents.at(visibility_path).write_text(json.dumps({"/external-agents": {"operator": False}}))
        assert client.get("/external-agents").status_code == 403
        assert reads == [expected]

        reads.clear()
        record_documents.at(rbac.tenant_store_path()).write_text(json.dumps({TENANT: {PERSON: "viewer"}}))
        assert client.get("/approvals").status_code == 403
        assert reads == [expected]
    finally:
        for world in worlds.values():
            world.close()
        stop()
