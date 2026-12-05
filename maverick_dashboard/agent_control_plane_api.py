"""Closed operator API for the Agent Control Plane.

Reads (status, roster, ledger) are open to viewers/auditors; the verbs mirror
``maverick control-plane`` and carry the caller's identity on an attempted
control-plane audit row. ``audit_written`` reports acceptance of that row;
signing remains deployment policy. The plane's own gate
(``[control_plane] enable``) is enforced by the core module, so a disabled
deployment answers 403 here.
"""

from __future__ import annotations

import re
from contextlib import nullcontext
from hmac import compare_digest
from threading import Lock
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from starlette.concurrency import run_in_threadpool

from maverick import agent_control_plane as acp
from maverick import agent_trust, external_agents
from maverick.approval_cards import digest
from maverick.audit import AuditRefused
from maverick.config import single_read
from maverick.paths import current_tenant_id_strict
from maverick.record_documents import using_postgres
from maverick.revocation import Revocation, RevocationRegistry
from maverick.revocation import shared as revocations
from maverick.safety.secret_detector import redact

from .auth import caller_principal, has_permission, require_page_permission, require_permission
from .ui_visibility import VisibilityStoreError, display_visibility_reads

_PRIVATE = {"Cache-Control": "private, no-store"}
_REVIEWED_PG_ADMISSION = Lock()
_ISOLATION_STALE = "The agent or its isolation changed. Review the current record before trying again."
_ISOLATION_UNAVAILABLE = "The isolation could not be checked. Try again."
_ISOLATION_UNCERTAIN = "The isolation may have changed. Check Agent controls and Audit trail before reviewing again."
_FLEET_STALE = {
    "release": "The group or its isolations changed. Review the group again.",
    "resume": "The group or its pauses changed. Review the group again.",
    "suspend": "The group or its agents changed. Review the group again.",
}
_FLEET_EMPTY = {
    "release": "No protected isolations match this group.",
    "resume": "No paused agents or people match this group.",
    "suspend": "No active agents or people match this group.",
}


def reviewed_control_admission():
    # Queue reviewed calls before they lease principal records. Workers share an
    # effect fence, but each has its own pool for the holder's dependent writes.
    return _REVIEWED_PG_ADMISSION if using_postgres() else nullcontext()


Principal = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=128,
                      pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:@-]{0,127}$"),
]
OpaquePrincipal = Annotated[
    str,
    StringConstraints(strict=True, min_length=1, max_length=512),
]
Reason = Annotated[str, StringConstraints(strict=True, min_length=1, max_length=500)]
ToolName = Annotated[
    str, StringConstraints(strict=True, min_length=1, max_length=64,
                           pattern=r"^[A-Za-z0-9_.-]{1,64}$"),
]


class _StrictModel(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, extra="forbid", strict=True)


class ReasonIn(_StrictModel):
    reason: Reason


class PrincipalIn(_StrictModel):
    principal: OpaquePrincipal


class PrincipalReasonIn(ReasonIn):
    principal: OpaquePrincipal


ReviewRevision = Annotated[str, StringConstraints(strict=True, pattern=r"^[a-f0-9]{64}$")]


class PrincipalResumeIn(PrincipalIn):
    review_revision: ReviewRevision | None = None


class PrincipalSuspendIn(PrincipalReasonIn):
    review_revision: ReviewRevision | None = None


class IsolationReviewIn(PrincipalIn):
    verb: Literal["contain", "release"]
    reason: Reason | None = None
    selection_revision: ReviewRevision | None = None

    @model_validator(mode="after")
    def check_reason(self):
        if self.verb == "contain" and not (self.reason or "").strip():
            raise ValueError("isolation requires a reason")
        if self.verb == "release" and self.reason is not None:
            raise ValueError("end isolation does not accept a reason")
        return self


class IsolationApplyIn(IsolationReviewIn):
    review_revision: ReviewRevision


class UnenrolledReleaseIn(PrincipalIn):
    unenrolled_only: Literal[True] | None = None


class UnenrolledContainIn(UnenrolledReleaseIn):
    reason: Reason


class AttenuateIn(_StrictModel):
    deny_tools: list[ToolName] = Field(default_factory=list, max_length=64)
    max_risk: str | None = Field(default=None, pattern=r"^(low|medium|high)$")
    max_dollars: float | None = Field(default=None, gt=0, le=1_000_000)
    max_wall_seconds: float | None = Field(default=None, gt=0, le=31_536_000)

    @model_validator(mode="after")
    def require_requested_restriction(self):
        if (
            not self.deny_tools
            and self.max_risk is None
            and self.max_dollars is None
            and self.max_wall_seconds is None
        ):
            raise ValueError("at least one attenuation restriction is required")
        return self


class PrincipalAttenuateIn(AttenuateIn):
    principal: OpaquePrincipal


SelectionText = Annotated[
    str,
    StringConstraints(strict=True, max_length=160),
]
SnapshotDigest = Annotated[
    str,
    StringConstraints(strict=True, pattern=r"^[0-9a-f]{64}$"),
]
FleetReviewVerb = Literal["release", "resume", "suspend"]
IdempotencyKey = Annotated[
    str,
    StringConstraints(
        strict=True,
        min_length=1,
        max_length=160,
        pattern=r"^[A-Za-z0-9._:-]+$",
    ),
]


