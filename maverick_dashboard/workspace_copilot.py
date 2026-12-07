"""Find native records and Settings destinations by exact reference."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from hmac import compare_digest
from urllib.parse import urlencode

from fastapi import APIRouter, HTTPException, Request, Response

from maverick import agent_control_plane as control_plane
from maverick import agent_trust, external_agents
from maverick.authority_effects import authority_effect_fence
from maverick.config import config_source_errors, load_config, single_read
from maverick.paths import current_tenant_id_strict
from maverick.revocation import shared as revocations
from maverick.safety.secret_detector import redact

from .agent_control_plane_api import (
    PrincipalAttenuateIn,
    ReviewRevision,
    _actor,
    isolation_card_action,
    reviewed_control_admission,
)
from .auth import caller_principal, has_permission, require_page_permission, require_permission
from .identity_format import humanize
from .ui_visibility import VisibilityStoreError, display_visibility_reads

router = APIRouter(prefix="/api/v1/workspace-copilot", tags=["workspace-copilot"])
_PRIVATE = {"Cache-Control": "private, no-store"}
_STALE_REVIEW = "The agent or its controls changed. Find the agent and review the current state before trying again."
_LIMIT_FIELDS = {"deny_tools", "max_risk", "max_dollars", "max_wall_seconds"}
_LIMIT_UNAVAILABLE = "The agent's limits could not be read. Try again."
_LIMIT_UNCERTAIN = "The limits may have changed. Check Agent controls and Audit trail before reviewing again."


class LimitReviewIn(PrincipalAttenuateIn):
    enrollment_revision: ReviewRevision


class LimitApplyIn(LimitReviewIn):
    review_revision: ReviewRevision


def _configured_as_revoked(config: dict, agent_id: str) -> bool:
    """The native trust registry keeps a deployment's explicit revocation."""
    configured = (config.get("agent_trust") or {}).get("agents") or []
    return any(isinstance(entry, dict) and entry.get("revoked") is True
               and (entry.get("id") or entry.get("origin") or "").strip() == agent_id
               for entry in configured)


def _controls(request: Request, agent_id: str, enrollment: dict, *, strict: bool = False) -> dict | None:
    from .api import halt_status
    from .app import page_visible

    try:
        if (not has_permission(request, "respond")
                or not page_visible(request, "/agent-control-plane")
                or not control_plane.enabled(strict=True)
                or enrollment.get("contained")):
            return None
        trust_config = load_config()
        agent = agent_trust.load_registry_strict(trust_config).get(agent_id)
        if agent is None:
            return None
        principal = control_plane.EXTERNAL_PREFIX + agent_id
        revocation = control_plane._revocations().get(principal)
        if revocation is not None and revocation.protected:
            return None
        # The manual console also waits for a readable halt authority before
        # enabling its agent controls.
        halt_status(request)
        paused = revocation is not None or agent.revoked
        can_resume = revocation is not None and not _configured_as_revoked(trust_config, agent_id)
        generation = enrollment.get("control_generation")
        if generation is not None and (
                not isinstance(generation, str) or len(generation) != 32
                or any(char not in "0123456789abcdef" for char in generation)):
            raise ValueError("Saved agent-control generation is unreadable.")
        # Bind what this person reviewed and the particular pause being lifted.
        # The legacy trust-only flag has no pause generation, so a reviewed
        # resume requires a revocation with an observed timestamp.
        material = [
            current_tenant_id_strict(),
            caller_principal(request),
            agent_id,
            enrollment["enrolled_at"],
            generation,
            enrollment.get("platform"),
            enrollment.get("description"),
            enrollment.get("external_ref"),
            agent.revoked,
            revocation.revoked_at if revocation is not None else None,
            revocation.generation if revocation is not None else None,
            can_resume,
        ]
        review_revision = sha256(json.dumps(material, allow_nan=False, separators=(",", ":")).encode()).hexdigest()
        return {
            "principal": principal,
            "paused": paused,
            "can_pause": not paused,
            "can_resume": can_resume,
            "review_revision": review_revision,
        }
    except Exception as exc:  # noqa: BLE001 -- uncertainty disables the optional actions
        if strict:
            raise HTTPException(503, "Agent controls could not be read. Try again.", headers=_PRIVATE) from exc
        return None


