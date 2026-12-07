"""An opt-in native review projects one current, visible approval, not its queue."""
from __future__ import annotations

import json
import logging
import re
import time
from contextlib import closing, contextmanager

import pytest
from fastapi.testclient import TestClient

from maverick import config, paths, record_documents
from maverick.approval_cards import build_approval_card, encode_approval_detail
from maverick.world_model import WorldBackendUnreadable
from maverick_dashboard import _shared, auth, content_access, rbac, ui_visibility
from tests.new import signin_kit


@pytest.fixture(scope="module")
def signing_key():
    return signin_kit.new_key()


@pytest.fixture(params=["sqlite", "postgres"])
def installation(request, tmp_path, monkeypatch, signing_key):
    from maverick_dashboard.app import app

    if request.param == "postgres":
        request.getfixturevalue("records_in_postgres")
    else:
        monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    cache = {}
    monkeypatch.setattr(_shared, "_world_cache", cache)
    stop = signin_kit.start(tmp_path, monkeypatch, request, signing_key)
    try:
        if request.param == "postgres":
            path = rbac.store_path()
            record_documents.at(path).write_text(path.read_text())
        yield lambda role: signin_kit.client_for(app, signing_key, role)
    finally:
        stop()
        for world in cache.values():
            world.close()


@contextmanager
def in_workspace(workspace):
    token = paths.set_tenant(workspace)
    try:
        yield
    finally:
        paths.reset_tenant(token)


def governance(world, label="contract", *, detail=""):
    return world.create_approval(
        f"external:helpdesk:review_{label}", scope=f"Synthetic {label}", risk="high", detail=detail,
        provenance="external_agents", requested_by="agent:helpdesk",
    )


def exact(client, approval_id):
    return client.get("/approvals", params={"review": approval_id})


def assert_exact_privacy(response, status):
    assert response.status_code == status, response.status_code
    assert response.headers["Cache-Control"] == "private, no-store"
    assert response.headers["Referrer-Policy"] == "no-referrer"


def article(response, approval_id):
    match = re.search(rf'<article\b[^>]*\bid="approval-{approval_id}".*?</article>', response.text, re.S)
    assert match is not None, response.status_code
    return match.group()


def test_exact_view_uses_the_same_card_and_no_pending_list(installation, monkeypatch):
    world = _shared._world()
    first = governance(world, "separate")
    bound = build_approval_card(
        action="external:helpdesk:review_contract", summary="Review this synthetic contract",
        target_label="Synthetic contract A", target={"contract": "A"}, parameters={}, parameter_summary=["Review once"],
        actor="agent:helpdesk", workspace="local", role="external_agent_operator", authority_versions={},
        input_versions={}, credential_versions={}, budget={}, expires_at=time.time() + 600,
        known_effects=["The contract is reviewed"], unresolved_assumptions=[],
        before="Not reviewed", after="Reviewed", irreversible=False,
    )
    wanted = governance(world, detail=encode_approval_detail(bound))
    world.create_approval("Private work", requested_by="user:operator")
    client = installation("approver")
    legacy = client.get(f"/approvals#approval-{wanted}")
    assert legacy.status_code == 200
    assert legacy.headers["Referrer-Policy"] == "same-origin"
    assert 'id="ap-count">2 waiting' in legacy.text
    assert "1 more you cannot open" in legacy.text
    assert f'id="approval-{first}"' in legacy.text
    expected = article(legacy, wanted)
    assert f'data-binding="{bound["binding_sha256"]}"' in expected
    seen = []
    original = world.get_approval

    def tracked(approval_id, **kwargs):
        seen.append(approval_id)
        return original(approval_id, **kwargs)

    with monkeypatch.context() as bounded:
        bounded.setattr(world, "get_approval", tracked)
        bounded.setattr(world, "pending_approvals", lambda: pytest.fail("the exact page read the queue"))
        result = exact(client, wanted)
    assert_exact_privacy(result, 200)
    assert seen == [wanted]
    assert article(result, wanted) == expected
    assert f'id="approval-{first}"' not in result.text
    assert 'id="ap-count"' not in result.text and "more you cannot open" not in result.text
    assert "data-approvals-badge" not in result.text
    assert '<a href="/approvals">' in result.text
    assert world.get_approval(wanted).status == "pending"