class BulkSelectIn(_StrictModel):
    """A bounded, tenant-pinned request for an operator-reviewed fleet set."""

    tenant: SelectionText | None = None
    platform: SelectionText | None = None
    verb: FleetReviewVerb | None = None
    reason: Reason | None = None

    @model_validator(mode="after")
    def require_tenant_or_platform(self):
        if self.tenant is None and self.platform is None:
            raise ValueError("selection requires an explicit tenant or platform")
        for field_name, value in (("tenant", self.tenant), ("platform", self.platform)):
            if value is not None and (value != value.strip() or not value.isprintable()):
                raise ValueError(f"{field_name} selection must be exact printable text")
        if self.platform == "":
            raise ValueError("platform selection must be non-empty printable text")
        if self.verb == "suspend" and self.reason is None:
            raise ValueError("a Fleet Pause review requires a reason")
        if self.verb != "suspend" and self.reason is not None:
            raise ValueError("only Fleet Pause reviews accept a reason")
        return self


class BulkSelectionIn(_StrictModel):
    """The exact selection returned by ``/bulk/select``; never a wildcard."""

    schema_name: Literal["second-shift.agent-control-plane-selection.v1"] = Field(
        alias="schema",
    )
    tenant: SelectionText
    platform: SelectionText | None = None
    principals: list[OpaquePrincipal] = Field(min_length=1, max_length=500)
    snapshot_sha256: SnapshotDigest
    captured_at: float = Field(gt=0)
    verb: FleetReviewVerb | None = None

    @model_validator(mode="after")
    def require_canonical_selection(self):
        if self.tenant != self.tenant.strip() or not self.tenant.isprintable():
            raise ValueError("tenant selection must be exact printable text")
        if self.platform is not None and (
            not self.platform
            or self.platform != self.platform.strip()
            or not self.platform.isprintable()
        ):
            raise ValueError("platform selection must be non-empty printable text")
        if self.principals != sorted(set(self.principals)):
            raise ValueError("bulk selection principals must be unique and sorted")
        return self

    def to_core(self) -> acp.BulkSelection:
        return acp.BulkSelection(
            tenant=self.tenant,
            platform=self.platform,
            principals=tuple(self.principals),
            snapshot_sha256=self.snapshot_sha256,
            captured_at=self.captured_at,
            verb=self.verb,
        )


class BulkActionIn(_StrictModel):
    selection: BulkSelectionIn
    verb: Literal["suspend", "resume", "contain", "release"]
    reason: Reason | None = None
    release_after_seconds: float | None = Field(
        default=None,
        gt=0,
        le=31 * 24 * 60 * 60,
    )
    idempotency_key: IdempotencyKey | None = None

    @model_validator(mode="after")
    def require_verb_specific_fields(self):
        needs_reason = self.verb in {"suspend", "contain"}
        if needs_reason and self.reason is None:
            raise ValueError(f"bulk {self.verb} requires a reason")
        if not needs_reason and self.reason is not None:
            raise ValueError(f"bulk {self.verb} does not accept a reason")
        if self.release_after_seconds is not None:
            if self.verb != "contain":
                raise ValueError("release_after_seconds applies only to bulk contain")
            if self.idempotency_key is None:
                raise ValueError("time-boxed bulk containment requires idempotency_key")
        elif self.idempotency_key is not None:
            raise ValueError("idempotency_key applies only to time-boxed bulk containment")
        return self


class TimeboxedContainIn(PrincipalReasonIn):
    release_after_seconds: float = Field(gt=0, le=31 * 24 * 60 * 60)
    idempotency_key: IdempotencyKey


def _actor(request: Request) -> str:
    subject = caller_principal(request) or "authorized-local-operator"
    if not isinstance(subject, str) or not subject.strip() or len(subject) > 512:
        raise HTTPException(status_code=401, detail="an authenticated principal is required")
    return subject.strip()


async def _call(function, *args, **kwargs):
    try:
        return await run_in_threadpool(function, *args, **kwargs)
    except AuditRefused:
        # A mutating core verb writes its state before its terminal audit row.
        # Preserve that distinction for ``_mutation_call`` instead of
        # laundering it into an ordinary dependency outage.
        raise
    except acp.ControlPlaneDisabled as exc:
        raise HTTPException(status_code=403, detail="control_plane_disabled") from exc
    except acp.ControlPlaneDependencyError as exc:
        raise HTTPException(
            status_code=503,
            detail="control plane dependency is unavailable",
        ) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    except acp.ControlPlaneError as exc:
        raise HTTPException(
            status_code=409,
            detail="control plane operation was refused",
        ) from exc
    except (OSError, RuntimeError) as exc:
        raise HTTPException(status_code=503,
                            detail="control plane dependency is unavailable") from exc