def require_current_control_review(request: Request, agent_id: str, verb: str, revision: str) -> None:
    """Check the exact reviewed state inside the principal's mutation guard."""
    from .app import require_page_visible

    with single_read(fresh=True):
        require_permission(request, "respond")
        require_page_permission(request, "/external-agents")
        try:
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/external-agents")
                require_page_visible(request, "/agent-control-plane")
                if not external_agents.enabled():
                    raise HTTPException(409, _STALE_REVIEW, headers=_PRIVATE)
                enrollment = _enrollment(agent_id)
                controls = (_controls(request, agent_id, enrollment, strict=True)
                            if enrollment is not None and _has_enrollment_time(enrollment) else None)
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc
    required = "can_pause" if verb == "suspend" else "can_resume"
    if (controls is None or not controls[required]
            or not compare_digest(revision, controls["review_revision"])):
        raise HTTPException(409, _STALE_REVIEW, headers=_PRIVATE)


@router.get("/agent")
def exact_agent(request: Request, response: Response) -> dict:
    from .app import require_page_visible

    with single_read(fresh=True):
        require_page_permission(request, "/external-agents")
        try:
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/external-agents")
                return _lookup_agent(request, response)
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc


@router.get("/owned-agent")
def exact_owned_agent(request: Request, response: Response) -> dict[str, str]:
    """Offer the link to a current My agents card without reading its summary."""
    from maverick import agent_owners
    from maverick.client import ClientBindingError
    from maverick.paths import TenantPolicyError

    from .app import require_page_visible
    from .my_agents_page import request_identity

    unavailable = "My agents could not be read. Try again."
    not_found = "No agent you own has that exact ID. Check My agents and try again."
    with single_read(fresh=True):
        try:
            require_page_permission(request, "/my-agents")
            current_tenant_id_strict()
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/my-agents")
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc
        except (ClientBindingError, TenantPolicyError) as exc:
            raise HTTPException(503, unavailable, headers=_PRIVATE) from exc
        except HTTPException as exc:
            exc.headers = {**(exc.headers or {}), **_PRIVATE}
            raise

        params = request.query_params
        agent_id = params.get("agent_id", "")
        if len(params.multi_items()) != 1 or not agent_trust.valid_agent_id(agent_id):
            raise HTTPException(422, "Enter one exact agent ID from My agents.", headers=_PRIVATE)
        load_config()
        if config_source_errors():
            raise HTTPException(503, unavailable, headers=_PRIVATE)
        who = request_identity(request)
        if not external_agents.enabled() or not who:
            raise HTTPException(404, not_found, headers=_PRIVATE)
        try:
            label = agent_owners.navigation_label(who, agent_id)
        except agent_owners.AgentOwnersError as exc:
            raise HTTPException(503, unavailable, headers=_PRIVATE) from exc
        if label is None:
            raise HTTPException(404, not_found, headers=_PRIVATE)

    response.headers.update(_PRIVATE)
    return {"id": agent_id, "label": label, "href": f"/my-agents#agent-{agent_id}"}


@router.get("/settings")
def exact_settings_target(request: Request, response: Response) -> dict[str, str]:
    """Offer one native Settings link, without reading any settings or providers."""
    from .app import require_page_visible
    from .settings_page import SETTINGS_LINK_GROUPS

    with single_read(fresh=True):
        require_permission(request, "admin")
        try:
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/settings")
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc
    params = request.query_params
    target = params.get("target", "")
    if (len(params.multi_items()) != 1 or set(params) != {"target"}
            or not re.fullmatch(r"[a-z][a-z0-9_]{0,63}", target)):
        raise HTTPException(422, "Choose one Settings destination.", headers=_PRIVATE)
    for _, links in SETTINGS_LINK_GROUPS:
        for key, label, href in links:
            if key == target:
                response.headers.update(_PRIVATE)
                return {"id": key, "label": label, "href": href}
    raise HTTPException(404, "That Settings destination is not available.", headers=_PRIVATE)


