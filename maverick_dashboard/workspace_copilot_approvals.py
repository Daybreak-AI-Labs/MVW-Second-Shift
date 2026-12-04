"""Read one pending approval the dashboard caller may open. Decisions stay on the native card."""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Request, Response

from maverick.config import config_source_errors, load_config, single_read
from maverick.safety.secret_detector import redact, scan
from maverick.world_records import Approval

from ._shared import _world
from .auth import require_permission
from .content_access import can_read_approval
from .identity_format import humanize
from .ui_visibility import VisibilityStoreError, display_visibility_reads

router = APIRouter(prefix="/api/v1/workspace-copilot", tags=["workspace-copilot"])

_PRIVATE = {"Cache-Control": "private, no-store"}
_APPROVAL_ID = re.compile(r"[1-9][0-9]{0,9}")
_MAX_APPROVAL_ID = 2_147_483_647  # PostgreSQL approvals use SERIAL.
_MAX_LABEL = 160
_LABEL_JOINERS = re.compile(r"[_-](?=[A-Za-z0-9])")
_RISKS = frozenset({"low", "medium", "high", "critical"})


def _safe_label(value: str | None) -> str:
    if not isinstance(value, str) or len(value) > 500:
        return ""
    try:
        text, _ = redact(" ".join(value.split()))
        # Humanized operation names can expose a token joined to another word
        # by an underscore. Scan the intact suffix at each visible separator.
        if any(scan(text[match.end():]) for match in _LABEL_JOINERS.finditer(text, 0, _MAX_LABEL)):
            return ""
        return "".join(char for char in text if char.isprintable())[:_MAX_LABEL]
    except Exception:  # noqa: BLE001 -- omit unchecked text
        return ""


def _summary(approval: Approval) -> dict:
    from .app import _approval_queue_context

    # Match the title and target on the native card. Only the display labels
    # are projected, without the card's detailed review or decision binding.
    context = _approval_queue_context([approval])
    action = context["approval_actions"][approval.id]
    parts = action.split(":")
    if approval.provenance == "external_agents" and len(parts) == 3 and parts[0] == "external":
        action = parts[2]

    result = {
        "id": approval.id,
        "label": humanize(_safe_label(action)) or f"Approval {approval.id}",
        "href": f"/approvals#approval-{approval.id}",
    }
    if approval.risk in _RISKS:
        result["risk"] = approval.risk
    card = context["cards"].get(approval.id)
    target = ((card or {}).get("target") or {}).get("label") or context["approval_scopes"][approval.id]
    label = _safe_label(target)
    if label:
        result["target"] = label
    return result


def _read_approval(request: Request, approval_id: int) -> dict | None:
    try:
        load_config()
        if config_source_errors():
            raise ValueError("Approval configuration is unavailable.")
        world = _world()
        approval = world.get_approval(approval_id)
        # Both backends apply the native queue's workspace scope here. The
        # status check lets one indexed read enforce pending queue membership.
        if approval is None or approval.status != "pending" or not can_read_approval(request, approval, world):
            return None
        return _summary(approval)
    except Exception as exc:  # noqa: BLE001 -- storage, policy and decoding errors may contain private text
        raise HTTPException(503, "The approval could not be read. Try again.", headers=_PRIVATE) from exc


@router.get("/approval")
def exact_approval(request: Request, response: Response) -> dict:
    from .app import require_page_visible

    with single_read(fresh=True):
        require_permission(request, "approve", api_scope="approvals:decide")
        try:
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/approvals")
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc
        values = request.query_params.getlist("approval_id")
        if (len(values) != 1 or not _APPROVAL_ID.fullmatch(values[0])
                or int(values[0]) > _MAX_APPROVAL_ID):
            raise HTTPException(422, "Enter one exact approval ID from Approvals.", headers=_PRIVATE)
        approval = _read_approval(request, int(values[0]))
    if approval is None:
        raise HTTPException(404, "No waiting approval you can open has that exact ID.", headers=_PRIVATE)
    response.headers.update(_PRIVATE)
    return approval