def _observed_principal_state(principal: str) -> dict:
    """Re-read one principal without exposing incident reasons or exceptions."""

    try:
        row = acp.lookup(principal)
    except Exception:
        return {"observed": False, "current_state": None}
    if row is None:
        return {"observed": True, "current_state": {"present": False}}
    return {
        "observed": True,
        "current_state": {
            "present": True,
            "state": row.state,
            "revoked": bool(row.revoked),
            "contained": bool(row.contained),
            "deny_tools": list(row.deny_tools),
            "max_risk": row.max_risk,
            "max_dollars": row.max_dollars,
            "max_wall_seconds": row.max_wall_seconds,
        },
    }


async def _mutation_call(
    operation: str,
    principal: str,
    function,
    *args,
    **kwargs,
):
    """Run a verb and distinguish post-effect audit refusal from no effect."""

    try:
        return await _call(function, *args, **kwargs)
    except AuditRefused as exc:
        observation = await run_in_threadpool(_observed_principal_state, principal)
        observed = bool(observation["observed"])
        message = (
            "control action may have changed state, but its required audit was "
            "refused; current state was re-read"
            if observed
            else
            "control action may have changed state, but its required audit was "
            "refused; current state could not be confirmed"
        )
        raise HTTPException(
            status_code=503,
            detail={
                "code": "control_action_audit_refused",
                "message": message,
                "operation": operation,
                "principal": principal,
                "applied": "unknown",
                **observation,
            },
        ) from exc


def _bounded_page(source: acp.ControlPlaneSnapshot, offset: int, limit: int) -> dict:
    total = len(source.rows)
    selected_offset = 0 if total == 0 else offset
    if total > 0 and selected_offset >= total:
        selected_offset = ((total - 1) // limit) * limit
    return source.page(offset=selected_offset, limit=limit)


def _snapshot_payload(offset: int, limit: int) -> dict:
    """Build status and one bounded page from exactly one authority scan."""

    source = acp.snapshot()
    return {
        "status": acp.status(source=source),
        "agents": _bounded_page(source, offset, limit),
    }


def _agent_page(offset: int, limit: int) -> dict:
    source = acp.snapshot()
    return _bounded_page(source, offset, limit)


def _page_payload(page: dict, *, reveal_incident_reason: bool) -> dict:
    items = []
    for raw in page.get("items", []):
        item = dict(raw)
        if not reveal_incident_reason:
            item.pop("revoked_reason", None)
        items.append(item)
    offset = int(page["offset"])
    limit = int(page["limit"])
    total = int(page["total"])
    next_value = offset + len(items)
    has_more = next_value < total
    return {
        "captured_at": page.get("captured_at"),
        "items": items,
        "count": len(items),
        "total": total,
        "offset": offset,
        "limit": limit,
        "has_more": has_more,
        "next_offset": next_value if has_more else None,
    }


def _result_response(result: acp.ControlResult):
    payload = result.to_dict()
    if result.code == "protected_containment":
        return JSONResponse(status_code=409, content=payload)
    if result.ok:
        return payload
    status_code = 503 if result.code == "dependency_unavailable" else 409
    return JSONResponse(status_code=status_code, content=payload)


async def _bulk_mutation_call(
    operation: str,
    selection: acp.BulkSelection,
    function,
    *args,
    **kwargs,
):
    """Run a fleet verb without laundering an audit refusal into a no-op.

    Bulk operations can have several already-applied rows when their terminal
    audit is refused.  Re-reading a roster cannot reconstruct every outcome,
    so the response intentionally says that a reviewed subset may have changed
    and gives the caller the snapshot digest to reconcile through the ledger.
    """

    try:
        return await _call(function, *args, **kwargs)
    except AuditRefused as exc:
        raise HTTPException(
            status_code=503,
            detail={
                "code": "bulk_control_action_audit_refused",
                "message": (
                    "one or more reviewed control actions may have changed state, "
                    "but the required audit was refused; reconcile from the ledger "
                    "before retrying"
                ),
                "operation": operation,
                "selection_sha256": selection.snapshot_sha256,
                "target_count": len(selection.principals),
                "applied": "unknown",
            },
        ) from exc


def _bulk_result_response(result: acp.BulkControlResult):
    """Preserve per-principal outcomes, including a partial fleet failure."""

    payload = result.to_dict()
    if result.ok:
        return payload
    failure_codes = {item.code for item in result.results if not item.ok}
    # A dependency gap or a per-row exception can leave an earlier restrictive
    # action applied, so expose the body with a retry-safe non-success status.
    status_code = 503 if failure_codes & {"action_error", "dependency_unavailable"} else 409
    return JSONResponse(status_code=status_code, content=payload)


def _timeboxed_result_response(result: acp.TimeboxedContainment):
    payload = result.to_dict()
    inner = result.result
    if inner.audit_written is not True or inner.code in {"dependency_unavailable", "schedule_unavailable"}:
        return JSONResponse(status_code=503, content=payload, headers=_PRIVATE)
    if inner.ok:
        return payload
    return JSONResponse(status_code=409, content=payload, headers=_PRIVATE)


def _timebox_projection(records: list[dict]) -> list[dict]:
    """Return operator-safe schedule state, not request or reason digests."""

    visible = (
        "operation_id",
        "principal",
        "tenant",
        "containment_generation",
        "release_at",
        "status",
        "created_at",
        "updated_at",
        "attempts",
        "error_code",
    )
    return [{field: record[field] for field in visible if field in record} for record in records]


def _require_control_page_access(request: Request, permission: str, *, write: bool = False) -> None:
    from .app import _require_same_origin, require_page_visible

    try:
        require_permission(request, permission)
        if write:
            _require_same_origin(request)
        with display_visibility_reads(strict=True):
            require_page_visible(request, "/agent-control-plane")
    except VisibilityStoreError:
        raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from None
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), **_PRIVATE}
        raise