@router.get("/model")
def exact_model(request: Request, response: Response) -> dict[str, str]:
    """Offer the native link to one saved model, without syncing or returning details."""
    from maverick import model_register
    from maverick.client import ClientBindingError
    from maverick.paths import TenantPolicyError

    from .app import require_page_visible

    unavailable = "The model register could not be read. Try again."
    bad_name = "Enter one exact model name from Models."
    with single_read(fresh=True):
        try:
            require_page_permission(request, "/models")
            current_tenant_id_strict()
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/models")
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc
        except (ClientBindingError, TenantPolicyError) as exc:
            raise HTTPException(503, unavailable, headers=_PRIVATE) from exc
        except HTTPException as exc:
            exc.headers = {**(exc.headers or {}), **_PRIVATE}
            raise

        params = request.query_params
        name = params.get("name", "")
        if len(params.multi_items()) != 1 or set(params) != {"name"} or len(name) > 240:
            raise HTTPException(422, bad_name, headers=_PRIVATE)
        try:
            model, label = model_register.navigation_reference(name)
        except model_register.ModelNotFound as exc:
            raise HTTPException(404, "No model has that exact name. Check Models and try again.", headers=_PRIVATE) from exc
        except (model_register.ModelStoreError, ClientBindingError, TenantPolicyError) as exc:
            raise HTTPException(503, unavailable, headers=_PRIVATE) from exc
        except model_register.ModelRegisterError as exc:
            raise HTTPException(422, bad_name, headers=_PRIVATE) from exc

    response.headers.update(_PRIVATE)
    return {"id": model, "label": label, "href": f"/models/{model}"}


@router.get("/audit-entry")
def exact_audit_entry(request: Request, response: Response) -> dict[str, str]:
    """Offer the native link to one audit entry without returning its contents."""
    from . import audit_page

    with single_read(fresh=True):
        audit_page.require_exact_entry_access(request)
        params = request.query_params
        day, row_hash = params.get("day", ""), params.get("row_hash", "")
        if (len(params.multi_items()) != 2 or set(params) != {"day", "row_hash"}
                or not audit_page.is_exact_entry_locator(day, row_hash)):
            raise HTTPException(422, "Enter one exact audit entry link.", headers=_PRIVATE)
        row, state, href = audit_page.read_entry(day, row_hash, include_isolation=True)
    if row is None or href is None:
        raise HTTPException(audit_page._ENTRY_FAILURE_STATUS[state], audit_page._ENTRY_MESSAGES[state], headers=_PRIVATE)

    if row.get("kind") == audit_page._RUN_EXPIRY_RECORDED:
        _, expired = audit_page.entry_time({"ts": row["occurred_at"]})
        response.headers.update(_PRIVATE)
        return {"label": "Run expired", "agent": row["external_agent"], "when": expired, "href": href}

    if audit_page._ordinary_isolation_row(row):
        entry = audit_page._isolation_summary(row)
        if entry is None:
            raise HTTPException(404, audit_page._ENTRY_MESSAGES["missing"], headers=_PRIVATE)
        response.headers.update(_PRIVATE)
        return {"label": "Agent isolated", "agent": entry["agent"], "when": entry["when"], "href": href}

    if row.get("kind") != "control_plane_action" or row.get("verb") != "attenuate":
        raise HTTPException(404, audit_page._ENTRY_MESSAGES["missing"], headers=_PRIVATE)
    principal = row.get("principal")
    agent_id = (principal.removeprefix(control_plane.EXTERNAL_PREFIX)
                if isinstance(principal, str) and control_plane.is_external(principal) else "")
    _, when = audit_page.entry_time(row)
    if not agent_trust.valid_agent_id(agent_id) or not when or isinstance(row.get("ts"), bool):
        raise HTTPException(404, audit_page._ENTRY_MESSAGES["missing"], headers=_PRIVATE)
    try:
        safe_id = redact(agent_id)[0] == agent_id
    except Exception:  # noqa: BLE001 -- do not echo an ID when it cannot be checked
        raise HTTPException(503, audit_page._ENTRY_MESSAGES["unreadable"], headers=_PRIVATE) from None
    if not safe_id:
        raise HTTPException(404, audit_page._ENTRY_MESSAGES["missing"], headers=_PRIVATE)
    response.headers.update(_PRIVATE)
    return {"label": "Limit change", "agent": agent_id, "when": when, "href": href}