def test_missing_private_and_decided_reviews_share_one_silent_response(installation, monkeypatch):
    world = _shared._world()
    mine = world.create_approval("My synthetic work", requested_by="user:approver")
    private = world.create_approval("Private synthetic work", requested_by="user:operator")
    decided = governance(world, "finished")
    approver = installation("approver")
    assert exact(approver, decided).status_code == 200
    denied = approver.post(f"/api/v1/approvals/{decided}/deny", json={})
    assert denied.status_code == 204, denied.text

    def queue_read():
        pytest.fail("the exact page read the queue")

    monkeypatch.setattr(world, "pending_approvals", queue_read)
    mine_result = exact(approver, mine)
    assert mine_result.status_code == 200
    assert f'id="approval-{mine}"' in mine_result.text
    for unavailable in (private, decided, decided + 1):
        result = exact(approver, unavailable)
        assert_exact_privacy(result, 404)
        assert "This approval is not available to review." in result.text
        assert 'data-ap-decide=' not in result.text
        assert f'id="approval-{unavailable}"' not in result.text
        assert "Private synthetic work" not in result.text and "Synthetic finished" not in result.text


def test_exact_read_requires_role_page_and_key_permission_before_data(installation, monkeypatch):
    from maverick_dashboard import app as dashboard

    wanted = governance(_shared._world())
    monkeypatch.setattr(dashboard, "_world", lambda: pytest.fail("approval world opened before authorization"))
    viewer = installation("viewer")
    assert_exact_privacy(exact(viewer, wanted), 403)
    html = viewer.get("/approvals", params={"review": wanted}, headers={"Accept": "text/html"})
    assert_exact_privacy(html, 403)
    assert html.headers["X-Frame-Options"] == "DENY"
    assert "Content-Security-Policy" in html.headers
    with closing(TestClient(dashboard.app, base_url="http://127.0.0.1", root_path="/dashboard",
                            headers=viewer.headers)) as mounted:
        response = mounted.get("/dashboard/approvals", params={"review": wanted})
        assert_exact_privacy(response, 403)
    approver = installation("approver")
    with monkeypatch.context() as key:
        # Model a verified read-only key after auth has capped the owner's role.
        key.setattr(auth, "api_key_permissions", lambda _: frozenset({"view"}))
        assert_exact_privacy(exact(approver, wanted), 403)
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({"/approvals": {"approver": False}}))
    assert_exact_privacy(exact(approver, wanted), 403)


def test_exact_authentication_and_redirect_keep_private_headers(installation):
    from maverick_dashboard.app import app

    with closing(TestClient(app, base_url="http://127.0.0.1",
                            headers={"Origin": "http://127.0.0.1"})) as anonymous:
        assert_exact_privacy(exact(anonymous, 1), 401)
        nav = anonymous.get("/approvals?review=1", headers={"Accept": "text/html"}, follow_redirects=False)
        assert_exact_privacy(nav, 302)
        assert nav.headers["Location"].startswith("/auth/login?")
        ordinary = anonymous.get("/approvals", headers={"Accept": "text/html"}, follow_redirects=False)
        assert ordinary.status_code == 302
        assert ordinary.headers["Referrer-Policy"] == "same-origin"
        assert ordinary.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize(("failure", "status"), [(WorldBackendUnreadable, 503), (RuntimeError, 500)])
def test_exact_approval_errors_keep_private_headers(installation, monkeypatch, failure, status):
    from maverick_dashboard import app as dashboard

    def unreadable(*args, **kwargs):
        raise failure("Synthetic records read failed.")

    monkeypatch.setattr(dashboard, "_world", unreadable)
    approach = installation("approver")
    with closing(TestClient(dashboard.app, base_url="http://127.0.0.1", headers=approach.headers,
                            raise_server_exceptions=False)) as client:
        assert_exact_privacy(exact(client, 1), status)
        html = client.get("/approvals?review=1", headers={"Accept": "text/html"})
        assert_exact_privacy(html, status)
        assert "Synthetic records read failed" not in html.text


def test_approval_header_rule_does_not_change_other_methods_or_routes(installation):
    client = installation("approver")
    for path in ("/?review=1", "/approvals?other=1"):
        response = client.get(path)
        assert response.status_code == 200
        assert response.headers["Referrer-Policy"] == "same-origin"
        assert response.headers["Cache-Control"] == "private, no-store"
    response = client.post("/approvals?review=1")
    assert response.status_code == 405
    assert response.headers["Referrer-Policy"] == "same-origin"
    assert response.headers["Cache-Control"] == "no-store"
    assert_exact_privacy(client.get("/approvals/?review=1", follow_redirects=False), 307)