def _read_schedule_records(request: Request) -> list[dict]:
    _require_control_page_access(request, "audit")
    return acp.timeboxed_containments()


def _admitted_schedule(request: Request, function, *args, **kwargs):
    # Permissions and page visibility may change while the worker waits.
    with reviewed_control_admission(), single_read(fresh=True):
        _require_control_page_access(request, "admin", write=True)
        if (reason := kwargs.get("reason")) is not None:
            reason = reason.strip()
            if not reason or not reason.isprintable() or redact(reason)[0] != reason:
                raise HTTPException(422, "Enter an isolation reason without private values or control characters.",
                                    headers=_PRIVATE)
            kwargs["reason"] = reason
        kwargs["actor"] = _actor(request)
        return function(*args, **kwargs)


def _fleet_permission(verb: FleetReviewVerb) -> str:
    return "admin" if verb == "release" else "respond"


def _reviewed_pause_reason(reason: str | None, verb: FleetReviewVerb) -> str | None:
    if verb != "suspend":
        return None
    reason = (reason or "").strip()
    if not reason or not reason.isprintable() or redact(reason)[0] != reason:
        raise HTTPException(422, "Enter a pause reason without private values or control characters.", headers=_PRIVATE)
    return reason


def _review_fleet_action(request: Request, body: BulkSelectIn, verb: FleetReviewVerb) -> acp.BulkSelection:
    with single_read(fresh=True):
        _require_control_page_access(request, _fleet_permission(verb), write=True)
        if not acp.enabled(strict=True):
            raise HTTPException(403, "Agent controls is turned off.", headers=_PRIVATE)
        try:
            reason = _reviewed_pause_reason(body.reason, verb)
            kwargs = {"reason": reason} if verb == "suspend" else {}
            return acp.select_bulk(tenant=body.tenant, platform=body.platform, verb=verb, actor=_actor(request), **kwargs)
        except LookupError:
            raise HTTPException(404, _FLEET_EMPTY[verb], headers=_PRIVATE) from None


def _run_fleet_action(
    request: Request, selection: acp.BulkSelection, verb: FleetReviewVerb, reason: str | None,
) -> acp.BulkControlResult:
    # A queued apply must recheck the operator before it can change any target.
    with reviewed_control_admission():
        with single_read(fresh=True):
            _require_control_page_access(request, _fleet_permission(verb), write=True)
            if not acp.enabled(strict=True):
                raise HTTPException(403, "Agent controls is turned off.", headers=_PRIVATE)
            actor = _actor(request)
        # Don't pin configuration across effects. A later target must see a
        # deployment pin added after an earlier target was processed.
        return acp.bulk_action(selection, verb=verb, actor=actor, reason=_reviewed_pause_reason(reason, verb))


def _fleet_action_uncertain(selection: acp.BulkSelection, verb: FleetReviewVerb) -> HTTPException:
    targets = "isolations" if verb == "release" else "pauses"
    return HTTPException(503, {
        "code": f"bulk_{verb}_needs_review",
        "message": f"Some {targets} may have changed. Check Agent controls and the Audit trail before reviewing again.",
        "operation": f"bulk-{verb}",
        "selection_sha256": selection.snapshot_sha256,
        "target_count": len(selection.principals),
        "applied": "unknown",
    }, headers=_PRIVATE)


def _fleet_action_receipt(result: acp.BulkControlResult, selection: acp.BulkSelection, verb: FleetReviewVerb) -> JSONResponse:
    if (result.verb != verb or result.selection != selection or result.audit_written is not True
            or tuple(item.principal for item in result.results) != selection.principals):
        raise _fleet_action_uncertain(selection, verb)
    changed = {"release": "Isolation ended.", "resume": "Pause ended.", "suspend": "Paused."}[verb]
    action = "pause" if verb == "suspend" else verb
    items = []
    for item in result.results:
        if (item.verb != verb or item.audit_written is not True
                or (item.ok is not True and (item.ok is not False or item.code != "stale_selection"))):
            raise _fleet_action_uncertain(selection, verb)
        items.append({
            "verb": verb, "principal": item.principal, "ok": item.ok,
            "code": None if item.ok else "stale_selection",
            "audit_written": True, "notes": [],
            "detail": changed if item.ok else f"This target changed. No {action} was applied to it.",
        })
    ok = all(item["ok"] for item in items)
    if result.ok is not ok:
        raise _fleet_action_uncertain(selection, verb)
    return JSONResponse(status_code=200 if ok else 409, content={
        "verb": verb, "selection": selection.to_dict(), "results": items,
        "ok": ok, "audit_written": True, "notes": [],
    }, headers=_PRIVATE)