@router.get("/discovery")
def exact_discovery(request: Request, response: Response) -> dict:
    """Find an eligible saved discovery using the native enrollment rules."""
    from maverick import agent_watch, outside_roster

    from .app import _platform_checks_view, require_page_visible

    not_found = "No available platform discovery has that record. Check Outside agents."
    unavailable = "Platform discoveries could not be read. Try again."
    with single_read(fresh=True):
        require_permission(request, "admin")
        require_page_permission(request, "/external-agents")
        try:
            with display_visibility_reads(strict=True):
                require_page_visible(request, "/external-agents")
        except VisibilityStoreError as exc:
            raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from exc

        values = request.query_params.getlist("external_ref")
        ref = values[0] if len(values) == 1 else ""
        try:
            valid = bool(ref) and len(ref) <= 291 and ref.isprintable() and external_agents._clean_external_ref(ref) == ref
        except external_agents.ExternalAgentsError:
            valid = False
        if not valid:
            raise HTTPException(422, "Enter one exact platform record from Outside agents.", headers=_PRIVATE)

        try:
            load_config()
            if config_source_errors():
                raise ValueError("Configuration unavailable")
            if not external_agents.enabled():
                raise HTTPException(404, not_found, headers=_PRIVATE)
            enrolled = external_agents._load_sidecar(strict=True)
            claimed = frozenset(str(entry.get("external_ref") or "").casefold() for entry in enrolled.values()) - {""}
            reserved, _ = external_agents.pending_discovery_enrollments()
            claimed |= reserved
            checks = _platform_checks_view(claimed)
            if checks is None or config_source_errors():
                raise ValueError("Discovery unavailable")
            match = next(
                (entry for entry in outside_roster.eligible_discoveries(checks) if entry["external_ref"] == ref),
                None,
            )
        except HTTPException:
            raise
        except Exception as exc:  # noqa: BLE001 -- failed configuration and snapshot reads can contain private data
            raise HTTPException(503, unavailable, headers=_PRIVATE) from exc

        if match is None:
            raise HTTPException(404, not_found, headers=_PRIVATE)
        response.headers.update(_PRIVATE)
        platform = outside_roster.CHECK_PLATFORMS.get(match["platform"], "custom")
        return {
            "id": ref,
            "label": agent_watch._text(match.get("name"), 120) or "Discovered agent",
            "platform": external_agents.PLATFORMS[platform],
            "href": "/external-agents?" + urlencode({"add": ref}) + "#xa-add",
        }


def _enrollment(agent_id: str) -> dict | None:
    load_config()
    if config_source_errors():
        raise HTTPException(503, "Outside agents could not be read. Try again.", headers=_PRIVATE)
    try:
        return external_agents.find_enrollment(agent_id)
    except (external_agents.ExternalAgentsDependencyError, OSError, ValueError) as exc:
        raise HTTPException(503, "Outside agents could not be read. Try again.", headers=_PRIVATE) from exc


def _has_enrollment_time(enrollment: dict) -> bool:
    enrolled_at = enrollment.get("enrolled_at")
    return type(enrolled_at) in {float, int} and 0 < enrolled_at < 253402300800


