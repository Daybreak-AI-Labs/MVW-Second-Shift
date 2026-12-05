"""Read exact approvals and submit reviewed outside-agent screening decisions."""

from __future__ import annotations

import re
from hmac import compare_digest

from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from maverick.agent_trust import valid_agent_id
from maverick.approval_cards import ApprovalCardError, decode_approval_detail, digest, require_current_approval_card
from maverick.channel_approvals import CONFIRM_RISKS, approval_requires_acknowledgement, separate_approver_refusal
from maverick.config import config_source_errors, load_config, single_read
from maverick.paths import current_tenant_id_strict
from maverick.safety.dual_control import allow_self_approval, includes_person, person_key
from maverick.safety.secret_detector import redact, scan
from maverick.world_records import Approval

from ._shared import _world
from .approval_decisions import REJECTION_REASON_LIMIT
from .approval_queue_operations import guard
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
_STALE = "The request or its review state changed. Find the approval and review it again."
_MISSING = "No waiting approval you can open has that exact ID."


class DecisionReview(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    approval_id: int = Field(ge=1, le=_MAX_APPROVAL_ID)
    review_revision: str = Field(min_length=64, max_length=64, pattern=r"^[0-9a-f]{64}$")
    confirmed: bool
    receipt_only: bool = False

    @field_validator("confirmed")
    @classmethod
    def confirmed_by_reviewer(cls, value: bool) -> bool:
        if not value:
            raise ValueError("Confirm the reviewed decision.")
        return value


class ApproveReview(DecisionReview):
    acknowledged: bool = False
    confirmation: str = Field(default="", max_length=64)


class RejectReview(DecisionReview):
    reason: str | None = Field(default=None, max_length=REJECTION_REASON_LIMIT)

    @model_validator(mode="after")
    def reject_reason_on_receipt_check(self) -> RejectReview:
        if self.receipt_only and "reason" in self.model_fields_set:
            raise ValueError("Check the decision without a reason.")
        return self


def _safe_label(value: str | None, *, max_length: int = _MAX_LABEL) -> str:
    if not isinstance(value, str) or len(value) > 500:
        return ""
    try:
        text, _ = redact(" ".join(value.split()))
        # Humanized operation names can expose a token joined to another word
        # by an underscore. Scan the intact suffix at each visible separator.
        if any(scan(text[match.end():]) for match in _LABEL_JOINERS.finditer(text, 0, max_length)):
            return ""
        return "".join(char for char in text if char.isprintable())[:max_length]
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


def _screening_card(approval: Approval) -> dict | None:
    """Limit in-panel decisions to the ordinary outside-agent screen producer."""
    if approval.provenance != "external_agents" or approval.goal_id or approval.undo_hold:
        return None
    kind, _, operation = approval.action.partition(":")
    agent, _, tool = operation.partition(":")
    if kind != "external" or not valid_agent_id(agent) or not tool:
        return None
    actor = f"agent:{agent}"
    if approval.requested_by != actor:
        return None
    try:
        card = decode_approval_detail(approval.detail)
        if card is None:
            return None
        card = require_current_approval_card(card)
    except ApprovalCardError:
        return None
    if (card["action"] != approval.action
            or card["target"]["sha256"] != digest({"agent_id": agent, "tool": tool})
            or card["authority"] != {
                "actor": actor, "workspace": current_tenant_id_strict() or "local",
                "role": "external_agent_operator",
                "versions": {"request_schema": "second-shift.operation-approval.v1"},
            }
            or card["budget"] != {"state": "governed_again_at_execution"}
            or card["consequences"]["irreversible"]):
        return None
    return card


def _screening_review(world, approval: Approval, who: str, summary: dict) -> tuple[str, str, dict] | None:
    if (approval.status != "pending" or approval.claimed_by not in (None, "", who)
            or not summary.get("target") or not summary.get("risk")):
        return None
    card = _screening_card(approval)
    if card is None or summary["target"] != card["target"]["label"]:
        return None
    effect = _safe_label(card["summary"])
    if not effect:
        return None
    state = world.approval_state(approval.id)
    if (not state or state["status"] != "pending"
            or (state["audit_pending_count"] and world.approval_has_pending_finalization(approval.id))):
        return None
    # The source card includes the attributed request detail only when it
    # can be displayed. Do not retrieve the agent's raw screening inputs.
    description = next((line for line in card["parameters"]["summary"] if line.startswith("The agent says: ")), "")
    safe_description = _safe_label(description, max_length=500)
    if safe_description:
        effect = f"{effect}. {safe_description}"
    return card["binding_sha256"], effect, state


def _approval_blocked(world, approval: Approval, who: str, state: dict) -> bool:
    return (
        includes_person(state["approvers"], who)
        or bool(separate_approver_refusal(world, approval, who))
        or (state["approvals_required"] > 1 and person_key(approval.requested_by) == person_key(who)
            and not allow_self_approval())
    )


def _reviewed_vote(world, approval: Approval, who: str, status: str,
                   screening: tuple[str, str, dict]) -> tuple[dict, dict] | None:
    binding, effect, state = screening
    approving = status == "approved"
    if approving and _approval_blocked(world, approval, who, state):
        return None
    reviewed = guard(world, approval, who, status, binding, state=state)
    display = {"summary": effect}
    if approving:
        acknowledgement = approval.risk in CONFIRM_RISKS and approval_requires_acknowledgement()
        reviewed["acknowledgement_required"] = acknowledgement
        display.update(
            acknowledgement_required=acknowledgement,
            typed_confirmation_required=acknowledgement and approval.risk == "critical",
            approved_count=state["approved_count"],
            approvals_required=state["approvals_required"],
        )
    kind = "workspace-copilot-approval-v1" if approving else "workspace-copilot-rejection-v1"
    revision = digest({"kind": kind, "review": reviewed})
    reviewed["receipt_revision"] = revision
    display["review_revision"] = revision
    return reviewed, display


def _require_page(request: Request) -> None:
    from .app import require_page_visible

    require_permission(request, "approve", api_scope="approvals:decide")
    try:
        with display_visibility_reads(strict=True):
            require_page_visible(request, "/approvals")
    except VisibilityStoreError as exc:
        raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc


def _read_approval(request: Request, approval_id: int, *, pending_only: bool = True):
    try:
        load_config()
        if config_source_errors():
            raise ValueError("Approval configuration is unavailable.")
        world = _world()
        approval = world.get_approval(approval_id)
        # Both backends apply the native queue's workspace scope here. The
        # status check lets one indexed read enforce pending queue membership.
        if (approval is None or (pending_only and approval.status != "pending")
                or not can_read_approval(request, approval, world)):
            raise HTTPException(404, _MISSING, headers=_PRIVATE)
        return world, approval
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001 -- storage, policy and decoding errors may contain private text
        raise HTTPException(503, "The approval could not be read. Try again.", headers=_PRIVATE) from exc


@router.get("/approval")
def exact_approval(request: Request, response: Response) -> dict:
    from .api import _supervisor

    with single_read(fresh=True):
        _require_page(request)
        values = request.query_params.getlist("approval_id")
        if (len(values) != 1 or not _APPROVAL_ID.fullmatch(values[0])
                or int(values[0]) > _MAX_APPROVAL_ID):
            raise HTTPException(422, "Enter one exact approval ID from Approvals.", headers=_PRIVATE)
        world, approval = _read_approval(request, int(values[0]))
        try:
            summary = _summary(approval)
            who = _supervisor(request)
            screening = _screening_review(world, approval, who, summary)
            if screening is not None:
                for status, field in (("denied", "rejection"), ("approved", "approval")):
                    vote = _reviewed_vote(world, approval, who, status, screening)
                    if vote is not None:
                        summary[field] = vote[1]
        except Exception as exc:  # noqa: BLE001 -- private storage and card errors
            raise HTTPException(503, "The approval could not be read. Try again.", headers=_PRIVATE) from exc
    response.headers.update(_PRIVATE)
    return summary


def _decision_response(request: Request, world, approval: Approval, command: DecisionReview, status: str) -> Response:
    from .api import _approval_decision_response, _audit_approval_decision, _decide_approval, _supervisor
    from .approval_authority import require_approval_authority

    approval_id = approval.id
    who = _supervisor(request)
    approving = status == "approved"
    event_id = world.approval_audit_event_id(approval_id, status, who)

    def read_receipt() -> Response | None:
        event = world.get_approval_audit_event(event_id)
        if event is None:
            return None
        if (not event.matches(approval_id, status, who) or event.review_revision is None
                or not compare_digest(event.review_revision, command.review_revision)):
            raise HTTPException(409, _STALE, headers=_PRIVATE)
        require_approval_authority(request, action="approval.approve" if approving else "approval.deny",
                                   resource=str(approval_id))
        delivered = event.delivered_at is not None or _audit_approval_decision(world, event)
        return _approval_decision_response(world, event, delivered, report_state_read=approving)

    receipt = read_receipt()
    if receipt is not None:
        return receipt
    if command.receipt_only:
        raise HTTPException(409, "No matching decision was recorded. Find the approval and review it again.",
                            headers=_PRIVATE)

    screening = _screening_review(world, approval, who, _summary(approval))
    review = _reviewed_vote(world, approval, who, status, screening) if screening is not None else None
    if review is not None and compare_digest(review[0]["receipt_revision"], command.review_revision):
        reviewed, _ = review
        fields = {"confirmed", "acknowledged", "confirmation"} if approving else {"reason"}
        payload = command.model_dump(include=fields, exclude_none=True)
        try:
            return _decide_approval(request, approval_id, payload, status,
                                    binding=reviewed["binding"], reviewed=reviewed)
        except HTTPException as exc:
            if exc.status_code not in (404, 409):
                raise
            # A concurrent replay may have accepted this exact review while
            # the native voter was checking its locked snapshot.
            receipt = read_receipt()
            if receipt is not None:
                return receipt
            raise
    # The vote may also have landed between the initial read and preflight.
    receipt = read_receipt()
    if receipt is not None:
        return receipt
    raise HTTPException(409, _STALE, headers=_PRIVATE)


def _submit_decision(request: Request, command: DecisionReview, status: str) -> Response:
    from .app import _require_same_origin

    _require_same_origin(request)
    with single_read(fresh=True):
        _require_page(request)
        world, approval = _read_approval(request, command.approval_id, pending_only=False)
        try:
            response = _decision_response(request, world, approval, command, status)
        except HTTPException as exc:
            exc.headers = {**(exc.headers or {}), **_PRIVATE}
            raise
        except Exception as exc:  # noqa: BLE001 -- receipt, policy and decoding failures
            raise HTTPException(503, "The outcome could not be read. Check the decision.",
                                headers=_PRIVATE) from exc
    response.headers.update(_PRIVATE)
    return response


@router.post("/approval/reject", status_code=204)
def reject_approval(request: Request, command: RejectReview) -> Response:
    return _submit_decision(request, command, "denied")


@router.post("/approval/approve", status_code=204)
def approve_approval(request: Request, command: ApproveReview) -> Response:
    return _submit_decision(request, command, "approved")