async def _apply_fleet_action(
    request: Request, selection: acp.BulkSelection, verb: FleetReviewVerb, reason: str | None,
) -> JSONResponse:
    await run_in_threadpool(_require_control_page_access, request, _fleet_permission(verb), write=True)
    if selection.verb != verb:
        raise HTTPException(409, _FLEET_STALE[verb], headers=_PRIVATE)
    try:
        result = await run_in_threadpool(_run_fleet_action, request, selection, verb, reason)
    except acp.ControlPlaneStaleSelection:
        raise HTTPException(409, _FLEET_STALE[verb], headers=_PRIVATE) from None
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), **_PRIVATE}
        raise
    except Exception:  # noqa: BLE001 -- a dependency or audit failure can follow an applied row
        raise _fleet_action_uncertain(selection, verb) from None
    return _fleet_action_receipt(result, selection, verb)


def _release_check_uncertain(code: str) -> dict:
    return {"code": code, "applied": "unknown", "message": (
        "An isolation may have changed. Check scheduled releases and the Audit trail before running another check."
    )}


def _release_check_response(results: list[acp.ControlResult]) -> JSONResponse:
    summary = {"released": 0, "already_ended": 0, "superseded": 0}
    items = []
    needs_review = False
    for result in results:
        if result.audit_written is not True or (not result.ok and result.code != "superseded"):
            needs_review = True
            message = "The scheduled release could not be confirmed."
        elif result.code == "superseded":
            summary["superseded"] += 1
            message = "The original isolation changed. Its replacement was left in place."
        elif result.code == "already_released":
            summary["already_ended"] += 1
            message = "The original isolation had already ended."
        else:
            summary["released"] += 1
            message = "The scheduled isolation ended."
        # Keep the receipt shape, but never expose lower-level audit or storage details.
        items.append({"verb": result.verb, "principal": result.principal, "ok": result.ok,
                      "code": result.code, "audit_written": result.audit_written, "detail": message, "notes": []})
    payload = {"items": items, "count": len(items)}
    if needs_review:
        payload["detail"] = _release_check_uncertain("timebox_release_needs_review")
        return JSONResponse(status_code=503, content=payload, headers=_PRIVATE)
    if items:
        payload["summary"] = summary
    return JSONResponse(content=payload, headers=_PRIVATE)


def _reviewed_external_control(
    request: Request, principal: str, verb: str, revision: str, *, reason: str | None = None,
):
    """Hold the native principal authority from confirmation check to mutation."""
    from maverick.agent_trust import valid_agent_id
    from maverick.revocation import shared

    from .workspace_copilot import require_current_control_review

    if not acp.is_external(principal) or not valid_agent_id(principal[len(acp.EXTERNAL_PREFIX):]):
        raise HTTPException(422, "Choose an enrolled outside agent for a reviewed change.")
    agent_id = principal[len(acp.EXTERNAL_PREFIX):]
    actor = _actor(request)
    with shared().containment_authority(principal):
        require_current_control_review(request, agent_id, verb, revision)
        if verb == "suspend":
            return acp.suspend(principal, reason=reason, actor=actor, reviewed=True)
        return acp.resume(principal, actor=actor)


def _require_isolation_access(request: Request, *, copilot: bool = False) -> None:
    from .api import halt_status
    from .app import require_page_visible

    require_permission(request, "admin")
    if copilot:
        require_page_permission(request, "/external-agents")
    try:
        with display_visibility_reads(strict=True):
            require_page_visible(request, "/agent-control-plane")
            if copilot:
                require_page_visible(request, "/external-agents")
    except VisibilityStoreError:
        raise HTTPException(503, "Page permissions could not be read. Try again.") from None
    # Agent controls still governs enrolled identities with the gateway off.
    if not acp.enabled(strict=True) or (copilot and not external_agents.enabled()):
        raise HTTPException(409, _ISOLATION_STALE)
    halt_status(request)


