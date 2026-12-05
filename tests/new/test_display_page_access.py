"""Signed display checks run in order in the same worker call as rendering."""
from __future__ import annotations

from contextvars import ContextVar

import pytest
from anyio import to_thread
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from maverick import config, outside_roster, paths, world_model
from maverick.oidc import VerifiedPrincipal
from maverick_dashboard import app as dashboard
from maverick_dashboard import auth, ip_allowlist

ORIGIN = "http://127.0.0.1"
TENANT = "display-test-workspace"


@pytest.fixture
def signed_display(tmp_path, monkeypatch):
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    monkeypatch.setenv("MAVERICK_MFA_REQUIRE", "0")
    for name in ("MAVERICK_CLIENT_ID", "MAVERICK_TENANT", "MAVERICK_DASHBOARD_TOKEN",
                 "MAVERICK_DASHBOARD_ADMINS", "MAVERICK_DASHBOARD_REQUIRE_AUTH"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(world_model, "DEFAULT_DB", tmp_path / "world.db")
    (tmp_path / "config.toml").write_text('[dashboard]\ndefault_role = "operator"\n', encoding="utf-8")
    config.reset_config_cache()

    principal = VerifiedPrincipal("display-user", "https://issuer.example", "second-shift", {"via": "session"})
    dispatch = ContextVar("test_display_worker_dispatch", default=None)
    events = []
    block = set()
    original_run = to_thread.run_sync
    original_bind = auth._bind_identity
    original_visibility = dashboard.require_page_visible
    original_render = dashboard.templates.TemplateResponse

    async def observe_run(function, *args, **kwargs):
        def invoke(*worker_args):
            token = dispatch.set(object())
            try:
                return function(*worker_args)
            finally:
                dispatch.reset(token)

        return await original_run(invoke, *args, **kwargs)

    def resolve(**_):
        assert dispatch.get() is not None
        assert paths.explicit_tenant_id() is None
        events.append(("verify", dispatch.get()))
        return principal

    def choose(request, resolved):
        assert resolved is principal and dispatch.get() is events[-1][1]
        return "principal_selection", TENANT

    def bind(connection, resolved, choice):
        assert dispatch.get() is None and paths.explicit_tenant_id() is None
        result = original_bind(connection, resolved, choice)
        assert paths.explicit_tenant_id() == TENANT
        events.append(("bind", dispatch.get()))
        return result

    def observe_check(name, request):
        assert dispatch.get() is not None
        assert auth.caller_principal(request) == principal.principal
        assert paths.explicit_tenant_id() == TENANT
        assert request.state.workspace_expected_tenant == TENANT
        events.append((name, dispatch.get()))

    def workspace_allows(request):
        observe_check("workspace", request)
        return request.url.path not in block

    def visibility(request, path):
        observe_check("visibility", request)
        if "visibility" in block:
            raise HTTPException(status_code=403, detail="this page is not enabled for your role")
        return original_visibility(request, path)

    def render(request, name, *args, **kwargs):
        if name in {"home.html", "external_agents.html", "approvals.html"}:
            observe_check("render", request)
        return original_render(request, name, *args, **kwargs)

    monkeypatch.setattr(to_thread, "run_sync", observe_run)
    monkeypatch.setattr(auth, "_resolve_principal", resolve)
    monkeypatch.setattr(auth, "_tenant_pin_choice", choose)
    monkeypatch.setattr(auth, "_bind_identity", bind)
    monkeypatch.setattr(ip_allowlist, "workspace_allows", workspace_allows)
    monkeypatch.setattr(dashboard, "require_page_visible", visibility)
    monkeypatch.setattr(dashboard.templates, "TemplateResponse", render)
    try:
        client = TestClient(dashboard.app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
        yield client, events, block
    finally:
        config.reset_config_cache()


@pytest.mark.parametrize("path", ["/", "/external-agents", "/approvals"])
def test_signed_display_checks_share_the_render_dispatch_after_pinning(signed_display, path):
    client, events, _ = signed_display
    result = client.get(path)
    assert result.status_code == 200, result.text
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace", "visibility", "render"]
    assert events[2][1] is events[3][1] is events[4][1]
    assert events[0][1] is not events[2][1]


def test_workspace_policy_denial_prevents_the_visibility_check(signed_display):
    client, events, block = signed_display
    block.add("/approvals")
    result = client.get("/approvals")
    assert result.status_code == 403
    assert result.json()["detail"] == ip_allowlist.BLOCKED_MESSAGE
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace"]


def test_visibility_denial_prevents_page_data_reads(signed_display, monkeypatch):
    client, events, block = signed_display
    block.add("visibility")

    def unexpected_read():
        pytest.fail("Page data was read before the visibility check passed.")

    monkeypatch.setattr(dashboard, "_world", unexpected_read)
    result = client.get("/approvals")
    assert result.status_code == 403
    assert result.json()["detail"] == "this page is not enabled for your role"
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace", "visibility"]


def test_outside_agents_preserves_blank_and_repeated_filters(signed_display, monkeypatch):
    client, _, _ = signed_display
    build = outside_roster.build
    filters = []

    def capture(agents, found, *, level, platform):
        filters.append((level, platform))
        return build(agents, found, level=level, platform=platform)

    monkeypatch.setattr(outside_roster, "build", capture)
    assert client.get("/external-agents").status_code == 200
    assert client.get("/external-agents?level=found&level=connected&platform=custom&platform=").status_code == 200
    assert filters == [("", ""), ("connected", "")]


def test_mutation_checks_the_expected_workspace_before_visibility(signed_display):
    client, events, _ = signed_display
    path = "/api/v1/external-agents/display-test/reset-budget"
    denied = client.post(path, headers={"X-Second-Shift-Expected-Tenant": "another-workspace"}, json={})
    assert denied.status_code == 409
    assert "active workspace changed" in denied.json()["detail"]
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace"]

    events.clear()
    current = client.post(path, headers={"X-Second-Shift-Expected-Tenant": TENANT}, json={})
    assert current.status_code == 403  # The role cannot reset an agent's budget.
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace", "visibility"]
    assert events[2][1] is not events[3][1]


def test_other_signed_get_keeps_separate_worker_checks(signed_display):
    client, events, _ = signed_display
    result = client.get("/api/v1/approvals/waiting-count")
    assert result.status_code == 200
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace", "visibility"]
    assert events[2][1] is not events[3][1]


def test_mounted_display_keeps_the_global_checks(signed_display):
    _, events, block = signed_display
    outer = FastAPI()
    outer.mount("/dashboard", dashboard.app)
    client = TestClient(outer, base_url=ORIGIN, headers={"Origin": ORIGIN})

    response = client.get("/dashboard/approvals")
    assert response.status_code == 200, response.text
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace", "visibility", "render"]
    assert len({dispatch for _, dispatch in events[2:]}) == 3

    events.clear()
    block.add("visibility")
    assert client.get("/dashboard/approvals").status_code == 403
    assert [phase for phase, _ in events] == ["verify", "bind", "workspace", "visibility"]
