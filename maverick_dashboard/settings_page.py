"""The Settings page: the everyday settings, changed in the product by an administrator.

Each setting shows its current value, where that value comes from and a one-line
explanation. A change is confirmed in the page and saved through
``/api/v1/settings``, so it has the same permission, same-origin and audit checks as the API. A setting
the deployment locks is shown but cannot be changed. The page never receives a secret: a credential
setting holds a variable name, and the page shows whether that variable is set.

Only administrators may open it.
"""
from __future__ import annotations

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from maverick import editable_settings

from .auth import require_permission
from .platform_settings import cards

# Both Copilot's menu and its exact lookup use the same titles and IDs as the
# native page. These links never include saved settings or platform state.
SETTINGS_LINK_GROUPS = (
    ("Settings sections", tuple((section.id, section.title, f"/settings#section-{section.id}")
                                for section in editable_settings.SECTIONS)),
    ("Platform checks", tuple((platform, title, f"/settings#platform-title-{platform}")
                              for platform, (title, _) in editable_settings._PLATFORMS.items())),
)


def _settings_view() -> dict:
    found = editable_settings.describe()
    platform = next(section for section in found["sections"] if section["id"] == "platform_checks")
    found["platform_cards"] = cards(platform["settings"])
    found["platform_schedule"] = {row["key"]: row for row in platform["settings"]
                                  if row["key"] in {"agent_watch.enable", "agent_watch.sync_minutes"}}
    return found


def create_settings_page_router(templates: Jinja2Templates) -> APIRouter:
    router = APIRouter(tags=["settings-page"])

    @router.get("/settings", response_class=HTMLResponse, include_in_schema=False)
    async def settings_page(request: Request) -> HTMLResponse:
        require_permission(request, "admin")
        found = await run_in_threadpool(_settings_view)
        return templates.TemplateResponse(
            request, "settings.html", found, headers={"Cache-Control": "private, no-store"})

    return router