def _limit_digest(material) -> str:
    return sha256(json.dumps(material, allow_nan=False, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def _limit_enrollment_revision(request: Request, agent_id: str, enrollment: dict) -> str:
    generations = [enrollment.get(key) for key in ("enrollment_generation", "control_generation")]
    if not _has_enrollment_time(enrollment) or any(
        value is not None and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value))
        for value in generations
    ):
        raise ValueError("Enrollment revision unavailable")
    return _limit_digest([
        "limit-enrollment-v1", current_tenant_id_strict(), _actor(request), agent_id,
        enrollment["enrolled_at"], generations, enrollment.get("platform"),
        enrollment.get("description"), enrollment.get("external_ref"), enrollment.get("contained"),
        enrollment.get("period"), enrollment.get("tool_risks"),
    ])


def _limit_target(request: Request, agent_id: str, enrollment: dict) -> dict | None:
    from .app import page_visible

    try:
        if (has_permission(request, "respond") and page_visible(request, "/agent-control-plane")
                and control_plane.enabled(strict=True)):
            return {"principal": control_plane.EXTERNAL_PREFIX + agent_id,
                    "enrollment_revision": _limit_enrollment_revision(request, agent_id, enrollment)}
    except Exception:  # noqa: BLE001 -- uncertainty hides the optional review action
        pass
    return None


def _require_limit_pages(request: Request) -> None:
    from .api import halt_status
    from .app import require_page_visible

    require_permission(request, "respond")
    require_page_permission(request, "/external-agents")
    try:
        with display_visibility_reads(strict=True):
            require_page_visible(request, "/external-agents")
            require_page_visible(request, "/agent-control-plane")
    except VisibilityStoreError:
        raise HTTPException(503, "Page permissions could not be read. Try again.", headers=_PRIVATE) from None
    if not control_plane.enabled(strict=True) or not external_agents.enabled():
        raise HTTPException(409, _STALE_REVIEW, headers=_PRIVATE)
    halt_status(request)


def _current_limits(agent: agent_trust.TrustedAgent) -> dict:
    return {"deny_tools": sorted(agent.deny_tools), "max_risk": agent.max_risk,
            "max_dollars": agent.max_dollars, "max_wall_seconds": agent.max_wall_seconds}


def _reviewed_limit(request: Request, body: LimitReviewIn, *, revision: str | None) -> dict:
    from .app import _require_same_origin

    require_permission(request, "respond")
    _require_same_origin(request)
    principal = body.principal
    agent_id = principal.removeprefix(control_plane.EXTERNAL_PREFIX)
    if not control_plane.is_external(principal) or not agent_trust.valid_agent_id(agent_id):
        raise HTTPException(422, "Choose an exact enrolled outside agent.", headers=_PRIVATE)
    proposed = body.model_dump(include=_LIMIT_FIELDS)
    proposed["deny_tools"] = sorted(set(proposed["deny_tools"]))
    applying = False
    try:
        # Keep enrollment's principal-first order relative to the effect fence.
        with (reviewed_control_admission(), revocations().containment_authority(principal),
              authority_effect_fence(), single_read(fresh=True)):
            _require_limit_pages(request)
            enrollment = _enrollment(agent_id)
            agent = agent_trust.load_registry_strict().get(agent_id)
            if enrollment is None or agent is None:
                raise HTTPException(409, _STALE_REVIEW, headers=_PRIVATE)
            enrolled = _limit_enrollment_revision(request, agent_id, enrollment)
            if not compare_digest(body.enrollment_revision, enrolled):
                raise HTTPException(409, _STALE_REVIEW, headers=_PRIVATE)

            before = _current_limits(agent)
            current = _limit_digest([
                "limit-review-v1", enrolled, enrollment.get("enrollment_generation"),
                # The same token-normalized trust shape used for access-key
                # reviews detects replacement even when the ceilings match.
                _limit_digest(agent_trust._entry_from_agent(agent)), proposed,
            ])
            if revision is not None and not compare_digest(revision, current):
                raise HTTPException(409, _STALE_REVIEW, headers=_PRIVATE)
            if any(redact(tool)[0] != tool for tool in proposed["deny_tools"]):
                raise HTTPException(422, "Enter tool names without private values.", headers=_PRIVATE)
            if any(not re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", tool) or redact(tool)[0] != tool
                   for tool in before["deny_tools"]):
                raise HTTPException(503, _LIMIT_UNAVAILABLE, headers=_PRIVATE)
            try:
                after = agent_trust.project_attenuation(agent, **proposed)
            except agent_trust.AgentTrustError:
                raise HTTPException(422, "Enter limits that tighten the agent's current settings.",
                                    headers=_PRIVATE) from None
            if revision is None:
                return {"principal": principal, "enrollment_revision": enrolled, "review_revision": current,
                        "before": before, "after": after}

            applying = True
            result = control_plane.attenuate(principal, actor=_actor(request), **proposed)
            saved = agent_trust.load_registry_strict().get(agent_id)
            if not result.ok or not result.audit_written or saved is None or _current_limits(saved) != after:
                raise HTTPException(503, _LIMIT_UNCERTAIN, headers=_PRIVATE)
            return {"principal": principal, "limits": after, "audit_written": True}
    except HTTPException as exc:
        exc.headers = {**(exc.headers or {}), **_PRIVATE}
        raise
    except Exception:  # noqa: BLE001 -- abort without reflecting private authority or audit diagnostics
        raise HTTPException(503, _LIMIT_UNCERTAIN if applying else _LIMIT_UNAVAILABLE, headers=_PRIVATE) from None