def _isolation_state(enrollment: dict, trust: agent_trust.TrustedAgent, prior: Revocation | None) -> list:
    enrolled_at = enrollment.get("enrolled_at")
    generations = [enrollment.get(key) for key in ("enrollment_generation", "control_generation")]
    if type(enrolled_at) not in (int, float) or not 0 < enrolled_at < 253402300800 or any(
        value is not None and (not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{32}", value))
        for value in generations
    ):
        raise HTTPException(503, _ISOLATION_UNAVAILABLE)
    return [
        enrolled_at, generations, enrollment.get("platform"), enrollment.get("description"),
        enrollment.get("external_ref"), enrollment.get("contained"),
        agent_trust._entry_from_agent(trust),
        [prior.revoked_at, prior.generation, prior.protected] if prior else None,
    ]


def _isolation_verb(prior: Revocation | None) -> Literal["contain", "release"]:
    if prior is None or not prior.protected:
        return "contain"
    if not re.fullmatch(r"[a-f0-9]{32}", prior.generation):
        raise HTTPException(409, _ISOLATION_STALE)
    return "release"


def _copilot_selection_revision(principal: str, verb: str, actor: str, state: list) -> str:
    return digest(["second-shift.copilot-isolation.selection.v1", current_tenant_id_strict(),
                   actor, principal, verb, *state])


def isolation_card_action(request: Request, agent_id: str, enrollment: dict) -> dict | None:
    """Offer an administrator an exact selection for the enrollment on this card."""
    try:
        if not has_permission(request, "admin"):
            return None
        _require_isolation_access(request, copilot=True)
        principal = acp.EXTERNAL_PREFIX + agent_id
        trust = agent_trust.load_registry_strict().get(agent_id)
        if trust is None:
            return None
        prior = revocations().revoked().get(principal)
        verb = _isolation_verb(prior)
        state = _isolation_state(enrollment, trust, prior)
        selection = _copilot_selection_revision(principal, verb, _actor(request), state)
        return {"principal": principal, "verb": verb, "selection_revision": selection}
    except Exception:  # noqa: BLE001 -- an unreadable optional control must not become an allowed one
        return None


def _isolation_revision(
    principal: str, verb: str, reason: str, actor: str, registry: RevocationRegistry,
    *, selection: str | None,
) -> tuple[str, Revocation | None]:
    agent_id = principal.removeprefix(acp.EXTERNAL_PREFIX)
    enrollment = external_agents.find_enrollment(agent_id)
    trust = agent_trust.load_registry_strict().get(agent_id)
    prior = registry.revoked().get(principal)
    if enrollment is None or trust is None or verb != _isolation_verb(prior):
        raise HTTPException(409, _ISOLATION_STALE)
    state = _isolation_state(enrollment, trust, prior)
    if selection is not None:
        current_selection = _copilot_selection_revision(principal, verb, actor, state)
        if not compare_digest(selection, current_selection):
            raise HTTPException(409, _ISOLATION_STALE)
        # A Copilot confirmation is not valid as an unbound native review.
        return digest(["second-shift.copilot-isolation.review.v1", current_selection, reason]), prior
    return digest(["second-shift.isolation.v1", current_tenant_id_strict(),
                   actor, principal, verb, reason, *state]), prior


def _reviewed_isolation(request: Request, body: IsolationReviewIn, *, revision: str | None) -> dict:
    from .app import _require_same_origin

    applying = False
    try:
        require_permission(request, "admin")
        _require_same_origin(request)
        principal = body.principal
        if not acp.is_external(principal) or not agent_trust.valid_agent_id(principal.removeprefix(acp.EXTERNAL_PREFIX)):
            raise HTTPException(422, "Choose an exact enrolled outside agent.")
        reason = (body.reason or "").strip()
        if reason and (not reason.isprintable() or redact(reason)[0] != reason):
            raise HTTPException(422, "Enter an isolation reason without private values or control characters.")
        actor = _actor(request)
        registry = revocations()
        # Native EDR acquires the revocation writer before projecting to trust.
        # Do not hold the effect fence here, which would invert that lock order.
        with reviewed_control_admission(), registry.containment_authority(principal), single_read(fresh=True):
            _require_isolation_access(request, copilot=body.selection_revision is not None)
            current, prior = _isolation_revision(principal, body.verb, reason, actor, registry,
                                                  selection=body.selection_revision)
            receipt = {"principal": principal, "verb": body.verb}
            if revision is None:
                return {**receipt, "review_revision": current}
            if not compare_digest(revision, current):
                raise HTTPException(409, _ISOLATION_STALE)

            applying = True
            if body.verb == "contain":
                result = acp.contain(principal, reason=reason, actor=actor, expected_revocation=prior)
            else:
                assert prior is not None  # only an existing protected generation can be reviewed for release
                result = acp.release(principal, actor=actor, expected_generation=prior.generation)
            if not result.ok or not result.audit_written:
                raise HTTPException(503, _ISOLATION_UNCERTAIN)
            return {**receipt, "ok": True, "audit_written": True}
    except acp.ControlPlaneStaleSelection:
        raise HTTPException(409, _ISOLATION_STALE, headers=_PRIVATE) from None
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), **_PRIVATE}
        raise
    except Exception:  # noqa: BLE001 -- never reflect private diagnostics from authorities or the audit sink
        raise HTTPException(503, _ISOLATION_UNCERTAIN if applying else _ISOLATION_UNAVAILABLE,
                            headers=_PRIVATE) from None


def _unenrolled_isolation(request: Request, principal: str, *, reason: str | None = None) -> acp.ControlResult:
    from .app import _require_same_origin

    _require_same_origin(request)
    agent_id = principal.removeprefix(acp.EXTERNAL_PREFIX)
    if not acp.is_external(principal) or not agent_trust.valid_agent_id(agent_id):
        raise HTTPException(422, "Choose an exact trust-only agent.", headers=_PRIVATE)
    registry = revocations()
    with reviewed_control_admission(), registry.containment_authority(principal), single_read(fresh=True):
        _require_isolation_access(request)
        # This is the supported legacy path for trust-only roster entries. A
        # later enrollment must not be affected by a stale roster's legacy call.
        # Keep orphaned revocations releasable through their visible roster row.
        if external_agents.containment_state(agent_id) is not None or (
            agent_id not in agent_trust.load_registry_strict()
            and not (reason is None and registry.is_revoked(principal))
        ):
            raise HTTPException(409, _ISOLATION_STALE, headers=_PRIVATE)
        actor = _actor(request)
        if reason is None:
            return acp.release(principal, actor=actor)
        reason = reason.strip()
        if not reason or not reason.isprintable() or redact(reason)[0] != reason:
            raise HTTPException(422, "Enter an isolation reason without private values or control characters.",
                                headers=_PRIVATE)
        return acp.contain(principal, reason=reason, actor=actor)