def test_exact_read_rejects_ambiguous_or_out_of_range_ids_without_reads(installation, monkeypatch):
    from maverick_dashboard import app as dashboard

    client = installation("approver")
    monkeypatch.setattr(dashboard, "_world", lambda: pytest.fail("malformed review opened the approval world"))
    for query in ("review=", "review=0", "review=-1", "review=01", "review=1&review=2",
                  "review=%E2%91%A0", "review=9223372036854775808", "review=" + "9" * 92):
        result = client.get(f"/approvals?{query}")
        assert_exact_privacy(result, 404)
        assert 'data-ap-decide=' not in result.text


def test_current_employee_grant_and_receipt_are_needed_for_each_exact_read(installation, monkeypatch, tmp_path):
    from maverick import audit

    signin_kit.configure(tmp_path, "[features]\nemployee_content_access_requests = true\n")
    world = _shared._world()
    wanted = world.create_approval("Authorized synthetic work", requested_by="user:operator")
    resource = content_access.approval_resource(world.get_approval(wanted), world)
    grant = {"id": "ECA-synthetic-fixture", "tenant": content_access.tenant(), "owner": resource["owner"],
             "requester": "user:approver", "resource_kind": "approval", "resource_id": resource["resource_id"],
             "resource_revision": resource["resource_revision"], "status": "approved", "purpose": "review",
             "expires_at": time.time() + 600, "reviewed_by": "user:admin"}
    receipts = []
    allow_receipt = True

    def record(kind, *args, **fields):
        if kind == "employee_content_read":
            receipts.append(fields["resource_id"])
            return allow_receipt
        return original(kind, *args, **fields)

    original = audit.record
    monkeypatch.setattr(audit, "record", record)
    monkeypatch.setattr(content_access.STORE, "list", lambda: [grant])
    approver = installation("approver")
    assert exact(approver, wanted).status_code == 200
    assert receipts == [str(wanted)]
    allow_receipt = False
    assert exact(approver, wanted).status_code == 404
    assert receipts == [str(wanted)] * 2
    allow_receipt = True
    grant["resource_revision"] = "old-revision"
    assert exact(approver, wanted).status_code == 404
    assert receipts == [str(wanted)] * 2


def test_exact_read_matches_pending_queue_scope(installation, monkeypatch):
    # A PostgreSQL compatibility read must still include a visible unbound row.
    # SQLite intentionally uses separate files, and must not find it here.
    postgres_mode = record_documents.using_postgres()
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "0")
    monkeypatch.setenv("MAVERICK_PG_RLS", "0")
    config.reset_config_cache()
    with in_workspace(None):
        unbound = governance(_shared._world(), "unbound")
    with in_workspace("foreign-review-workspace"):
        foreign = governance(_shared._world(), "foreign")
        foreign_last = governance(_shared._world(), "another_foreign")
    with in_workspace("current-review-workspace"):
        here = governance(_shared._world(), "here")
    # Tenant SQLite files use independent ID sequences. The second foreign ID
    # is absent in the current file instead of colliding with its own first ID.
    not_here = foreign if postgres_mode else foreign_last
    monkeypatch.setenv("MAVERICK_TENANT", "current-review-workspace")
    config.reset_config_cache()
    client = installation("approver")
    old = client.get("/approvals")
    assert old.status_code == 200, old.text
    assert article(exact(client, here), here) == article(old, here)
    assert exact(client, not_here).status_code == 404
    assert "Synthetic foreign" not in old.text
    if postgres_mode:
        assert article(exact(client, unbound), unbound) == article(old, unbound)
        monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
        config.reset_config_cache()
        assert exact(client, unbound).status_code == 404


def test_exact_review_query_is_not_logged():
    from maverick_dashboard.app import _CallbackAccessLogFilter

    record = logging.LogRecord("uvicorn.access", logging.INFO, __file__, 0, "%s %s %s %s %s",
                               ("local", "GET", "/dashboard/approvals?review=824", "1.1", 404), None)
    assert _CallbackAccessLogFilter().filter(record)
    assert record.getMessage() == "local GET /dashboard/approvals?[redacted] 1.1 404"