@router.post("/agent-limit/review")
def review_agent_limit(request: Request, response: Response, body: LimitReviewIn) -> dict:
    response.headers.update(_PRIVATE)
    return _reviewed_limit(request, body, revision=None)


@router.post("/agent-limit/apply")
def apply_agent_limit(request: Request, response: Response, body: LimitApplyIn) -> dict:
    response.headers.update(_PRIVATE)
    return _reviewed_limit(request, body, revision=body.review_revision)


def _lookup_agent(request: Request, response: Response) -> dict:
    load_config()
    if config_source_errors():
        raise HTTPException(503, "Outside agents could not be read. Try again.", headers=_PRIVATE)
    if not external_agents.enabled():
        raise HTTPException(404, "Outside agents is turned off.", headers=_PRIVATE)
    values = request.query_params.getlist("agent_id")
    if len(values) != 1 or not agent_trust.valid_agent_id(values[0]):
        raise HTTPException(422, "Enter one exact agent ID from Outside agents.", headers=_PRIVATE)
    agent_id = values[0]
    enrollment = _enrollment(agent_id)
    if enrollment is None:
        raise HTTPException(404, "No enrolled outside agent has that exact ID.", headers=_PRIVATE)

    raw_description = enrollment.get("description") or ""
    try:
        description = redact(" ".join(raw_description.split()))[0][:500] if isinstance(raw_description, str) else ""
    except Exception:  # noqa: BLE001 -- do not echo description text when it cannot be checked
        description = ""
    enrolled_at = enrollment.get("enrolled_at")
    has_enrollment_time = _has_enrollment_time(enrollment)
    revision = sha256(f"{agent_id}:{enrolled_at if has_enrollment_time else 'legacy'}".encode()).hexdigest()
    response.headers.update(_PRIVATE)
    limit = _limit_target(request, agent_id, enrollment)
    isolation = isolation_card_action(request, agent_id, enrollment) if has_enrollment_time else None
    return {
        "id": agent_id,
        "revision": revision,
        "label": humanize(agent_id) or agent_id,
        "description": description,
        "platform": external_agents.PLATFORMS.get(str(enrollment.get("platform")), "Custom / other runtime"),
        "href": f"/external-agents/{agent_id}",
        "connect_href": f"/external-agents?connect={agent_id}",
        "control": _controls(request, agent_id, enrollment) if has_enrollment_time else None,
        **({"limit": limit} if limit is not None else {}),
        **({"isolation": isolation} if isolation is not None else {}),
    }