def create_agent_control_plane_router() -> APIRouter:  # noqa: C901 - route-local authority gates
    router = APIRouter(prefix="/agent-control-plane", tags=["agent-control-plane"])

    @router.get("/status")
    async def status(request: Request):
        require_permission(request, "view")
        return await _call(acp.status)

    @router.get("/snapshot")
    async def plane_snapshot(
        request: Request,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
    ):
        require_permission(request, "view")
        payload = await _call(_snapshot_payload, offset, limit)
        payload["agents"] = _page_payload(
            payload["agents"],
            reveal_incident_reason=has_permission(request, "audit"),
        )
        return payload

    @router.get("/agents")
    async def agents(
        request: Request,
        offset: int = Query(default=0, ge=0),
        limit: int = Query(default=100, ge=1, le=200),
    ):
        require_permission(request, "view")
        page = await _call(_agent_page, offset, limit)
        return _page_payload(
            page,
            reveal_incident_reason=has_permission(request, "audit"),
        )

    @router.post("/bulk/select")
    async def bulk_select(request: Request, response: Response, body: BulkSelectIn):
        """Materialize an exact roster snapshot before any fleet mutation."""

        if body.verb is not None:
            response.headers.update(_PRIVATE)
            try:
                selection = await _call(_review_fleet_action, request, body, body.verb)
            except HTTPException as exc:
                exc.headers = {**(exc.headers or {}), **_PRIVATE}
                raise
            return selection.to_dict()
        require_permission(request, "respond")
        selection = await _call(
            acp.select_bulk,
            tenant=body.tenant,
            platform=body.platform,
        )
        return selection.to_dict()

    @router.post("/bulk/actions")
    async def bulk_actions(request: Request, body: BulkActionIn):
        """Apply one verb only to an exact, still-current reviewed selection."""

        selection = body.selection.to_core()
        if body.verb in {"release", "resume", "suspend"}:
            return await _apply_fleet_action(request, selection, body.verb, body.reason)
        if selection.verb is not None:
            raise HTTPException(409, _FLEET_STALE[selection.verb], headers=_PRIVATE)
        scheduled = body.release_after_seconds is not None
        if scheduled:
            await run_in_threadpool(_require_control_page_access, request, "admin", write=True)
        elif body.verb == "contain":
            require_permission(request, "admin")
        else:
            require_permission(request, "respond")
        handler = (_admitted_schedule, request, acp.bulk_action) if scheduled else (acp.bulk_action,)
        result = await _bulk_mutation_call(
            f"bulk-{body.verb}",
            selection,
            *handler,
            selection,
            verb=body.verb,
            actor=_actor(request),
            reason=body.reason,
            release_after_seconds=body.release_after_seconds,
            idempotency_key=body.idempotency_key,
        )
        if scheduled and any(item.audit_written is not True or item.code == "schedule_unavailable"
                             for item in result.results):
            return JSONResponse(status_code=503, content=result.to_dict(), headers=_PRIVATE)
        return _bulk_result_response(result)

    @router.get("/timeboxes")
    async def timeboxes(request: Request, response: Response):
        response.headers.update(_PRIVATE)
        try:
            records = await _call(_read_schedule_records, request)
        except HTTPException as exc:
            exc.headers = {**(exc.headers or {}), **_PRIVATE}
            raise
        items = _timebox_projection(records)
        return {"items": items, "count": len(items)}

    @router.post("/timeboxes/sweep")
    async def sweep_timeboxes(request: Request):
        """Run due releases using server time; this cannot advance a clock."""

        await run_in_threadpool(_require_control_page_access, request, "admin", write=True)
        try:
            results = await _call(
                _admitted_schedule,
                request,
                acp.sweep_timeboxed_releases,
            )
        except AuditRefused:
            raise HTTPException(503, _release_check_uncertain("timebox_release_audit_refused"), headers=_PRIVATE) from None
        except HTTPException as exc:
            if exc.status_code == 503:
                raise HTTPException(503, _release_check_uncertain("timebox_release_needs_review"), headers=_PRIVATE) from None
            exc.headers = {**(exc.headers or {}), **_PRIVATE}
            raise
        return _release_check_response(results)

    # Opaque-principal transport.  Identity-provider subjects can contain
    # slashes, pipes, spaces and Unicode, so new clients keep them out of URL
    # path components.  The restricted legacy ``/agents/{principal}/...``
    # routes below remain available for existing simple principal ids.
    @router.get("/principals/ledger")
    async def opaque_agent_ledger(
        request: Request,
        principal: OpaquePrincipal = Query(...),
        limit: int = Query(default=50, ge=1, le=500),
    ):
        require_permission(request, "audit")
        rows = await _call(acp.ledger, principal, limit=limit)
        return {"principal": principal, "items": rows, "count": len(rows)}

    @router.post("/principals/suspend")
    async def opaque_suspend(request: Request, body: PrincipalSuspendIn):
        require_permission(request, "respond")
        if body.review_revision is not None:
            from .app import _require_same_origin

            _require_same_origin(request)
            result = await _mutation_call(
                "suspend", body.principal, _reviewed_external_control,
                request, body.principal, "suspend", body.review_revision, reason=body.reason,
            )
            return _result_response(result)
        result = await _mutation_call(
            "suspend",
            body.principal,
            acp.suspend,
            body.principal,
            reason=body.reason,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/principals/resume")
    async def opaque_resume(request: Request, body: PrincipalResumeIn):
        require_permission(request, "respond")
        if body.review_revision is not None:
            from .app import _require_same_origin

            _require_same_origin(request)
            result = await _mutation_call(
                "resume", body.principal, _reviewed_external_control,
                request, body.principal, "resume", body.review_revision,
            )
            return _result_response(result)
        result = await _mutation_call(
            "resume",
            body.principal,
            acp.resume,
            body.principal,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/principals/isolation-review")
    def review_isolation(request: Request, response: Response, body: IsolationReviewIn) -> dict:
        response.headers.update(_PRIVATE)
        return _reviewed_isolation(request, body, revision=None)

    @router.post("/principals/isolation-apply")
    def apply_isolation(request: Request, response: Response, body: IsolationApplyIn) -> dict:
        response.headers.update(_PRIVATE)
        return _reviewed_isolation(request, body, revision=body.review_revision)

    @router.post("/principals/contain")
    async def opaque_contain(request: Request, body: UnenrolledContainIn):
        require_permission(request, "admin")
        if body.unenrolled_only:
            result = await _mutation_call("contain", body.principal, _unenrolled_isolation,
                                          request, body.principal, reason=body.reason)
            return _result_response(result)
        result = await _mutation_call(
            "contain",
            body.principal,
            acp.contain,
            body.principal,
            reason=body.reason,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/principals/contain-timeboxed")
    async def opaque_contain_timeboxed(request: Request, response: Response, body: TimeboxedContainIn):
        await run_in_threadpool(_require_control_page_access, request, "admin", write=True)
        response.headers.update(_PRIVATE)
        result = await _mutation_call(
            "timeboxed-contain",
            body.principal,
            _admitted_schedule,
            request,
            acp.contain_timeboxed,
            body.principal,
            reason=body.reason,
            release_after_seconds=body.release_after_seconds,
            idempotency_key=body.idempotency_key,
        )
        return _timeboxed_result_response(result)

    @router.post("/principals/release")
    async def opaque_release(request: Request, body: UnenrolledReleaseIn):
        require_permission(request, "admin")
        if body.unenrolled_only:
            result = await _mutation_call("release", body.principal, _unenrolled_isolation, request, body.principal)
            return _result_response(result)
        result = await _mutation_call(
            "release",
            body.principal,
            acp.release,
            body.principal,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/principals/attenuate")
    async def opaque_attenuate(request: Request, body: PrincipalAttenuateIn):
        require_permission(request, "respond")
        result = await _mutation_call(
            "attenuate",
            body.principal,
            acp.attenuate,
            body.principal,
            deny_tools=body.deny_tools,
            max_risk=body.max_risk,
            max_dollars=body.max_dollars,
            max_wall_seconds=body.max_wall_seconds,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.get("/agents/{principal}/ledger")
    async def agent_ledger(request: Request, principal: Principal,
                           limit: int = Query(default=50, ge=1, le=500)):
        require_permission(request, "audit")
        rows = await _call(acp.ledger, principal, limit=limit)
        return {"principal": principal, "items": rows, "count": len(rows)}

    @router.post("/agents/{principal}/suspend")
    async def suspend(request: Request, principal: Principal, body: ReasonIn):
        require_permission(request, "respond")
        result = await _mutation_call(
            "suspend",
            principal,
            acp.suspend,
            principal,
            reason=body.reason,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/agents/{principal}/resume")
    async def resume(request: Request, principal: Principal):
        require_permission(request, "respond")
        result = await _mutation_call(
            "resume",
            principal,
            acp.resume,
            principal,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/agents/{principal}/contain")
    async def contain(request: Request, principal: Principal, body: ReasonIn):
        require_permission(request, "admin")
        result = await _mutation_call(
            "contain",
            principal,
            acp.contain,
            principal,
            reason=body.reason,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/agents/{principal}/release")
    async def release(request: Request, principal: Principal):
        require_permission(request, "admin")
        result = await _mutation_call(
            "release",
            principal,
            acp.release,
            principal,
            actor=_actor(request),
        )
        return _result_response(result)

    @router.post("/agents/{principal}/attenuate")
    async def attenuate(request: Request, principal: Principal, body: AttenuateIn):
        require_permission(request, "respond")
        result = await _mutation_call(
            "attenuate",
            principal,
            acp.attenuate,
            principal,
            deny_tools=body.deny_tools,
            max_risk=body.max_risk, max_dollars=body.max_dollars,
            max_wall_seconds=body.max_wall_seconds, actor=_actor(request))
        return _result_response(result)

    return router


router = create_agent_control_plane_router()

__all__ = [
    "create_agent_control_plane_router",
    "router",
]
