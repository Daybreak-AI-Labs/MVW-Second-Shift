"""Agent Control Plane: one governed roster and one set of operator verbs over
every agent this deployment runs or admits.

Second Shift already has the primitives an operator needs to control an agent:
the capability revocation registry (``revocation.py``, consulted on every tool
call), the external-agent trust registry (``agent_trust.py``), the security
plane's containment (``agent_edr.py``), the bring-your-own-agent sidecar
(``external_agents.py``) and the local deployment killswitch
(``killswitch.py``). What it
did not have is a single place that lists every principal those primitives
govern and applies the same verb to any of them. This module is that place.

It adds NO new enforcement. Every verb lands in a store the runtime already
consults on its hot path, and reports what it *confirmed* landed rather than
what it asked for (a suspend whose revocation did not persist is a failure,
not a success with a caveat).

Principals:

- a native run is governed by the capability principal its goal runs under --
  ``user:<id>`` (``agent.py``'s root grant; ``user:local`` when no user is
  bound). Revoking it denies the next tool call of every agent in that
  subtree, because a child grant carries its ancestors and
  ``revocation.revoked_principal`` walks them;
- an external agent is ``agent:<id>``, the trust registry's principal. A
  suspend flips the trust entry's ``revoked`` flag as well, so the gateway
  and the A2A/gRPC/MCP surfaces refuse it too, not only the capability path.

Config: ``[control_plane] enable`` (or ``MAVERICK_CONTROL_PLANE=1``). Reads
(roster, status, ledger) work either way; the mutating verbs refuse while the
plane is off, so a stray click on a deployment that never opted in cannot
revoke anything.
"""
from __future__ import annotations

import dataclasses
import hashlib
import json
import logging
import math
import re
import secrets
import time
from collections.abc import Callable
from contextlib import ExitStack, contextmanager, nullcontext
from dataclasses import dataclass, field
from typing import Any

from .revocation import (
    Revocation,
    RevocationGenerationMismatch,
    RevocationRegistry,
    RevocationSelectionMismatch,
    _RevocationDefault,
)

log = logging.getLogger(__name__)

KIND_NATIVE = "native"
KIND_EXTERNAL = "external"
EXTERNAL_PREFIX = "agent:"

# Principal values are opaque identity-provider subjects, not filenames or URL
# path components.  Keep this domain broad enough for valid OIDC/SAML subjects
# (Unicode, spaces, ``|`` and ``/`` are all legitimate) while rejecting values
# that are ambiguous in operator output or unsafe to persist in text records.
# The dashboard transports these values in a query/body; its legacy path route
# remains deliberately restricted for backwards compatibility.
_MAX_PRINCIPAL = 512
_MAX_REASON = 500
_MAX_NATIVE_GOALS = 10_000
_MAX_ROSTER_PAGE = 500
_MAX_BULK_TARGETS = 500
_MAX_PLATFORM_SELECTOR = 160
_MAX_TIMEBOX_IDEMPOTENCY_KEY = 160
_MAX_TIMEBOX_SECONDS = 31 * 24 * 60 * 60
_MAX_TIMEBOX_RECORDS = 2_000
_MAX_TIMEBOX_STATE_BYTES = 2 * 1024 * 1024
_TIMEBOX_LEASE_SECONDS = 60.0
_TIMEBOX_SCHEMA = "second-shift.agent-control-plane-timeboxes.v1"
_SELECTION_SCHEMA = "second-shift.agent-control-plane-selection.v1"
_FLEET_WIDEN_VERBS = frozenset({"release", "resume"})
_FLEET_RESTRICT_VERBS = frozenset({"suspend", "contain"})
_FLEET_REVIEW_VERBS = _FLEET_WIDEN_VERBS | _FLEET_RESTRICT_VERBS


class ControlPlaneError(RuntimeError):
    """A verb could not be applied (the deployment state is unchanged)."""


class ControlPlaneDisabled(ControlPlaneError):
    """The plane is off: ``[control_plane] enable`` is false."""


class ControlPlaneDependencyError(ControlPlaneError):
    """A roster authority is unavailable, so no healthy-empty answer exists."""

    def __init__(self, dependency: str):
        self.dependency = dependency
        super().__init__(f"{dependency} authority is unavailable")


class _ConcurrentHalt(ControlPlaneError):
    """A newer local HALT generation superseded an in-flight clear."""


class ControlPlaneStaleSelection(ControlPlaneError):
    """The authority changed after an operator reviewed a control action."""


class _TimeboxClaimLost(ControlPlaneError):
    """This worker's schedule claim is no longer current."""


@dataclass(frozen=True)
class AgentPrincipal:
    """One row of the roster: a principal and what the runtime knows of it."""

    principal: str
    kind: str
    label: str
    state: str
    running_goals: int = 0
    revoked: bool = False
    revoked_reason: str = ""
    contained: bool = False
    max_risk: str | None = None
    max_dollars: float | None = None
    max_wall_seconds: float | None = None
    allow_tools: tuple[str, ...] = ()
    deny_tools: tuple[str, ...] = ()
    # ``platform`` remains the roster's human-readable label for existing UI
    # callers; ``platform_id`` is the stable enrollment slug for bulk APIs.
    platform: str = ""
    platform_id: str = ""
    enrolled_outside_agent: bool = False
    protected_containment: bool = False

    def to_dict(self) -> dict:
        out = dataclasses.asdict(self)
        out["allow_tools"] = list(self.allow_tools)
        out["deny_tools"] = list(self.deny_tools)
        return out


@dataclass
class ControlResult:
    """What a verb confirmed. ``ok`` is False when any part did not land."""

    verb: str
    principal: str
    ok: bool
    code: str | None = None
    detail: str = ""
    notes: list[str] = field(default_factory=list)
    audit_written: bool | None = None
    release_scheduled: bool = False

    def to_dict(self) -> dict:
        return {"verb": self.verb, "principal": self.principal, "ok": self.ok,
                "code": self.code,
                "detail": self.detail, "notes": list(self.notes),
                "audit_written": self.audit_written}


@dataclass(frozen=True)
class ControlPlaneSnapshot:
    """One coherent authority scan reusable for status plus roster rendering."""

    rows: tuple[AgentPrincipal, ...]
    captured_at: float

    def page(self, *, offset: int = 0, limit: int = 100) -> dict[str, Any]:
        start = max(0, int(offset))
        size = max(1, min(int(limit), _MAX_ROSTER_PAGE))
        selected = self.rows[start:start + size]
        return {
            "captured_at": self.captured_at,
            "offset": start,
            "limit": size,
            "total": len(self.rows),
            "items": [row.to_dict() for row in selected],
        }


@dataclass(frozen=True)
class BulkSelection:
    """An operator-reviewed, tenant-bound exact set of principals.

    The digest pins every roster attribute used to make the selection. A bulk
    mutation always scans again and refuses if this evidence is no longer
    current; a broad platform label is never treated as a live wildcard.
    """

    tenant: str
    platform: str | None
    principals: tuple[str, ...]
    snapshot_sha256: str
    captured_at: float
    verb: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema": _SELECTION_SCHEMA,
            "tenant": self.tenant,
            "platform": self.platform,
            "principals": list(self.principals),
            "snapshot_sha256": self.snapshot_sha256,
            "captured_at": self.captured_at,
            **({"verb": self.verb} if self.verb is not None else {}),
        }


@dataclass(frozen=True)
class _FleetWidenTarget:
    """Private, freshly recomputed authority for a reviewed release or resume."""

    revocation: Revocation
    external_identity: str | None = None


@dataclass(frozen=True)
class _FleetPauseTarget:
    """Private, freshly rechecked evidence of activity before a new Pause."""

    external_identity: str | None = None
    active_goal_id: int | None = None


@dataclass(frozen=True)
class _FleetScheduleReview:
    root_sha256: str
    review_sha256: str


@dataclass(frozen=True)
class _FleetTimeboxArm:
    review: _FleetScheduleReview
    target: _FleetPauseTarget


@dataclass
class BulkControlResult:
    """Confirmed outcomes for one snapshot-pinned bulk operator action."""

    verb: str
    selection: BulkSelection
    results: list[ControlResult]
    ok: bool
    audit_written: bool | None = None
    notes: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "verb": self.verb,
            "selection": self.selection.to_dict(),
            "results": [result.to_dict() for result in self.results],
            "ok": self.ok,
            "audit_written": self.audit_written,
            "notes": list(self.notes),
        }


@dataclass(frozen=True)
class TimeboxedContainment:
    """A durable protected containment with an explicit future release time."""

    operation_id: str
    principal: str
    tenant: str
    containment_generation: str
    release_at: float
    status: str
    result: ControlResult

    def to_dict(self) -> dict[str, Any]:
        return {
            "operation_id": self.operation_id,
            "principal": self.principal,
            "tenant": self.tenant,
            "containment_generation": self.containment_generation,
            "release_at": self.release_at,
            "status": self.status,
            "result": self.result.to_dict(),
        }


def enabled(*, strict: bool = False) -> bool:
    """``[control_plane] enable`` or ``MAVERICK_CONTROL_PLANE=1``.

    Ordinary callers retain the historical fail-soft predicate.  Status and
    mutation gates pass ``strict=True`` so an unreadable active config source
    is reported as an unavailable authority, never laundered into "disabled".
    """
    try:
        from .config import config_source_errors, get_control_plane

        configured = bool(get_control_plane().get("enable"))
        if strict and config_source_errors():
            raise ControlPlaneDependencyError("control-plane configuration")
        return configured
    except ControlPlaneDependencyError:
        raise
    except Exception as exc:
        if strict:
            raise ControlPlaneDependencyError(
                "control-plane configuration"
            ) from exc
        log.warning("control_plane: config unreadable; plane is off", exc_info=True)
        return False


def _require_enabled(verb: str) -> None:
    if not enabled(strict=True):
        raise ControlPlaneDisabled(
            f"control plane is off: `{verb}` refused (set [control_plane] enable "
            "= true or MAVERICK_CONTROL_PLANE=1)")


def valid_principal(value: object) -> bool:
    return bool(
        isinstance(value, str)
        and value
        and value == value.strip()
        and len(value) <= _MAX_PRINCIPAL
        and value.isprintable()
    )


def _check_principal(principal: object) -> str:
    if not valid_principal(principal):
        raise ValueError(
            "invalid principal (non-empty printable text, max 512 characters)"
        )
    return str(principal)


def _check_reason(reason: object) -> str:
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("a reason is required")
    if len(reason) > _MAX_REASON:
        raise ValueError(f"reason exceeds {_MAX_REASON} characters")
    return reason.strip()


def _check_actor(actor: object) -> str:
    return actor.strip() if isinstance(actor, str) and actor.strip() else "operator"


def _active_tenant_scope() -> str:
    """Return the exact active tenant, never a best-effort diagnostic value."""

    try:
        from .paths import current_tenant_id_strict

        return current_tenant_id_strict() or ""
    except Exception as exc:
        raise ControlPlaneDependencyError("tenant boundary") from exc


def _check_tenant_selector(tenant: object, active_tenant: str) -> str:
    if not isinstance(tenant, str) or tenant != tenant.strip():
        raise ValueError("tenant selection must be exact printable text")
    if tenant != active_tenant:
        raise ValueError("selection crosses the active tenant boundary")
    return tenant


def _check_platform_selector(platform: object) -> str:
    if (
        not isinstance(platform, str)
        or not platform
        or platform != platform.strip()
        or len(platform) > _MAX_PLATFORM_SELECTOR
        or not platform.isprintable()
    ):
        raise ValueError("platform selection must be non-empty printable text")
    return platform


def _check_timebox_seconds(seconds: object) -> float:
    if isinstance(seconds, bool) or not isinstance(seconds, (int, float)):
        raise ValueError("release_after_seconds must be a positive finite number")
    selected = float(seconds)
    if not math.isfinite(selected) or not 0 < selected <= _MAX_TIMEBOX_SECONDS:
        raise ValueError(
            "release_after_seconds must be between 0 and "
            f"{_MAX_TIMEBOX_SECONDS} seconds"
        )
    return selected


def _check_timebox_idempotency_key(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value
        or value != value.strip()
        or len(value) > _MAX_TIMEBOX_IDEMPOTENCY_KEY
        or not all(char.isascii() and (char.isalnum() or char in "._:-")
                   for char in value)
    ):
        raise ValueError(
            "idempotency_key must be 1-160 ASCII letters, digits, '.', '_', ':' or '-'"
        )
    return value


def _sha256_payload(value: object) -> str:
    body = json.dumps(
        value,
        allow_nan=False,
        ensure_ascii=True,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(body).hexdigest()


@contextmanager
def _trace_control_operation(name: str, attributes: dict[str, Any]):
    """Use the shared OTel path without allowing telemetry to block control."""

    with ExitStack() as stack:
        try:
            from .observability import trace_span

            stack.enter_context(trace_span(name, attributes=attributes))
        except Exception:
            log.debug("control_plane: telemetry span unavailable", exc_info=True)
        yield


def is_external(principal: str) -> bool:
    return principal.startswith(EXTERNAL_PREFIX) and len(principal) > len(EXTERNAL_PREFIX)


def _external_id(principal: str) -> str:
    return principal[len(EXTERNAL_PREFIX):]


def _audit(verb: str, principal: str, actor: str, ok: bool, detail: str,
           **extra) -> bool:
    """Attempt one audit row and return whether it was written.

    Signing is deployment policy, not implied here. A configured audit refusal
    propagates; an ordinary fail-soft outage returns false and is exposed on the
    :class:`ControlResult`.
    """
    from .audit import EventKind, audit_event
    return audit_event(
        EventKind.CONTROL_PLANE_ACTION, agent="control_plane",
        verb=verb, principal=principal, actor=actor, ok=bool(ok),
        detail=detail[:_MAX_REASON], **extra,
    )


def _audit_result(result: ControlResult, actor: str, detail: str,
                  **extra: Any) -> ControlResult:
    if not result.ok and result.code is None:
        result.code = "not_applied"
    result.audit_written = _audit(
        result.verb, result.principal, actor, result.ok, detail, **extra,
    )
    if not result.audit_written:
        result.notes.append("control action audit row was not written")
    return result


def _dependency_failure(
    result: ControlResult,
    *,
    authority: str,
    exc: BaseException,
) -> None:
    """Set a stable dependency result without exposing exception detail."""

    log.warning(
        "control_plane: %s unavailable during %s",
        authority,
        result.verb,
        exc_info=(type(exc), exc, exc.__traceback__),
    )
    result.code = "dependency_unavailable"
    result.detail = f"{authority} is unavailable"


def _revocations() -> dict[str, Any]:
    try:
        from .revocation import shared
        return shared().revoked()
    except Exception as exc:
        log.warning("control_plane: revocation registry unreadable", exc_info=True)
        raise ControlPlaneDependencyError("revocation registry") from exc


def _native_rows(revoked: dict[str, Any]) -> list[AgentPrincipal]:
    """Running goals grouped by the capability principal they run under, plus
    every revoked native principal (a suspended run must stay listed so it can
    be resumed after its goals have drained)."""
    counts: dict[str, int] = {}
    try:
        from .world_model import open_world
        # ``active`` is the WorldModel's actual in-flight status.  ``running``
        # is a UI label, not a stored status, and querying it produced a
        # permanently empty native roster against the real backend.
        goals = open_world().list_goals(
            status="active", limit=_MAX_NATIVE_GOALS + 1, order="desc",
        )
        if len(goals) > _MAX_NATIVE_GOALS:
            raise ControlPlaneDependencyError("bounded native-goal roster")
        for goal in goals:
            runtime = (
                getattr(goal, "execution_principal", "")
                or getattr(goal, "owner", "")
                or "user:local"
            )
            counts[runtime] = counts.get(runtime, 0) + 1
    except ControlPlaneDependencyError:
        raise
    except Exception as exc:
        log.warning("control_plane: world model unavailable; native runs unknown",
                    exc_info=True)
        raise ControlPlaneDependencyError("world model") from exc
    principals = set(counts) | {p for p in revoked if not is_external(p)}
    rows = []
    for principal in sorted(principals):
        rev = revoked.get(principal)
        running = counts.get(principal, 0)
        protected = bool(getattr(rev, "protected", False)) if rev is not None else False
        state = (
            "contained" if protected else
            "suspended" if rev is not None else
            "running" if running else "idle"
        )
        rows.append(AgentPrincipal(
            principal=principal, kind=KIND_NATIVE, label=principal, state=state,
            running_goals=running, revoked=rev is not None,
            revoked_reason=getattr(rev, "reason", "") if rev is not None else "",
            contained=protected,
        ))
    return rows


def _external_rows(revoked: dict[str, Any]) -> list[AgentPrincipal]:
    from .agent_trust import load_registry_strict
    contained: dict[str, bool] = {}
    platforms: dict[str, str] = {}
    platform_ids: dict[str, str] = {}
    try:
        registry = load_registry_strict()
    except Exception as exc:
        log.warning("control_plane: agent trust authority unavailable",
                    exc_info=True)
        raise ControlPlaneDependencyError("agent trust registry") from exc
    try:
        from .external_agents import roster as xa_roster
        for row in xa_roster(registry=registry, strict=True):
            contained[row["id"]] = bool(row.get("contained"))
            platforms[row["id"]] = str(row.get("platform_label") or "")
            platform_ids[row["id"]] = str(row.get("platform") or "")
    except Exception as exc:
        log.warning("control_plane: external-agent sidecar unavailable",
                    exc_info=True)
        raise ControlPlaneDependencyError("external-agent sidecar") from exc
    rows = []
    for agent in registry.values():
        principal = EXTERNAL_PREFIX + agent.id
        rev = revoked.get(principal)
        active, rule = agent.is_active()
        protected = bool(getattr(rev, "protected", False)) if rev is not None else False
        is_contained = bool(protected or contained.get(agent.id))
        if is_contained:
            state = "contained"
        elif rev is not None or agent.revoked:
            state = "suspended"
        else:
            state = "active" if active else rule
        rows.append(AgentPrincipal(
            principal=principal, kind=KIND_EXTERNAL, label=agent.id, state=state,
            revoked=rev is not None or agent.revoked,
            revoked_reason=getattr(rev, "reason", "") if rev is not None else "",
            contained=is_contained,
            max_risk=agent.max_risk, max_dollars=agent.max_dollars,
            max_wall_seconds=agent.max_wall_seconds,
            allow_tools=tuple(sorted(agent.allow_tools)),
            deny_tools=tuple(sorted(agent.deny_tools)),
            platform=platforms.get(agent.id, ""),
            platform_id=platform_ids.get(agent.id, ""),
            enrolled_outside_agent=agent.id in contained,
            protected_containment=protected,
        ))
    # A revoked external principal that has no (or no longer has a) trust entry
    # must stay visible: it is still denied on every tool call, and the only
    # way to lift that is from here. Dropping it would strand the revocation.
    listed = {row.principal for row in rows}
    for principal, rev in sorted(revoked.items()):
        if is_external(principal) and principal not in listed:
            rows.append(AgentPrincipal(
                principal=principal, kind=KIND_EXTERNAL, label=_external_id(principal),
                state="suspended", revoked=True,
                revoked_reason=getattr(rev, "reason", ""),
                platform="not in trust registry",
            ))
    return rows


def snapshot() -> ControlPlaneSnapshot:
    """Scan each roster authority once and return a reusable snapshot."""
    revoked = _revocations()
    native = _native_rows(revoked)
    external = _external_rows(revoked)
    external_principals = {row.principal for row in external}
    # An outside agent's live run is also a WorldModel goal, not a second
    # principal. Keep the external authority and carry over its live count.
    external_counts = {row.principal: row.running_goals for row in native if row.principal in external_principals}
    rows = tuple(row for row in native if row.principal not in external_principals) + tuple(
        dataclasses.replace(row, running_goals=external_counts[row.principal])
        if row.principal in external_counts else row
        for row in external
    )
    return ControlPlaneSnapshot(rows=rows, captured_at=time.time())


def roster(*, source: ControlPlaneSnapshot | None = None) -> list[AgentPrincipal]:
    """Every governed principal from one strict authority snapshot."""
    view = source if source is not None else snapshot()
    return list(view.rows)


def lookup(principal: str, *, source: ControlPlaneSnapshot | None = None,
           ) -> AgentPrincipal | None:
    principal = _check_principal(principal)
    for row in roster(source=source):
        if row.principal == principal:
            return row
    return None


def _snapshot_sha256(view: ControlPlaneSnapshot, *, tenant: str) -> str:
    """Digest the complete roster state, excluding the wall-clock scan time.

    Captured-at changes on every read and is useful to show an operator, but
    would turn an otherwise identical second authority scan into a false stale
    selection. The set is sorted explicitly because a registry implementation
    may legitimately change its iteration order without changing authority.
    """

    return _sha256_payload({
        "schema": _SELECTION_SCHEMA,
        "tenant": tenant,
        "rows": [row.to_dict() for row in sorted(
            view.rows, key=lambda row: row.principal,
        )],
    })


def _read_fleet_widen_authorities(
    *, verb: str, include_pins: bool = False,
) -> tuple[dict, dict, frozenset[str], frozenset[str]]:
    """Read effective trust, enrollments and pending IDs without UI projections."""
    from . import agent_trust, external_agents
    from .config import single_read
    from .record_documents import read_texts

    try:
        with single_read(fresh=True):
            managed_text, sidecar_text = read_texts(agent_trust.managed_path(), external_agents.registry_path())
            managed = agent_trust._decode_managed(managed_text)
            cfg = agent_trust._registry_config(None, strict=True)
            trust = agent_trust._registry(cfg, strict=True, read_managed=lambda: managed)
            sidecar = external_agents._decode_sidecar(sidecar_text, strict=True)
            pending = frozenset(entry["id"] for entry in managed if agent_trust._enrollment_is_pending(entry))
            pinned = frozenset(
                str(entry.get("id") or entry.get("origin") or "").strip()
                for entry in ((cfg or {}).get("agent_trust") or {}).get("agents", [])
                if isinstance(entry, dict) and entry.get("revoked") is True
            ) if verb != "release" or include_pins else frozenset()
    except Exception:
        raise ControlPlaneDependencyError("fleet agent identity") from None
    return trust, sidecar, pending, pinned


def _owned_enrolled_pause(pause: Revocation | None, enrollment: dict | None) -> bool:
    return bool(
        pause is not None and not pause.protected and pause.pause_revision
        and enrollment is not None and enrollment.get("control_generation") == pause.pause_revision
    )


def _fleet_widen_identity(
    agent_id: str, trust: dict, sidecar: dict, pending: frozenset[str], pinned: frozenset[str], *, verb: str,
    pause: Revocation | None = None,
) -> str | None:
    """Bind exact enrolled, trust-only, and genuinely orphaned identities."""
    from .agent_trust import _entry_from_agent, valid_agent_id
    from .external_agents import PLATFORMS

    if agent_id in pending or not valid_agent_id(agent_id):
        return None
    agent = trust.get(agent_id)
    enrollment = sidecar.get(agent_id)
    if verb == "resume":
        if (agent_id in pinned or agent is None or enrollment is None
                or enrollment.get("contained", False) is not False or not _owned_enrolled_pause(pause, enrollment)):
            return None
    if verb == "suspend":
        if (agent_id in pinned or agent is None or enrollment is None
                or enrollment.get("contained", False) is not False or not agent.is_active()[0]):
            return None
    if agent is None:
        # A leftover enrollment with no trust (including a split enrollment)
        # cannot authorize releasing the surviving capability revocation.
        return _sha256_payload(["orphan", agent_id]) if enrollment is None else None
    if enrollment is None:
        return _sha256_payload(["trust-only", _entry_from_agent(agent)])
    platform = enrollment.get("platform", "custom")
    enrolled_at = enrollment.get("enrolled_at")
    generations = [enrollment.get(key) for key in ("enrollment_generation", "control_generation")]
    if (
        not isinstance(platform, str) or platform not in PLATFORMS
        or type(enrolled_at) not in (int, float) or not 0 < enrolled_at < 253402300800
        or any(value is not None and (not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value))
               for value in generations)
    ):
        return None
    return _sha256_payload([
        "enrolled", _entry_from_agent(agent), enrolled_at, generations, platform,
        enrollment.get("external_ref"), enrollment.get("description"),
        enrollment.get("contained"),
    ])


def _select_fleet_widen(
    tenant: str, platform: str | None, actor: str, *, verb: str,
) -> tuple[BulkSelection, dict[str, _FleetWidenTarget]]:
    from .external_agents import PLATFORMS

    revoked = _revocations()
    eligible = {
        principal: row for principal, row in revoked.items()
        if (not row.protected if verb == "resume" else row.protected and re.fullmatch(r"[0-9a-f]{32}", row.generation))
    }
    authorities = (
        _read_fleet_widen_authorities(verb=verb)
        if any(is_external(principal) for principal in eligible) else ({}, {}, frozenset(), frozenset())
    )
    sidecar = authorities[1]
    targets = {}
    needle = platform.casefold() if platform is not None else None
    for principal, incident in sorted(eligible.items()):
        if not is_external(principal):
            if needle is None:
                targets[principal] = _FleetWidenTarget(incident)
            continue
        agent_id = _external_id(principal)
        identity = _fleet_widen_identity(agent_id, *authorities, verb=verb, pause=incident)
        if identity is None:
            continue
        if needle is not None:
            enrollment = sidecar.get(agent_id)
            if enrollment is None:
                continue
            slug = enrollment.get("platform", "custom")
            if needle not in (slug.casefold(), PLATFORMS[slug].casefold()):
                continue
        targets[principal] = _FleetWidenTarget(incident, identity)
    principals = tuple(targets)
    _require_bulk_target_count(principals)
    selection = BulkSelection(
        tenant=tenant, platform=platform, principals=principals, captured_at=time.time(), verb=verb,
        snapshot_sha256=_sha256_payload([
            f"second-shift.fleet-{verb}.v1", tenant, platform, actor,
            [
                (principal, dataclasses.asdict(target.revocation) if verb == "resume" else target.revocation.generation,
                 target.external_identity)
                for principal, target in targets.items()
            ],
        ]),
    )
    return selection, targets


def _native_pause_goal_principal(goal: Any) -> str:
    return getattr(goal, "execution_principal", "") or getattr(goal, "owner", "") or "user:local"


def _native_pause_goal_ids() -> dict[str, int]:
    from .world_model import open_world

    try:
        goals = open_world().list_goals(status="active", limit=_MAX_NATIVE_GOALS + 1, order="desc", strict_tenant=True)
        if len(goals) > _MAX_NATIVE_GOALS:
            raise ControlPlaneDependencyError("bounded native-goal roster")
        witnesses: dict[str, int] = {}
        for goal in goals:
            principal = _native_pause_goal_principal(goal)
            if valid_principal(principal) and not is_external(principal) and type(goal.id) is int and goal.id > 0:
                witnesses.setdefault(principal, goal.id)
        return witnesses
    except ControlPlaneDependencyError:
        raise
    except Exception:
        raise ControlPlaneDependencyError("native Fleet Pause work") from None


def _select_fleet_restrict(
    tenant: str, platform: str | None, actor: str, *, verb: str, reason: str,
    seconds: float | None = None, root_sha256: str | None = None,
) -> tuple[BulkSelection, dict[str, _FleetPauseTarget]]:
    from .external_agents import PLATFORMS

    revoked = _revocations()
    authorities = _read_fleet_widen_authorities(verb="suspend")
    sidecar = authorities[1]
    targets = {
        principal: _FleetPauseTarget(active_goal_id=goal_id)
        for principal, goal_id in (_native_pause_goal_ids().items() if platform is None else ())
        if principal not in revoked
    }
    needle = platform.casefold() if platform is not None else None
    for agent_id, enrollment in sidecar.items():
        principal = EXTERNAL_PREFIX + agent_id
        if principal in revoked:
            continue
        identity = _fleet_widen_identity(agent_id, *authorities, verb="suspend")
        if identity is None:
            continue
        slug = enrollment.get("platform", "custom")
        if needle is None or needle in (slug.casefold(), PLATFORMS[slug].casefold()):
            targets[principal] = _FleetPauseTarget(external_identity=identity)
    principals = tuple(sorted(targets))
    _require_bulk_target_count(principals)
    material = [f"second-shift.fleet-{verb}.v1", tenant, platform, actor, reason,
                [(key, targets[key].active_goal_id, targets[key].external_identity) for key in principals]]
    if verb == "contain":
        material += [seconds, root_sha256]
    selection = BulkSelection(
        tenant=tenant, platform=platform, principals=principals, captured_at=time.time(), verb=verb,
        snapshot_sha256=_sha256_payload(material),
    )
    return selection, targets


def _require_bulk_target_count(principals: tuple[str, ...]) -> None:
    if not principals:
        raise LookupError("selection matched no governed principals")
    if len(principals) > _MAX_BULK_TARGETS:
        raise ControlPlaneError(
            f"selection exceeds the {_MAX_BULK_TARGETS}-principal safety bound"
        )


def select_bulk(
    *,
    tenant: str | None = None,
    platform: str | None = None,
    source: ControlPlaneSnapshot | None = None,
    verb: str | None = None,
    actor: str = "",
    reason: str | None = None,
    release_after_seconds: float | None = None,
    idempotency_key: str | None = None,
) -> BulkSelection:
    """Select an exact active-tenant fleet subset from one roster snapshot.

    ``tenant`` must match the process/request's already-bound tenant exactly;
    this core API never traverses tenant storage itself. A platform matches the
    roster's stable enrollment slug or its provenance label case-insensitively.
    Calling without an explicit tenant or platform is refused so a UI bug cannot
    mean "all tenants" or an accidental deployment-wide action.
    """

    if tenant is None and platform is None:
        raise ValueError("selection requires an explicit tenant or platform")
    active_tenant = _active_tenant_scope()
    selected_tenant = (
        active_tenant if tenant is None
        else _check_tenant_selector(tenant, active_tenant)
    )
    selected_platform = (
        _check_platform_selector(platform) if platform is not None else None
    )
    seconds, root_key = _fleet_schedule_fields(verb, release_after_seconds, idempotency_key)
    if verb in _FLEET_RESTRICT_VERBS and source is None:
        return _select_fleet_restrict(
            selected_tenant, selected_platform, _check_actor(actor), verb=verb, reason=_check_reason(reason),
            seconds=seconds, root_sha256=_fleet_timebox_root(selected_tenant, root_key),
        )[0]
    if reason is not None:
        raise ValueError("only a Pause or Isolate review accepts a reason")
    if verb is not None:
        if verb not in _FLEET_WIDEN_VERBS or source is not None:
            raise ValueError("this action does not accept a reviewed source")
        return _select_fleet_widen(selected_tenant, selected_platform, _check_actor(actor), verb=verb)[0]
    view = source if source is not None else snapshot()
    rows = list(view.rows)
    if selected_platform is not None:
        needle = selected_platform.casefold()
        rows = [
            row for row in rows
            if (
                row.kind == KIND_EXTERNAL
                and (
                    row.platform.casefold() == needle
                    or row.platform_id.casefold() == needle
                )
            )
        ]
    principals = tuple(sorted({row.principal for row in rows}))
    _require_bulk_target_count(principals)
    return BulkSelection(
        tenant=selected_tenant,
        platform=selected_platform,
        principals=principals,
        snapshot_sha256=_snapshot_sha256(view, tenant=selected_tenant),
        captured_at=view.captured_at,
    )


def _refresh_bulk_selection(
    selection: BulkSelection, *, verb: str, actor: str, reason: str | None,
    seconds: float | None = None, root_sha256: str | None = None,
) -> dict[str, _FleetWidenTarget] | dict[str, _FleetPauseTarget]:
    if not isinstance(selection, BulkSelection):
        raise TypeError("selection must be a BulkSelection")
    if selection.verb != (verb if verb in _FLEET_REVIEW_VERBS else None):
        raise ControlPlaneStaleSelection("Select the exact group for this action again.")
    active_tenant = _active_tenant_scope()
    if selection.tenant != active_tenant:
        raise ControlPlaneStaleSelection(
            "selection tenant is not the active tenant; re-select in that tenant"
        )
    try:
        if selection.verb in _FLEET_REVIEW_VERBS:
            platform = _check_platform_selector(selection.platform) if selection.platform is not None else None
            if verb in _FLEET_RESTRICT_VERBS:
                fresh, targets = _select_fleet_restrict(
                    selection.tenant, platform, actor, verb=verb, reason=_check_reason(reason),
                    seconds=seconds, root_sha256=root_sha256,
                )
            else:
                fresh, targets = _select_fleet_widen(selection.tenant, platform, actor, verb=verb)
        else:
            fresh = select_bulk(tenant=selection.tenant, platform=selection.platform, source=snapshot())
            targets = {}
    except LookupError as exc:
        raise ControlPlaneStaleSelection(
            "selection is stale; refresh the roster before acting"
        ) from exc
    if (
        fresh.snapshot_sha256 != selection.snapshot_sha256
        or fresh.principals != selection.principals
    ):
        raise ControlPlaneStaleSelection(
            "selection is stale; refresh the roster before acting"
        )
    return targets


def _trust_entry(agent_id: str):
    from .agent_trust import load_registry_strict
    return load_registry_strict().get(agent_id)


def _overlay_from(agent) -> dict:
    """A managed-registry entry equivalent to a parsed ``TrustedAgent`` (used
    when the entry lives only in TOML: the overlay overrides it by id).
    Plaintext config-file bearers are hashed so the overlay never stores them."""
    from .agent_trust import hash_overlay_tokens
    entry: dict[str, Any] = {}
    for f in dataclasses.fields(agent):
        value = getattr(agent, f.name)
        entry[f.name] = sorted(value) if isinstance(value, frozenset) else value
    return hash_overlay_tokens(entry)


def _set_trust_revoked(agent_id: str, revoked: bool, notes: list[str]) -> bool:
    """Flip the trust entry's ``revoked`` flag; True when it is confirmed."""
    from .agent_trust import put_agent, set_revoked
    agent = _trust_entry(agent_id)
    if agent is None:
        notes.append("no trust-registry entry: the capability revocation alone applies")
        return True
    if not set_revoked(agent_id, revoked):
        entry = _overlay_from(agent)
        entry["revoked"] = revoked
        put_agent(entry)
        notes.append("trust entry is config-defined; wrote a managed overlay")
    after = _trust_entry(agent_id)
    return after is not None and after.revoked is revoked


_TIMEBOX_STATUSES = frozenset({
    "arming", "scheduled", "releasing", "released", "manually_released",
    "superseded", "failed",
})


def _timebox_state_path():
    """Tenant-scoped durable schedule state, separate from revocation truth.

    Kept with the other records (:mod:`maverick.record_documents`)."""

    from .paths import data_dir

    return data_dir("control_plane_timeboxes.json")


def _empty_timebox_state() -> dict[str, Any]:
    return {"schema": _TIMEBOX_SCHEMA, "records": {}}


def _valid_sha256(value: object) -> bool:
    return (
        isinstance(value, str)
        and len(value) == 64
        and all(char in "0123456789abcdef" for char in value)
    )


def _valid_timebox_timestamp(value: object, *, positive: bool) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    selected = float(value)
    return math.isfinite(selected) and (selected > 0 if positive else selected >= 0)


def _validate_timebox_record(key: object, value: object) -> dict[str, Any]:
    expected = {
        "idempotency_sha256", "request_sha256", "operation_id", "principal",
        "tenant", "reason_sha256", "created_at", "updated_at", "release_at",
        "status", "generation", "lease_until", "attempts", "error_code",
    }
    if not isinstance(key, str) or not _valid_sha256(key):
        raise ValueError("timebox record key is invalid")
    fleet_fields = {"fleet_root_sha256", "fleet_review_sha256"}
    if not isinstance(value, dict) or not expected <= value.keys() or set(value) - expected - fleet_fields - {"fleet_release_identity"}:
        raise ValueError("timebox record shape is invalid")
    if fleet_fields & value.keys() and not all(_valid_sha256(value.get(field)) for field in fleet_fields):
        raise ValueError("timebox fleet review digest is invalid")
    if "fleet_release_identity" in value and (
        not fleet_fields <= value.keys() or not _valid_sha256(value["fleet_release_identity"])
    ):
        raise ValueError("timebox fleet release identity is invalid")
    if value.get("idempotency_sha256") != key or not _valid_sha256(
        value.get("request_sha256")
    ) or not _valid_sha256(value.get("reason_sha256")):
        raise ValueError("timebox record digest is invalid")
    operation_id = value.get("operation_id")
    if (
        not isinstance(operation_id, str)
        or not operation_id.startswith("tb-")
        or len(operation_id) != 27
        or not all(char in "0123456789abcdef" for char in operation_id[3:])
    ):
        raise ValueError("timebox operation id is invalid")
    if not valid_principal(value.get("principal")):
        raise ValueError("timebox principal is invalid")
    tenant = value.get("tenant")
    if (
        not isinstance(tenant, str)
        or len(tenant) > _MAX_PRINCIPAL
        or not tenant.isprintable()
    ):
        raise ValueError("timebox tenant is invalid")
    if not all(
        _valid_timebox_timestamp(value.get(name), positive=True)
        for name in ("created_at", "updated_at", "release_at")
    ) or not _valid_timebox_timestamp(value.get("lease_until"), positive=False):
        raise ValueError("timebox timestamp is invalid")
    if value.get("status") not in _TIMEBOX_STATUSES:
        raise ValueError("timebox status is invalid")
    generation = value.get("generation")
    if (
        not isinstance(generation, str)
        or len(generation) > 128
        or (generation and not generation.isalnum())
    ):
        raise ValueError("timebox containment generation is invalid")
    attempts = value.get("attempts")
    if isinstance(attempts, bool) or not isinstance(attempts, int) or not 0 <= attempts <= 1000:
        raise ValueError("timebox attempt count is invalid")
    error_code = value.get("error_code")
    if (
        not isinstance(error_code, str)
        or len(error_code) > 80
        or not error_code.isascii()
        or any(
            char not in "abcdefghijklmnopqrstuvwxyz0123456789_-"  # pragma: allowlist secret
            for char in error_code
        )
    ):
        raise ValueError("timebox error code is invalid")
    return dict(value)


def _load_timebox_state(path) -> dict[str, Any]:
    from .file_lock import ensure_private_file
    from .record_documents import at, using_postgres

    try:
        if not using_postgres():
            if not path.exists():
                return _empty_timebox_state()
            ensure_private_file(path, 0o600)
            if path.stat().st_size > _MAX_TIMEBOX_STATE_BYTES:
                raise ValueError("timebox state exceeds capacity")
        raw = at(path).read_text()
        if raw is None:
            return _empty_timebox_state()
        if len(raw.encode("utf-8")) > _MAX_TIMEBOX_STATE_BYTES:
            raise ValueError("timebox state exceeds capacity")

        def _reject_constant(value: str):
            raise ValueError(f"non-finite number {value!r}")

        def _object(pairs: list[tuple[str, object]]) -> dict[str, object]:
            out: dict[str, object] = {}
            for key, value in pairs:
                if key in out:
                    raise ValueError("duplicate timebox state key")
                out[key] = value
            return out

        loaded = json.loads(
            raw,
            parse_constant=_reject_constant,
            object_pairs_hook=_object,
        )
        if not isinstance(loaded, dict) or set(loaded) != {"schema", "records"}:
            raise ValueError("timebox state shape is invalid")
        if loaded.get("schema") != _TIMEBOX_SCHEMA:
            raise ValueError("timebox state schema is invalid")
        records = loaded.get("records")
        if not isinstance(records, dict) or len(records) > _MAX_TIMEBOX_RECORDS:
            raise ValueError("timebox records are invalid")
        active_tenant = _active_tenant_scope()
        normalized_records = {
            str(key): _validate_timebox_record(key, value)
            for key, value in records.items()
        }
        if any(record["tenant"] != active_tenant for record in normalized_records.values()):
            raise ValueError("timebox record crosses the active tenant boundary")
        return {
            "schema": _TIMEBOX_SCHEMA,
            "records": normalized_records,
        }
    except ControlPlaneError:
        raise
    except (OSError, UnicodeError, ValueError) as exc:
        log.warning("control_plane: timebox state unavailable", exc_info=True)
        raise ControlPlaneDependencyError("timeboxed containment records") from exc


def _save_timebox_state(path, state: dict[str, Any]) -> None:
    from .record_documents import at

    try:
        records = state.get("records") if isinstance(state, dict) else None
        if (
            state.get("schema") != _TIMEBOX_SCHEMA
            or not isinstance(records, dict)
            or len(records) > _MAX_TIMEBOX_RECORDS
        ):
            raise ValueError("timebox state is invalid")
        normalized = {
            "schema": _TIMEBOX_SCHEMA,
            "records": {
                str(key): _validate_timebox_record(key, value)
                for key, value in records.items()
            },
        }
        body = json.dumps(
            normalized,
            allow_nan=False,
            ensure_ascii=True,
            sort_keys=True,
            separators=(",", ":"),
        )
        if len(body.encode("utf-8")) > _MAX_TIMEBOX_STATE_BYTES:
            raise ValueError("timebox state exceeds capacity")
        at(path).write_text(body)
    except ControlPlaneError:
        raise
    except (OSError, UnicodeError, ValueError) as exc:
        log.warning("control_plane: timebox state could not be saved", exc_info=True)
        raise ControlPlaneDependencyError("timeboxed containment records") from exc


def _mutate_timebox_state(callback):
    """Atomically mutate one tenant's private schedule state."""

    try:
        from .record_documents import at

        path = _timebox_state_path()
        with at(path).locked(strict=True):
            state = _load_timebox_state(path)
            result = callback(state)
            _save_timebox_state(path, state)
            return result
    except (ControlPlaneError, ValueError):
        raise
    except (KeyboardInterrupt, SystemExit):
        raise
    except Exception as exc:
        log.warning("control_plane: timebox mutation unavailable", exc_info=True)
        raise ControlPlaneDependencyError("timeboxed containment records") from exc


def _timebox_idempotency_sha256(tenant: str, key: str) -> str:
    return hashlib.sha256(
        f"second-shift.agent-control-plane.timebox-key.v1:{tenant}:{key}".encode()
    ).hexdigest()


def _fleet_timebox_root(tenant: str, key: str | None) -> str | None:
    return _sha256_payload(["second-shift.fleet-timebox-root.v1", tenant, key]) if key is not None else None


def _fleet_schedule_fields(
    verb: str | None, release_after_seconds: float | None, idempotency_key: str | None,
) -> tuple[float | None, str | None]:
    if release_after_seconds is None:
        if idempotency_key is not None:
            raise ValueError("idempotency_key applies only to time-boxed isolation")
        return None, None
    if verb != "contain" or idempotency_key is None:
        raise ValueError("scheduled Fleet Isolate requires a release delay and idempotency_key")
    return _check_timebox_seconds(release_after_seconds), _check_timebox_idempotency_key(idempotency_key)


def _timebox_request_sha256(
    *, tenant: str, principal: str, actor: str, reason: str, seconds: float,
    fleet: _FleetScheduleReview | None = None,
) -> tuple[str, str]:
    reason_sha256 = hashlib.sha256(reason.encode("utf-8")).hexdigest()
    return _sha256_payload({
        "schema": "second-shift.agent-control-plane-timebox-request.v1",
        "tenant": tenant,
        "principal": principal,
        "actor_sha256": hashlib.sha256(actor.encode("utf-8")).hexdigest(),
        "reason_sha256": reason_sha256,
        "release_after_seconds": seconds,
        **({"fleet_review_sha256": fleet.review_sha256} if fleet is not None else {}),
    }), reason_sha256


def _timebox_marker(operation_id: str) -> str:
    return f"[timebox:{operation_id}]"


def _reserve_timebox(
    *, tenant: str, principal: str, request_sha256: str, reason_sha256: str,
    idempotency_sha256: str, operation_id: str, seconds: float, now: float,
    fleet: _FleetScheduleReview | None = None,
) -> tuple[str, dict[str, Any]]:
    """Reserve one idempotent arm operation before touching enforcement."""

    def _mutate(state: dict[str, Any]):
        records = state["records"]
        if fleet is not None and any(
            record.get("fleet_root_sha256") == fleet.root_sha256
            and record.get("fleet_review_sha256") != fleet.review_sha256 for record in records.values()
        ):
            raise ControlPlaneStaleSelection("This scheduled group was already used for a different review.")
        existing = records.get(idempotency_sha256)
        if existing is not None:
            if existing["request_sha256"] != request_sha256:
                raise ValueError(
                    "idempotency_key was already used for a different containment"
                )
            if fleet is not None:
                return "existing", dict(existing)
            if existing["status"] == "arming":
                if float(existing["lease_until"]) > now:
                    return "in_progress", dict(existing)
                existing["lease_until"] = now + _TIMEBOX_LEASE_SECONDS
                existing["updated_at"] = now
                existing["attempts"] = int(existing["attempts"]) + 1
                return "reclaim", dict(existing)
            return "existing", dict(existing)
        if len(records) >= _MAX_TIMEBOX_RECORDS:
            raise ControlPlaneError("timeboxed containment record capacity reached")
        record = {
            "idempotency_sha256": idempotency_sha256,
            "request_sha256": request_sha256,
            "operation_id": operation_id,
            "principal": principal,
            "tenant": tenant,
            "reason_sha256": reason_sha256,
            "created_at": now,
            "updated_at": now,
            "release_at": now + seconds,
            "status": "arming",
            "generation": "",
            "lease_until": now + _TIMEBOX_LEASE_SECONDS,
            "attempts": 1,
            "error_code": "",
            **({"fleet_root_sha256": fleet.root_sha256, "fleet_review_sha256": fleet.review_sha256}
               if fleet is not None else {}),
        }
        records[idempotency_sha256] = record
        return "claimed", dict(record)

    return _mutate_timebox_state(_mutate)


def _update_timebox(
    idempotency_sha256: str,
    callback,
) -> dict[str, Any]:
    def _mutate(state: dict[str, Any]):
        record = state["records"].get(idempotency_sha256)
        if record is None:
            raise ControlPlaneError("timeboxed containment record is missing")
        callback(record)
        return dict(record)

    return _mutate_timebox_state(_mutate)


def _finish_timebox(
    idempotency_sha256: str,
    *,
    status: str,
    now: float,
    generation: str | None = None,
    error_code: str = "",
    claim: dict[str, Any],
    fleet_release_identity: str | None = None,
) -> dict[str, Any]:
    if status not in _TIMEBOX_STATUSES:
        raise ValueError("invalid timebox status")

    def _finish(record: dict[str, Any]) -> None:
        _require_timebox_claim(record, claim)
        record["status"] = status
        record["updated_at"] = now
        record["lease_until"] = 0.0
        record["error_code"] = error_code
        if generation is not None:
            record["generation"] = generation
        if fleet_release_identity is not None:
            record["fleet_release_identity"] = fleet_release_identity

    return _update_timebox(idempotency_sha256, _finish)


def _require_timebox_claim(record: dict[str, Any], claim: dict[str, Any]) -> None:
    # A replacement armer/sweeper or a manual release can finish while an
    # earlier worker was paused. The saved outcome belongs to the latest claim.
    if record["status"] != claim["status"] or record["attempts"] != claim["attempts"]:
        raise _TimeboxClaimLost("The isolation schedule is already being resolved. Check its current state.")


def _timebox_result(
    record: dict[str, Any],
    result: ControlResult,
) -> TimeboxedContainment:
    return TimeboxedContainment(
        operation_id=str(record["operation_id"]),
        principal=str(record["principal"]),
        tenant=str(record["tenant"]),
        containment_generation=str(record["generation"]),
        release_at=float(record["release_at"]),
        status=str(record["status"]),
        result=result,
    )


def _retire_timeboxes_after_manual_release(
    *, principal: str, generation: str, now: float,
) -> int:
    """Mark only the exact released containment; never touch a newer one."""

    if not generation:
        return 0
    # A deployment that never uses time-boxes must not gain a new state file
    # merely because it released an ordinary containment.
    from .record_documents import at

    if not at(_timebox_state_path()).exists():
        return 0

    def _mutate(state: dict[str, Any]):
        retired = 0
        for record in state["records"].values():
            if (
                record["principal"] == principal
                and record["generation"] == generation
                and record["status"] in {"arming", "scheduled"}
            ):
                record["status"] = "manually_released"
                record["updated_at"] = now
                record["lease_until"] = 0.0
                record["error_code"] = ""
                retired += 1
        return retired

    return _mutate_timebox_state(_mutate)


def _advance_pause_control(principal: str, registry: RevocationRegistry) -> str | None:
    from .external_agents import advance_control_generation, find_enrollment

    agent_id = _external_id(principal)
    # A restrictive request can still run when it can't prove ownership of an
    # existing hold, but it must not turn that hold into a resumable Fleet pause.
    try:
        agent = _trust_entry(agent_id)
        owns_pause = agent is not None and (
            not agent.revoked or _owned_enrolled_pause(registry.revoked().get(principal), find_enrollment(agent_id))
        )
    except Exception:
        owns_pause = False
    generation = advance_control_generation(agent_id)
    return generation if owns_pause else None


def suspend(principal: str, *, reason: str, actor: str = "", reviewed: bool = False) -> ControlResult:
    """Revoke ``principal`` (reversible with :func:`resume`).

    Native: the next tool call under that principal is denied. External: the
    trust entry is marked revoked as well, so every surface refuses it.
    """
    _require_enabled("suspend")
    principal = _check_principal(principal)
    reason = _check_reason(reason)
    actor = _check_actor(actor)
    from .revocation import shared
    result = ControlResult("suspend", principal, ok=False)
    try:
        registry = shared()
        external = is_external(principal)
        with registry.containment_authority(principal) if external else nullcontext():
            pause_revision = _advance_pause_control(principal, registry) if external else None
            revision = {"pause_revision": pause_revision} if pause_revision is not None else {}
            revocation = registry.revoke(principal, reason=f"{actor}: {reason}", **revision)
            # A subtree containment can publish this child's protected row
            # without its per-principal lock. revoke keeps that row unchanged.
            if reviewed and revocation.protected:
                raise ControlPlaneStaleSelection("The agent was isolated. Read its current state before deciding.")
            if not registry.is_revoked(principal):
                result.detail = "revocation did not persist"
            elif external and not _set_trust_revoked(_external_id(principal), True, result.notes):
                result.detail = "capability revoked but the trust entry did not flip"
            else:
                result.ok = True
                result.detail = "revoked; the next tool call is denied"
    except ControlPlaneStaleSelection:
        raise
    except Exception as exc:
        _dependency_failure(result, authority="revocation authority", exc=exc)
    return _audit_result(result, actor, reason)


def resume(principal: str, *, actor: str = "") -> ControlResult:
    """Lift an ordinary :func:`suspend`.

    A security containment is deliberately excluded; only :func:`release` may
    clear its durable protected revocation.
    """
    _require_enabled("resume")
    principal = _check_principal(principal)
    actor = _check_actor(actor)
    from .revocation import shared
    result = ControlResult("resume", principal, ok=False)
    try:
        registry = shared()
        if is_external(principal):
            agent_id = _external_id(principal)

            def _restore_trust() -> None:
                if not _set_trust_revoked(agent_id, False, result.notes):
                    raise RuntimeError("trust entry is still revoked")

            with registry.containment_authority(principal):
                from .external_agents import advance_control_generation
                from .revocation import ProtectedRevocationError

                observed = registry.revoked().get(principal)
                if observed is not None and observed.protected:
                    raise ProtectedRevocationError("principal is security-contained; use release")
                advance_control_generation(agent_id)
                if observed is None:
                    # The trust overlay can be independently revoked. Guard its
                    # restore with the same authority lock so a concurrent security
                    # containment either refuses this callback or lands afterward
                    # and re-applies the restrictive projection.
                    registry.run_if_unprotected(principal, _restore_trust)
                    result.notes.append("principal was not revoked")
                else:
                    registry.unrevoke(principal, durable_clear=_restore_trust)
        elif not registry.unrevoke(principal):
            result.notes.append("principal was not revoked")
        if registry.is_revoked(principal):
            result.detail = "revocation is still in place"
        else:
            result.ok = True
            result.detail = "principal may act again"
    except Exception as exc:
        from .revocation import ProtectedRevocationError
        if isinstance(exc, ProtectedRevocationError):
            result.code = "protected_containment"
            result.detail = (
                "resume refused: principal is security-contained; use release"
            )
        else:
            _dependency_failure(result, authority="revocation authority", exc=exc)
    return _audit_result(result, actor, result.detail)


def contain(principal: str, *, reason: str, actor: str = "",
            registry: Any | None = None, edges: dict[str, Any] | None = None,
            expected_revocation: Revocation | None | _RevocationDefault = _RevocationDefault.UNCHECKED,
            _revoked_at: float | None = None,
            _before_write: Callable[[], None] | None = None,
            ) -> ControlResult:
    """Incident response: the security plane's containment, from the console.

    Revokes the principal's whole capability subtree (``edges``) and seals it
    in the live swarm when a quarantine ``registry`` is supplied; an
    out-of-band call has none, and the result says so rather than implying a
    running agent stopped. External agents are also revoked in the trust
    registry. Undo with :func:`release`.

    An exact reviewed revocation (or ``None`` for none) must still match the
    durable record before anything changes. Omitting it is the legacy path.
    """
    _require_enabled("contain")
    principal = _check_principal(principal)
    reason = _check_reason(reason)
    actor = _check_actor(actor)
    from .agent_edr import contain as edr_contain
    result = ControlResult("contain", principal, ok=False)
    try:
        def _apply_external_authorities() -> bool:
            if not is_external(principal):
                return True
            agent_id = _external_id(principal)
            if not _set_trust_revoked(agent_id, True, result.notes):
                result.detail = "capability contained but the trust entry did not flip"
                return False
            try:
                from .external_agents import contain as xa_contain
                from .external_agents import (
                    containment_state as xa_containment_state,
                )

                before = xa_containment_state(agent_id)
                if before is None:
                    result.notes.append("agent is not enrolled in the gateway")
                    return True
                landed = bool(xa_contain(agent_id, contained_by=actor))
                after = xa_containment_state(agent_id)
                if not landed or after is not True:
                    result.detail = "gateway containment did not persist"
                    return False
                return True
            except Exception:
                result.code = "dependency_unavailable"
                result.detail = "gateway containment authority is unavailable"
                return False

        outcome = edr_contain(principal, reason=f"{actor}: {reason}",
                              registry=registry, edges=edges, now=_revoked_at,
                              durable_apply=_apply_external_authorities,
                              expected_revocation=expected_revocation,
                              **({"before_write": _before_write} if _before_write is not None else {}))
        result.notes.extend(outcome.notes)
        result.notes.extend(f"failed: {f}" for f in outcome.failed)
        result.ok = outcome.contained
        if result.ok:
            result.detail = f"contained; revoked {len(outcome.revoked)} principal(s)"
        elif not result.detail:
            result.detail = "containment incomplete"
    except RevocationSelectionMismatch:
        raise ControlPlaneStaleSelection("The reviewed isolation state changed.") from None
    except Exception as exc:
        _dependency_failure(result, authority="containment authority", exc=exc)
    # Scheduled single and Fleet operations pass their exact arming time to
    # this same writer. They can look like ordinary successful leaves in old
    # audit rows, even if a crash prevented the separate schedule audit.
    if _revoked_at is None and result.ok and is_external(principal):
        return _audit_result(result, actor, reason, isolation_mode="ordinary")
    return _audit_result(result, actor, reason)


def _audit_timebox_result(
    timebox: TimeboxedContainment,
    *,
    actor: str,
    verb: str,
    require_control_audit: bool = False,
) -> TimeboxedContainment:
    """Emit only through the established CONTROL_PLANE_ACTION audit stream."""

    written = _audit(
        verb,
        timebox.principal,
        actor,
        timebox.result.ok,
        timebox.result.detail,
        timebox_id=timebox.operation_id,
        timebox_status=timebox.status,
        release_at=timebox.release_at,
    )
    timebox.result.audit_written = written is True and (
        not require_control_audit or timebox.result.audit_written is True
    )
    if written is not True:
        timebox.result.notes.append("time-box control audit row was not written")
    return timebox


def _timebox_arm_matches(record: dict[str, Any], revocation: Revocation | None, reason: str) -> bool:
    """Identify a revocation created by this attempt, not by matching prose alone."""
    return bool(
        revocation is not None
        and revocation.protected
        and re.fullmatch(r"[0-9a-f]{32}", revocation.generation)
        and revocation.revoked_at == float(record["created_at"])
        and revocation.reason == reason
    )


def _superseded_timebox(
    claim: dict[str, Any], *, now: float, verb: str, detail: str,
) -> tuple[dict[str, Any], ControlResult]:
    record = _finish_timebox(
        claim["idempotency_sha256"], status="superseded", now=now,
        error_code="superseded", claim=claim,
    )
    return record, ControlResult(verb, claim["principal"], ok=False, code="superseded", detail=detail)


def _recover_timebox_arm(
    claim: dict[str, Any], observed: Revocation | None, expected_reason: str,
) -> tuple[dict[str, Any], ControlResult]:
    """Recover a saved isolation without starting a new one on retry."""
    if observed is None or not _timebox_arm_matches(claim, observed, expected_reason):
        # The first worker may have isolated successfully and another operator
        # then ended it. The old receipt never authorizes isolating again.
        return _superseded_timebox(
            claim, now=time.time(), verb="contain",
            detail="the original isolation could not be confirmed; review the current state",
        )
    try:
        record = _finish_timebox(
            claim["idempotency_sha256"], status="scheduled", now=time.time(),
            generation=observed.generation, claim=claim,
        )
        return record, ControlResult(
            "contain", claim["principal"], ok=True, code="recovered",
            detail="isolation recovered and eligible for release after its saved deadline",
        )
    except ControlPlaneError:
        return claim, ControlResult(
            "contain", claim["principal"], ok=False, code="dependency_unavailable",
            detail="containment remains protected; release schedule is unavailable",
        )


def contain_timeboxed(
    principal: str,
    *,
    reason: str,
    release_after_seconds: float,
    idempotency_key: str,
    actor: str = "",
    _fleet: _FleetTimeboxArm | None = None,
) -> TimeboxedContainment:
    """Contain one principal and durably schedule a generation-bound release.

    The schedule is deliberately *not* stored in the revocation registry: a
    revocation remains fail-closed until a timer observes its exact protected
    generation. A crash after the protected revocation lands but before the
    schedule write is recoverable only with the exact published arm proof.
    Recovering an old claim never starts a new isolation.

    This bounded API has no subtree/edge option. A subtree has multiple
    protected generations and must be scheduled as separately reviewed rows,
    rather than pretending one root release clears all descendants.
    """

    _require_enabled("timeboxed-contain")
    principal = _check_principal(principal)
    reason = _check_reason(reason)
    actor = _check_actor(actor)
    seconds = _check_timebox_seconds(release_after_seconds)
    key = _check_timebox_idempotency_key(idempotency_key)
    tenant = _active_tenant_scope()
    key_sha256 = _timebox_idempotency_sha256(tenant, key)
    request_sha256, reason_sha256 = _timebox_request_sha256(
        tenant=tenant,
        principal=principal,
        actor=actor,
        reason=reason,
        seconds=seconds,
        fleet=_fleet.review if _fleet is not None else None,
    )
    operation_id = f"tb-{secrets.token_hex(12)}"
    if len(reason) + len(_timebox_marker(operation_id)) + 1 > _MAX_REASON:
        raise ValueError("reason is too long for a time-boxed containment marker")
    from .revocation import shared

    # Keep a retry of this principal from replacing a claim while its original
    # writer is still applying it. Each schedule-document lock is short-lived
    # and released before taking the revocations writer. An ancestor's subtree
    # containment still bypasses this principal lock, so the CAS is necessary.
    with shared().containment_authority(principal):
        return _arm_timebox(
            principal, reason=reason, actor=actor, tenant=tenant, seconds=seconds,
            key_sha256=key_sha256, request_sha256=request_sha256, reason_sha256=reason_sha256,
            operation_id=operation_id, fleet=_fleet,
        )


def _reserve_timebox_arm(principal: str, fleet: _FleetTimeboxArm | None, **params) -> tuple[str, dict[str, Any]]:
    if fleet is None:
        return _reserve_timebox(principal=principal, **params)
    from .revocation import shared

    with ExitStack() as guards:
        def reserve() -> tuple[str, dict[str, Any]]:
            _check_fleet_isolation_target(principal, fleet.target, guards)
            return _reserve_timebox(principal=principal, fleet=fleet.review, **params)

        # Hold the same strict revocations writer across the absence check and
        # the short reservation, then let it go before the actual protected CAS.
        return shared().run_if_unprotected(principal, reserve, require_absent=True)


def _finish_fleet_timebox_arm(
    claim: dict[str, Any], result: ControlResult, *, actor: str, generation: str,
    release_identity: str | None,
) -> TimeboxedContainment:
    result.detail = "isolation confirmed; checking the release schedule"
    audited = _audit_timebox_result(
        _timebox_result(claim, result), actor=actor, verb="timebox-contain", require_control_audit=True,
    )
    if result.audit_written is True:
        try:
            record = _finish_timebox(
                claim["idempotency_sha256"], status="scheduled", now=time.time(), generation=generation,
                claim=claim, fleet_release_identity=release_identity,
            )
            result.detail = "isolated and eligible for release after the saved deadline"
            return _timebox_result(record, result)
        except ControlPlaneError:
            pass
    # An unconfirmed Fleet plan is not due. Retain the original restrictive
    # isolation and let the operator review its current state without replaying.
    result.ok = False
    result.code = "schedule_unavailable"
    result.detail = "isolation may remain in place; the release schedule could not be confirmed"
    return audited


def _arm_timebox(
    principal: str, *, reason: str, actor: str, tenant: str, seconds: float,
    key_sha256: str, request_sha256: str, reason_sha256: str, operation_id: str,
    fleet: _FleetTimeboxArm | None,
) -> TimeboxedContainment:
    from .audit import AuditRefused

    phase, record = _reserve_timebox_arm(
        principal, fleet,
        tenant=tenant,
        request_sha256=request_sha256,
        reason_sha256=reason_sha256,
        idempotency_sha256=key_sha256,
        operation_id=operation_id,
        seconds=seconds,
        now=time.time(),
    )
    if fleet is not None and phase != "claimed":
        raise ControlPlaneDependencyError("the existing scheduled group")
    if phase == "in_progress":
        raise ControlPlaneError(
            "time-boxed containment with this idempotency_key is already in progress"
        )

    with _trace_control_operation(
        "agent_control_plane.timeboxed_contain",
        {
            "control_plane.operation": "timeboxed_contain",
            "control_plane.target_count": 1,
            "control_plane.tenant_bound": bool(tenant),
            "control_plane.idempotent_replay": phase == "existing",
        },
    ):
        if phase == "existing":
            status = str(record["status"])
            ok = status in {"scheduled", "released", "manually_released"}
            result = ControlResult(
                "contain",
                principal,
                ok=ok,
                code="idempotent_replay" if ok else status,
                detail=(
                    "time-boxed containment already recorded"
                    if ok else "prior time-boxed containment did not schedule a release"
                ),
            )
            return _audit_timebox_result(
                _timebox_result(record, result), actor=actor, verb="timebox-replay",
            )

        try:
            from .revocation import shared

            observed = shared().revoked().get(principal)
        except Exception:
            log.warning("control_plane: revocation authority unavailable", exc_info=True)
            result = ControlResult(
                "contain",
                principal,
                ok=False,
                code="dependency_unavailable",
                detail="revocation registry is unavailable",
            )
            return _audit_timebox_result(
                _timebox_result(record, result), actor=actor, verb="timebox-contain",
            )

        marked_reason = f"{reason} {_timebox_marker(record['operation_id'])}"
        expected_reason = f"{actor}: {marked_reason}"
        if phase == "reclaim":
            record, result = _recover_timebox_arm(record, observed, expected_reason)
            return _audit_timebox_result(
                _timebox_result(record, result), actor=actor, verb="timebox-contain",
            )

        if fleet is None and observed is not None and observed.protected:
            record = _finish_timebox(
                key_sha256,
                status="failed",
                now=time.time(),
                error_code="protected_containment",
                claim=record,
            )
            result = ControlResult(
                "contain",
                principal,
                ok=False,
                code="protected_containment",
                detail="principal already has a separately protected containment",
            )
            return _audit_timebox_result(
                _timebox_result(record, result), actor=actor, verb="timebox-contain",
            )

        try:
            revoked_at = float(record["created_at"])
            if fleet is not None:
                result, release_identity = _contain_reviewed_fleet_target(
                    principal, fleet.target, reason=marked_reason, actor=actor, revoked_at=revoked_at,
                )
            else:
                result = contain(
                    principal, reason=marked_reason, actor=actor, expected_revocation=observed, _revoked_at=revoked_at,
                )
        except ControlPlaneStaleSelection:
            record, result = _superseded_timebox(
                record, now=time.time(), verb="contain",
                detail="isolation changed while arming; current isolation retained",
            )
            return _audit_timebox_result(
                _timebox_result(record, result), actor=actor, verb="timebox-contain",
            )
        if not result.ok:
            record = _finish_timebox(
                key_sha256,
                status="failed",
                now=time.time(),
                error_code="containment_failed",
                claim=record,
            )
            return _audit_timebox_result(
                _timebox_result(record, result), actor=actor, verb="timebox-contain", require_control_audit=True,
            )

        try:
            from .revocation import shared

            landed = shared().revoked().get(principal)
            if landed is None or not _timebox_arm_matches(record, landed, expected_reason):
                raise ControlPlaneError("time-boxed containment could not be verified")
            if fleet is not None:
                return _finish_fleet_timebox_arm(
                    record, result, actor=actor, generation=landed.generation, release_identity=release_identity,
                )
            record = _finish_timebox(
                key_sha256,
                status="scheduled",
                now=time.time(),
                generation=landed.generation,
                claim=record,
            )
            result.detail = "isolated and eligible for release after the saved deadline"
        except AuditRefused:
            raise
        except Exception:
            # The protected containment is intentionally left live. Its durable
            # arming record and marker let the same idempotency key recover a
            # schedule later instead of re-containing or widening access.
            result.ok = False
            result.code = "schedule_unavailable"
            result.detail = "containment remains protected; release schedule is unavailable"
        return _audit_timebox_result(
            _timebox_result(record, result), actor=actor, verb="timebox-contain", require_control_audit=True,
        )


def _observed_release_generation(principal: str) -> str:
    """A legacy release may retire only the matching timebox it observed."""
    from .revocation import shared

    try:
        observed = shared().revoked().get(principal)
        if observed is not None and observed.protected:
            return observed.generation
    except Exception:
        # EDR is authoritative. Optional timebox bookkeeping must not widen
        # a containment when the registry cannot answer this observation.
        pass
    return ""


def _release_with_identity_guard(
    principal: str, *, registry: Any | None, clear: Callable[[], None],
    generation: str | None, identity: str | None, require_unpinned: bool,
):
    from .agent_edr import release as edr_release
    from .authority_effects import authority_effect_fence

    with ExitStack() as guards:
        def checked_clear() -> None:
            # This callback starts under the native principal and revocations
            # write locks. Only then take the existing trust/effect fence, and
            # keep it through publication (not just the dependent-store clear).
            guards.enter_context(authority_effect_fence())
            if not _matches_fleet_widen_identity(
                principal, identity, verb="release", require_unpinned=require_unpinned,
            ):
                raise RevocationGenerationMismatch("the reviewed release identity changed")
            clear()

        return edr_release(
            principal, registry=registry, expected_generation=generation,
            durable_clear=checked_clear if identity is not None else clear,
        )


def release(principal: str, *, actor: str = "", registry: Any | None = None,
            expected_generation: str | None = None,
            _expected_identity: str | None = None,
            _require_unpinned: bool = False,
            ) -> ControlResult:
    """Undo a :func:`contain`: unrevoke, unseal, and (external) lift the
    gateway's containment and the trust revocation.

    A reviewed release requires the exact protected generation instead of
    selecting the current generation at apply time.
    """
    _require_enabled("release")
    principal = _check_principal(principal)
    actor = _check_actor(actor)
    if expected_generation is not None and not re.fullmatch(r"[0-9a-f]{32}", expected_generation):
        raise ValueError("reviewed release requires a protected generation")
    result = ControlResult("release", principal, ok=False)
    released_generation = (
        _observed_release_generation(principal)
        if expected_generation is None else expected_generation
    )
    try:
        def _clear_external_authorities() -> None:
            if not is_external(principal):
                return
            agent_id = _external_id(principal)

            # This callback runs inside the protected revocation CAS lock.
            # Clear the trust projection first; if the gateway cannot then be
            # confirmed clear, restore every restrictive projection before
            # returning an error and retaining the protected revocation row.
            if not _set_trust_revoked(agent_id, False, result.notes):
                _set_trust_revoked(agent_id, True, result.notes)
                result.detail = "trust release did not persist"
                raise RuntimeError("dependent trust release did not persist")

            gateway_enrolled = False
            try:
                from .external_agents import contain as xa_contain
                from .external_agents import (
                    containment_state as xa_containment_state,
                )
                from .external_agents import release as xa_release

                before = xa_containment_state(agent_id)
                if before is None:
                    result.notes.append("agent is not enrolled in the gateway")
                    return
                gateway_enrolled = True
                landed = bool(xa_release(agent_id, released_by=actor))
                after = xa_containment_state(agent_id)
                if not landed or after is not False:
                    raise RuntimeError("dependent gateway release did not persist")
            except Exception:
                result.detail = "gateway release did not persist"
                if not _set_trust_revoked(agent_id, True, result.notes):
                    result.notes.append("failed to restore the restrictive trust projection")
                if gateway_enrolled:
                    try:
                        restored = bool(xa_contain(agent_id, contained_by=actor))
                        if not restored or xa_containment_state(agent_id) is not True:
                            result.notes.append(
                                "failed to restore the restrictive gateway projection"
                            )
                    except Exception:
                        result.notes.append(
                            "gateway compensation was unavailable; durable capability "
                            "containment remains in place"
                        )
                raise RuntimeError("dependent containment release failed") from None

        outcome = _release_with_identity_guard(
            principal, registry=registry, clear=_clear_external_authorities,
            generation=expected_generation, identity=_expected_identity,
            require_unpinned=_require_unpinned,
        )
        result.notes.extend(outcome.notes)
        result.notes.extend(f"failed: {f}" for f in outcome.failed)
        result.ok = outcome.contained  # "no failures" in Containment terms
        if outcome.superseded:
            result.code = "concurrent_containment"
            result.detail = "release superseded; newer containment retained"
        elif result.ok:
            result.detail = "released"
        elif not result.detail:
            result.detail = "release incomplete"
    except RevocationGenerationMismatch:
        raise ControlPlaneStaleSelection("The reviewed isolation state changed.") from None
    except Exception as exc:
        _dependency_failure(result, authority="containment authority", exc=exc)
    if result.ok and released_generation:
        try:
            retired = _retire_timeboxes_after_manual_release(
                principal=principal,
                generation=released_generation,
                now=time.time(),
            )
            if retired:
                result.notes.append("retired matching time-boxed release record")
        except Exception:
            # The protected revocation has already been safely released. A
            # later timer sees the absent containment and marks the schedule
            # manual rather than ever recreating or widening authority.
            result.notes.append(
                "time-box record retirement unavailable; timer will verify state"
            )
    return _audit_result(result, actor, result.detail)


def timeboxed_containments() -> list[dict[str, Any]]:
    """Read the active tenant's durable time-box records, earliest first."""

    _active_tenant_scope()  # resolve storage boundary strictly before reading
    from .record_documents import at

    path = _timebox_state_path()
    if not at(path).exists():
        return []
    state = _load_timebox_state(path)
    return [
        dict(record)
        for record in sorted(
            state["records"].values(),
            key=lambda record: (float(record["release_at"]), record["operation_id"]),
        )
    ]


def _claim_due_timeboxes(*, now: float, limit: int) -> list[dict[str, Any]]:
    from .record_documents import at

    path = _timebox_state_path()
    if not at(path).exists():
        return []

    def _claim(state: dict[str, Any]):
        selected: list[dict[str, Any]] = []
        records = sorted(
            state["records"].values(),
            key=lambda record: (float(record["release_at"]), record["operation_id"]),
        )
        for record in records:
            if len(selected) >= limit or float(record["release_at"]) > now:
                break
            stale_lease = (
                record["status"] == "releasing"
                and float(record["lease_until"]) <= now
            )
            if record["status"] != "scheduled" and not stale_lease:
                continue
            record["status"] = "releasing"
            record["lease_until"] = now + _TIMEBOX_LEASE_SECONDS
            record["updated_at"] = now
            record["attempts"] = int(record["attempts"]) + 1
            selected.append(dict(record))
        return selected

    return _mutate_timebox_state(_claim)


def _retry_timebox_release(
    claim: dict[str, Any], *, now: float, error_code: str,
) -> dict[str, Any]:
    def _retry(record: dict[str, Any]) -> None:
        _require_timebox_claim(record, claim)
        record["status"] = "scheduled"
        record["lease_until"] = 0.0
        record["updated_at"] = now
        record["error_code"] = error_code

    return _update_timebox(claim["idempotency_sha256"], _retry)


def _timebox_retry_outcome(
    claim: dict[str, Any], result: ControlResult, *, now: float, error_code: str,
) -> dict[str, Any]:
    try:
        return _retry_timebox_release(claim, now=now, error_code=error_code)
    except _TimeboxClaimLost:
        raise
    except ControlPlaneError:
        result.notes.append("release schedule retry record is unavailable")
        return claim


def _release_due_timebox(
    claim: dict[str, Any], *, now: float, actor: str,
) -> tuple[dict[str, Any], ControlResult, bool]:
    """Resolve one claim and report whether a native audit was also required."""
    from .revocation import shared

    principal = claim["principal"]
    generation = claim["generation"]
    try:
        observed = shared().revoked().get(principal)
    except Exception:
        result = ControlResult(
            "timebox-release", principal, ok=False, code="dependency_unavailable",
            detail="revocation registry is unavailable",
        )
        record = _timebox_retry_outcome(claim, result, now=now, error_code="dependency_unavailable")
        return record, result, False

    if observed is None:
        record = _finish_timebox(
            claim["idempotency_sha256"], status="manually_released", now=now, claim=claim,
        )
        return record, ControlResult(
            "timebox-release", principal, ok=True, code="already_released",
            detail="isolation had already ended; no change was made",
        ), False

    try:
        if (not observed.protected or observed.generation != generation
                or not re.fullmatch(r"[0-9a-f]{32}", generation)):
            raise ControlPlaneStaleSelection("The scheduled isolation is no longer current.")
        identity = claim.get("fleet_release_identity")
        if "fleet_root_sha256" in claim and is_external(principal) and identity is None:
            raise ControlPlaneStaleSelection("The scheduled isolation has no verified external identity.")
        # The checked generation also reaches the strict writer. An ancestor
        # may isolate this target without taking its principal lock in between.
        result = release(
            principal, actor=actor, expected_generation=generation,
            **({"_expected_identity": identity, "_require_unpinned": True} if identity is not None else {}),
        )
    except ControlPlaneStaleSelection:
        record, result = _superseded_timebox(
            claim, now=now, verb="timebox-release",
            detail="isolation no longer matched the schedule; no release was applied",
        )
        return record, result, False

    result.verb = "timebox-release"
    if result.ok:
        record = _finish_timebox(claim["idempotency_sha256"], status="released", now=now, claim=claim)
    else:
        record = _timebox_retry_outcome(claim, result, now=now, error_code="release_failed")
    return record, result, True


def sweep_timeboxed_releases(
    *,
    now: float | None = None,
    actor: str = "",
    limit: int = _MAX_BULK_TARGETS,
) -> list[ControlResult]:
    """Release due schedules only when their protected generation still wins.

    This is scheduler-safe but intentionally does not create a scheduler. A
    deployment's existing job runner can invoke it per active tenant. A timer
    outage is fail-closed: containment remains protected and its durable row is
    retried after its short worker lease expires.
    """

    _require_enabled("timeboxed-release-sweep")
    actor = _check_actor(actor)
    selected_now = time.time() if now is None else now
    if not _valid_timebox_timestamp(selected_now, positive=True):
        raise ValueError("now must be a positive finite timestamp")
    selected_now = float(selected_now)
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= _MAX_BULK_TARGETS:
        raise ValueError(f"limit must be an integer between 1 and {_MAX_BULK_TARGETS}")
    _active_tenant_scope()
    claimed = _claim_due_timeboxes(now=selected_now, limit=limit)
    results: list[ControlResult] = []
    with _trace_control_operation(
        "agent_control_plane.timeboxed_release_sweep",
        {
            "control_plane.operation": "timeboxed_release_sweep",
            "control_plane.due_count": len(claimed),
            "control_plane.tenant_bound": bool(_active_tenant_scope()),
        },
    ):
        for claim in claimed:
            try:
                record, result, require_control_audit = _release_due_timebox(claim, now=selected_now, actor=actor)
            except _TimeboxClaimLost:
                # A reclaimed worker (or a manual release) owns the result.
                # Never overwrite its outcome or add a duplicate terminal audit.
                continue
            results.append(
                _audit_timebox_result(
                    _timebox_result(record, result),
                    actor=actor,
                    verb="timebox-release",
                    require_control_audit=require_control_audit,
                ).result
            )
    return results


_BULK_VERBS = frozenset({"suspend", "resume", "contain", "release"})


def _derived_bulk_timebox_key(root_key: str, principal: str) -> str:
    """Derive a stable per-principal key without persisting the caller key."""

    digest = _sha256_payload(["second-shift.agent-control-plane.reviewed-fleet-timebox.v1", root_key, principal])
    return f"fleet-{digest}"


def _bulk_failure_result(
    *, verb: str, principal: str, actor: str, code: str,
) -> ControlResult:
    result = ControlResult(
        verb,
        principal,
        ok=False,
        code=code,
        detail="bulk action could not be applied",
    )
    return _audit_result(result, actor, result.detail)


def _matches_fleet_widen_identity(
    principal: str, identity: str | None, *, verb: str, pause: Revocation | None = None,
    require_unpinned: bool = False,
) -> bool:
    agent_id = _external_id(principal)
    authorities = _read_fleet_widen_authorities(verb=verb, include_pins=require_unpinned)
    if require_unpinned and agent_id in authorities[3]:
        return False
    current = _fleet_widen_identity(agent_id, *authorities, verb=verb, pause=pause)
    return current is not None and identity is not None and secrets.compare_digest(current, identity)


def _release_fleet_member(principal: str, target: _FleetWidenTarget, *, actor: str) -> ControlResult:
    from .revocation import shared

    with shared().containment_authority(principal):
        try:
            return release(
                principal, actor=actor, expected_generation=target.revocation.generation,
                _expected_identity=target.external_identity,
            )
        except ControlPlaneStaleSelection:
            result = ControlResult(
                "release", principal, ok=False, code="stale_selection",
                detail="the reviewed isolation or identity changed; no release was applied",
            )
            return _audit_result(result, actor, result.detail)


def _unrevoke_fleet_pause(principal: str, target: _FleetWidenTarget, result: ControlResult) -> None:
    from .authority_effects import authority_effect_fence
    from .external_agents import advance_control_generation
    from .revocation import shared

    registry = shared()
    agent_id = _external_id(principal)
    trust_may_have_changed = False
    with registry.containment_authority(principal), ExitStack() as guards:
        def checked_clear() -> None:
            nonlocal trust_may_have_changed
            # The current ordinary row already matched under the writer lock.
            # Re-read enrollment and deployment pins under the existing fence
            # before touching trust or invalidating another control review.
            guards.enter_context(authority_effect_fence())
            if not _matches_fleet_widen_identity(
                principal, target.external_identity, verb="resume", pause=target.revocation,
            ):
                raise RevocationSelectionMismatch("the reviewed pause identity changed")
            advance_control_generation(agent_id)
            trust_may_have_changed = True
            if not _set_trust_revoked(agent_id, False, result.notes):
                raise RuntimeError("dependent trust resume could not be confirmed")

        try:
            if not registry.unrevoke(
                principal, expected_revocation=target.revocation,
                durable_clear=checked_clear if target.external_identity is not None else None,
            ):
                raise RevocationSelectionMismatch("the reviewed ordinary pause changed")
        except Exception:
            if trust_may_have_changed:
                # Keep the agent restrictive on a failed or ambiguous publish.
                # The principal and trust/effect guards are still held here.
                try:
                    if not _set_trust_revoked(agent_id, True, result.notes):
                        result.notes.append("the restrictive trust state could not be confirmed")
                except Exception:
                    result.notes.append("the restrictive trust state could not be confirmed")
            raise


def _resume_fleet_member(principal: str, target: _FleetWidenTarget, *, actor: str) -> ControlResult:
    _require_enabled("resume")
    result = ControlResult("resume", principal, ok=False)
    try:
        _unrevoke_fleet_pause(principal, target, result)
        result.ok = True
        result.detail = "the reviewed pause was lifted"
    except RevocationSelectionMismatch:
        result.code = "stale_selection"
        result.detail = "the reviewed pause or identity changed; no resume was applied"
    except Exception as exc:
        _dependency_failure(result, authority="revocation authority", exc=exc)
    return _audit_result(result, actor, result.detail)


def _native_pause_goal_still_active(principal: str, goal_id: int | None) -> bool:
    from .world_model import open_world

    if goal_id is None:
        return False
    try:
        # This immutable goal ID was selected with strict workspace filtering.
        goal = open_world().get_goal(goal_id)
        return goal is not None and goal.status == "active" and _native_pause_goal_principal(goal) == principal
    except Exception:
        raise ControlPlaneDependencyError("native Fleet Pause work") from None


def _write_fleet_pause(principal: str, target: _FleetPauseTarget, result: ControlResult, reason: str) -> None:
    from .authority_effects import authority_effect_fence
    from .external_agents import advance_control_generation
    from .revocation import shared

    registry = shared()
    with registry.containment_authority(principal), ExitStack() as guards:
        def prepare_pause() -> str | None:
            # Registry first proves absence under its shared strict writer. A
            # stale row never enters the external-authority mutation below.
            if target.external_identity is None:
                if not _native_pause_goal_still_active(principal, target.active_goal_id):
                    raise RevocationSelectionMismatch("the reviewed native work changed")
                return None

            guards.enter_context(authority_effect_fence())
            if not _matches_fleet_widen_identity(principal, target.external_identity, verb="suspend"):
                raise RevocationSelectionMismatch("the reviewed active enrollment changed")
            agent_id = _external_id(principal)
            revision = advance_control_generation(agent_id)
            if revision is None or not _set_trust_revoked(agent_id, True, result.notes):
                raise RuntimeError("dependent trust pause could not be confirmed")
            # The strict writer publishes this same nonce as ordinary pause
            # provenance, while the effect fence still excludes trust changes.
            return revision

        registry.revoke(principal, reason=reason, expected_revocation=None, before_write=prepare_pause)


def _suspend_fleet_member(principal: str, target: _FleetPauseTarget, *, actor: str, reason: str) -> ControlResult:
    _require_enabled("suspend")
    result = ControlResult("suspend", principal, ok=False)
    try:
        _write_fleet_pause(principal, target, result, f"{actor}: {reason}")
        result.ok = True
        result.detail = "the reviewed target was paused"
    except RevocationSelectionMismatch:
        result.code = "stale_selection"
        result.detail = "the reviewed work or identity changed; no pause was applied"
    except Exception as exc:
        _dependency_failure(result, authority="revocation authority", exc=exc)
    return _audit_result(result, actor, reason if result.ok else result.detail)


def _check_fleet_isolation_target(principal: str, target: _FleetPauseTarget, guards: ExitStack) -> None:
    from .authority_effects import authority_effect_fence

    if target.external_identity is None:
        current = _native_pause_goal_still_active(principal, target.active_goal_id)
    else:
        guards.enter_context(authority_effect_fence())
        current = _matches_fleet_widen_identity(principal, target.external_identity, verb="suspend")
    if not current:
        raise RevocationSelectionMismatch("the reviewed active target changed")


def _contain_reviewed_fleet_target(
    principal: str, target: _FleetPauseTarget, *, reason: str, actor: str, revoked_at: float | None = None,
) -> tuple[ControlResult, str | None]:
    with ExitStack() as guards:
        result = contain(
            principal, reason=reason, actor=actor, expected_revocation=None, _revoked_at=revoked_at,
            _before_write=lambda: _check_fleet_isolation_target(principal, target, guards),
        )
        identity = None
        if revoked_at is not None and result.ok and is_external(principal):
            # The shared effect fence acquired at the protected writer is
            # still held while reading the now-landed external authority.
            identity = _fleet_widen_identity(
                _external_id(principal), *_read_fleet_widen_authorities(verb="release"), verb="release",
            )
            if identity is None:
                raise ControlPlaneDependencyError("the scheduled isolation identity")
        return result, identity


def _contain_fleet_member(
    principal: str, target: _FleetPauseTarget, *, actor: str, reason: str,
    seconds: float | None, root_key: str | None, review: _FleetScheduleReview | None,
) -> ControlResult:
    from .revocation import shared

    try:
        if seconds is not None and root_key is not None and review is not None:
            timebox = contain_timeboxed(
                principal, reason=reason, actor=actor, release_after_seconds=seconds,
                idempotency_key=_derived_bulk_timebox_key(root_key, principal),
                _fleet=_FleetTimeboxArm(review, target),
            )
            result = timebox.result
            if result.code == "superseded":
                result.code = "stale_selection"
            result.release_scheduled = bool(
                timebox.status == "scheduled" and result.ok and result.audit_written is True
                and re.fullmatch(r"[0-9a-f]{32}", timebox.containment_generation)
            )
            return result
        with shared().containment_authority(principal):
            return _contain_reviewed_fleet_target(principal, target, reason=reason, actor=actor)[0]
    except (ControlPlaneStaleSelection, RevocationSelectionMismatch):
        result = ControlResult(
            "contain", principal, ok=False, code="stale_selection",
            detail="the reviewed work or identity changed; no isolation was applied",
        )
        return _audit_result(result, actor, result.detail)


def _fleet_schedule_review(selection: BulkSelection, root_key: str | None) -> _FleetScheduleReview | None:
    if root_key is None:
        return None
    if selection.verb != "contain" or selection.tenant != _active_tenant_scope():
        raise ControlPlaneStaleSelection("Select the exact group for scheduled isolation again.")
    root = _fleet_timebox_root(selection.tenant, root_key)
    assert root is not None
    return _FleetScheduleReview(root, _sha256_payload([
        "second-shift.fleet-timebox-review.v1", selection.tenant, selection.platform, selection.principals,
        selection.snapshot_sha256, selection.captured_at,
    ]))


def _replay_fleet_schedule(
    selection: BulkSelection, review: _FleetScheduleReview, *, actor: str, reason: str, seconds: float, root_key: str,
) -> BulkControlResult | None:
    records = [row for row in timeboxed_containments() if row.get("fleet_root_sha256") == review.root_sha256]
    if not records:
        return None
    by_principal = {row["principal"]: row for row in records}
    if tuple(sorted(by_principal)) != selection.principals or len(by_principal) != len(records):
        raise ControlPlaneStaleSelection("The original scheduled group could not be confirmed. Nothing was changed.")
    current = _revocations()
    for principal in selection.principals:
        row = by_principal[principal]
        request, _ = _timebox_request_sha256(
            tenant=selection.tenant, principal=principal, actor=actor, reason=reason, seconds=seconds, fleet=review,
        )
        marker_reason = f"{actor}: {reason} {_timebox_marker(row['operation_id'])}"
        observed = current.get(principal)
        if (row.get("fleet_review_sha256") != review.review_sha256
                or row["idempotency_sha256"] != _timebox_idempotency_sha256(
                    selection.tenant, _derived_bulk_timebox_key(root_key, principal),
                )
                or row["request_sha256"] != request or row["status"] != "scheduled"
                or observed is None or observed.generation != row["generation"]
                or not _timebox_arm_matches(row, observed, marker_reason)
                or is_external(principal) and not _matches_fleet_widen_identity(
                    principal, row.get("fleet_release_identity"), verb="release", require_unpinned=True,
                )):
            raise ControlPlaneStaleSelection("The original scheduled group could not be confirmed. Nothing was changed.")

    # Fleet rows become scheduled only after their original native and timed
    # audits landed. A retry observes that durable proof; it starts no writer.
    results = [ControlResult(
        "contain", principal, ok=True, code="idempotent_replay", audit_written=True, release_scheduled=True,
        detail="the original isolation remains scheduled; nothing was changed",
    ) for principal in selection.principals]
    written = _audit("bulk-contain-replay", "*", actor, True, "reviewed existing scheduled isolations",
                     selection_sha256=selection.snapshot_sha256, target_count=len(results))
    return BulkControlResult("contain", selection, results, ok=True, audit_written=written)


def bulk_action(
    selection: BulkSelection,
    *,
    verb: str,
    actor: str = "",
    reason: str | None = None,
    release_after_seconds: float | None = None,
    idempotency_key: str | None = None,
) -> BulkControlResult:
    """Apply one safe verb to an exact, freshly revalidated fleet selection.

    Results are intentionally per-principal rather than a synthetic all-good
    response. An interruption or dependency error leaves restrictive state in
    place and exposes precisely which rows require a new reviewed selection.
    Timed containment requires an idempotency key and stores one durable,
    recoverable release record per target.
    """

    if not isinstance(verb, str) or verb not in _BULK_VERBS:
        raise ValueError(
            "bulk verb must be one of " + ", ".join(sorted(_BULK_VERBS))
        )
    _require_enabled(f"bulk-{verb}")
    actor = _check_actor(actor)
    requires_reason = verb in {"suspend", "contain"}
    selected_reason = _check_reason(reason) if requires_reason else None
    if not requires_reason and reason is not None:
        raise ValueError(f"bulk {verb} does not accept a reason")
    selected_seconds, root_key = _fleet_schedule_fields(verb, release_after_seconds, idempotency_key)
    schedule_review = _fleet_schedule_review(selection, root_key)
    if schedule_review is not None and selected_seconds is not None and root_key is not None:
        replay = _replay_fleet_schedule(
            selection, schedule_review, actor=actor, reason=selected_reason or "", seconds=selected_seconds, root_key=root_key,
        )
        if replay is not None:
            return replay

    # Never use the supplied object as a live wildcard. This fresh scan checks
    # both the complete state digest and the exact membership before any row
    # reaches the existing containment/revocation authority.
    guarded_targets = _refresh_bulk_selection(
        selection, verb=verb, actor=actor, reason=selected_reason, seconds=selected_seconds,
        root_sha256=schedule_review.root_sha256 if schedule_review is not None else None,
    )
    results: list[ControlResult] = []
    with _trace_control_operation(
        "agent_control_plane.bulk_action",
        {
            "control_plane.operation": "bulk_action",
            "control_plane.verb": verb,
            "control_plane.target_count": len(selection.principals),
            "control_plane.platform_selected": bool(selection.platform),
            "control_plane.tenant_bound": bool(selection.tenant),
            "control_plane.timeboxed": selected_seconds is not None,
        },
    ):
        for principal in selection.principals:
            try:
                if verb == "suspend":
                    result = _suspend_fleet_member(
                        principal, guarded_targets[principal], reason=selected_reason or "", actor=actor,
                    )
                elif verb == "resume":
                    result = _resume_fleet_member(principal, guarded_targets[principal], actor=actor)
                elif verb == "release":
                    result = _release_fleet_member(principal, guarded_targets[principal], actor=actor)
                else:
                    result = _contain_fleet_member(
                        principal, guarded_targets[principal], actor=actor, reason=selected_reason or "",
                        seconds=selected_seconds, root_key=root_key, review=schedule_review,
                    )
            except (KeyboardInterrupt, SystemExit):
                raise
            except ControlPlaneDisabled:
                raise
            except Exception as exc:
                from .audit import AuditRefused

                if isinstance(exc, AuditRefused):
                    raise
                log.warning(
                    "control_plane: bulk %s failed for one principal",
                    verb,
                    exc_info=True,
                )
                result = _bulk_failure_result(
                    verb=verb,
                    principal=principal,
                    actor=actor,
                    code="action_error",
                )
            results.append(result)
            if verb in _FLEET_REVIEW_VERBS and result.audit_written is not True:
                from .audit import AuditRefused

                # A previous row may have changed. Stop before another
                # action rather than claim a completed batch without evidence.
                raise AuditRefused(f"a fleet {verb} audit could not be confirmed")
            if verb in {"resume", "suspend", "contain"} and not result.ok and result.code != "stale_selection":
                # Only a known, audited no-op permits continuing the group
                # batch. A partial receipt lets the caller reconcile safely.
                break
    summary = BulkControlResult(
        verb=verb,
        selection=selection,
        results=results,
        ok=bool(results) and all(result.ok for result in results),
    )
    summary.audit_written = _audit(
        f"bulk-{verb}",
        "*",
        actor,
        summary.ok,
        f"bulk {verb} completed for {len(results)} reviewed principal(s)",
        selection_sha256=selection.snapshot_sha256,
        target_count=len(results),
        platform=selection.platform or "",
        timeboxed=selected_seconds is not None,
    )
    if not summary.audit_written:
        summary.notes.append("bulk control audit row was not written")
    return summary


def attenuate(principal: str, *, deny_tools: Any = (), max_risk: str | None = None,
              max_dollars: float | None = None, max_wall_seconds: float | None = None,
              actor: str = "") -> ControlResult:
    """Narrow an EXTERNAL agent's ceiling in the trust registry. Never widens:
    a request that would raise a risk cap, lift a budget, or drop a denied tool
    is refused whole. Native runs have no persistent per-principal ceiling
    (their grant is minted from ``[capabilities]`` at goal start), so they are
    refused here rather than silently ignored."""
    _require_enabled("attenuate")
    principal = _check_principal(principal)
    actor = _check_actor(actor)
    if not is_external(principal):
        raise ValueError("attenuate applies to external agents (`agent:<id>`) only")
    agent_id = _external_id(principal)
    from .agent_trust import AgentTrustError, attenuate_agent
    result = ControlResult("attenuate", principal, ok=False)
    changed: dict[str, Any] | None = None
    try:
        after, created_overlay = attenuate_agent(
            agent_id,
            deny_tools=deny_tools,
            max_risk=max_risk,
            max_dollars=max_dollars,
            max_wall_seconds=max_wall_seconds,
        )
        if created_overlay:
            result.notes.append("trust entry is config-defined; wrote a managed overlay")
        result.ok = True
        result.detail = "ceiling narrowed"
        changed = {
            "deny_tools": sorted(after.deny_tools),
            "max_risk": after.max_risk,
            "max_dollars": after.max_dollars,
            "max_wall_seconds": after.max_wall_seconds,
        }
    except AgentTrustError as exc:
        message = str(exc)
        if "not in the trust registry" in message:
            raise LookupError(
                f"{principal} is not in the trust registry"
            ) from exc
        safe_request_prefixes = (
            "attenuation requires ",
            "attenuation request does not tighten ",
            "deny_tools ",
            "max_risk ",
            "max_dollars ",
            "max_wall_seconds ",
        )
        if message.startswith(safe_request_prefixes):
            raise ValueError(message) from exc
        _dependency_failure(result, authority="agent trust authority", exc=exc)
    except Exception as exc:
        _dependency_failure(result, authority="agent trust authority", exc=exc)
    extra = {"ceiling": changed} if changed is not None else {}
    return _audit_result(result, actor, result.detail, **extra)


def halt_all(reason: str, *, actor: str = "") -> ControlResult:
    """Arm this deployment's durable local HALT file and verify it.

    This is intentionally not described as cluster-wide. Replicas on other
    hosts need their own shared halt authority; the dashboard uses that hardened
    shared API rather than this local CLI primitive.
    """
    _require_enabled("halt")
    return halt_local(reason, actor=actor)


def halt_local(reason: str, *, actor: str = "") -> ControlResult:
    """Arm the local emergency stop without requiring the optional control plane.

    The basic CLI must remain available on a new installation.  Both CLI
    entrypoints use this same locked, private, audited local authority.
    """
    reason = _check_reason(reason)
    actor = _check_actor(actor)
    from . import killswitch
    result = ControlResult("halt", "*", ok=False)
    try:
        from .file_lock import (
            atomic_write_text,
            cross_process_lock,
            prepare_private_directory,
        )
        path = killswitch._halt_file_path()
        # ``MAVERICK_HALT_FILE`` is caller-selected.  Never seize an existing
        # shared parent by rewriting its ACL; only create a missing dedicated
        # directory or require an existing parent that is already private.
        prepare_private_directory(path.parent)
        with cross_process_lock(
            killswitch._halt_authority_lock_path(path), strict=True,
        ):
            payload = json.dumps({
                "reason": reason,
                "source": f"control_plane:{actor}",
                "created_at": time.time(),
                "generation": secrets.token_urlsafe(24),
                "scope": "local-deployment",
            }, sort_keys=True)
            atomic_write_text(path, payload, mode=0o600)
            result.ok = bool(
                killswitch._halt_file_generation(path) is not None
                and killswitch._file_halt_active(
                    min_interval=0.0, fail_closed=True,
                )
            )
        result.detail = (
            "durable local HALT file armed"
            if result.ok else "local HALT file did not take effect"
        )
    except Exception as exc:
        _dependency_failure(result, authority="local HALT authority", exc=exc)
    return _audit_result(
        result, actor, reason, scope="local-deployment",
        outcome_detail=result.detail, _global=True,
    )


def clear_halt(*, actor: str = "") -> ControlResult:
    """Clear and verify this deployment's local HALT file/process state."""
    _require_enabled("clear-halt")
    return clear_local_halt(actor=actor)


def clear_local_halt(
    *, actor: str = "", reason: str = "manual clear",
) -> ControlResult:
    """Clear only the observed local HALT generation under the strict lock."""
    reason = _check_reason(reason)
    actor = _check_actor(actor)
    from . import killswitch
    result = ControlResult("clear-halt", "*", ok=False)
    # Clearing expands authority. Require a deployment-global intent record
    # before touching either the durable file or the in-process stop. A strict
    # signing/custody refusal must leave the emergency stop in place.
    if not _audit(
        "clear-halt-request", "*", actor, False, reason,
        scope="local-deployment", phase="intent", _global=True,
    ):
        result.code = "audit_unavailable"
        result.detail = "local HALT was not cleared because audit is unavailable"
        result.audit_written = False
        return result
    try:
        from .file_lock import cross_process_lock, require_private_directory

        path = killswitch._halt_file_path()
        # Snapshot the generation before waiting for the writer lock.  An arm
        # that overlaps this clear either changes the generation before we get
        # the lock (and is retained) or publishes after we release it (and is
        # retained).  A clear may delete only the exact generation it observed.
        require_private_directory(path.parent)
        expected_generation = killswitch._halt_file_generation(path)
        expected_process_generation = killswitch._in_process_halt_generation()
        with cross_process_lock(
            killswitch._halt_authority_lock_path(path), strict=True,
        ):
            if killswitch._halt_file_generation(path) != expected_generation:
                raise _ConcurrentHalt

            def _delete_expected_generation() -> None:
                if killswitch._halt_file_generation(path) != expected_generation:
                    raise _ConcurrentHalt
                if expected_generation is not None:
                    path.unlink()

            # Clearing expands authority.  The exact-generation unlink runs
            # inside the strict process barrier; any failure leaves both the
            # durable file and the in-process halt unchanged.
            killswitch.clear(
                durable_clear=_delete_expected_generation,
                expected_in_process_generation=expected_process_generation,
            )
        result.ok = not killswitch._file_halt_active(
            min_interval=0.0, fail_closed=True,
        )
        result.detail = (
            "local HALT file cleared"
            if result.ok else "local HALT file is still active"
        )
        if result.ok and killswitch.is_active():
            result.notes.append(
                "local HALT cleared; another halt authority remains active"
            )
    except (killswitch.HaltGenerationChanged, _ConcurrentHalt):
        result.code = "concurrent_halt"
        result.detail = "newer local HALT generation remains armed"
    except Exception as exc:
        _dependency_failure(result, authority="local HALT authority", exc=exc)
    return _audit_result(
        result, actor, reason, scope="local-deployment",
        outcome_detail=result.detail, _global=True,
    )


def ledger(principal: str, *, since: float | None = None, limit: int = 50) -> list[dict]:
    """The principal's recorded forensic timeline, newest last.

    Whether individual audit rows are signed is deployment/evidence metadata,
    not implied by this convenience view.
    """
    principal = _check_principal(principal)
    from .agent_edr import timeline
    rows = timeline(principal, since=since)
    return [d.to_dict() for d in rows[-max(1, int(limit)):]]


def _strict_halt_active() -> bool:
    """Return current halt state or refuse an unreadable halt authority."""

    from . import killswitch

    try:
        killswitch.check(force_refresh=True, fail_closed=True)
    except killswitch.Halted as exc:
        if exc.source in {"file-error", "shared-error"}:
            raise ControlPlaneDependencyError("halt") from exc
        return True
    except Exception as exc:
        raise ControlPlaneDependencyError("halt") from exc
    return False


def status(*, source: ControlPlaneSnapshot | None = None) -> dict:
    """Console header derived from one reusable authority snapshot."""
    view = source if source is not None else snapshot()
    rows = roster(source=view)
    native = [r for r in rows if r.kind == KIND_NATIVE]
    external = [r for r in rows if r.kind == KIND_EXTERNAL]
    out: dict[str, Any] = {
        "schema": "second-shift.agent-control-plane-status.v1",
        "captured_at": view.captured_at,
        "enabled": enabled(strict=True),
        "halted": _strict_halt_active(),
        "halt_scope": "observed-process-and-configured-authorities",
        "native": {"principals": len(native),
                   "running_goals": sum(r.running_goals for r in native),
                   "suspended": sum(1 for r in native if r.revoked and not r.contained),
                   "contained": sum(1 for r in native if r.contained)},
        "external": {"agents": len(external),
                     "active": sum(1 for r in external if r.state == "active"),
                     "suspended": sum(
                         1 for r in external if r.revoked and not r.contained
                     ),
                     "contained": sum(1 for r in external if r.contained)},
    }
    try:
        from .agent_trust import agent_trust_enforced
        out["trust_enforced"] = bool(agent_trust_enforced())
    except Exception as exc:
        raise ControlPlaneDependencyError("agent trust policy") from exc
    try:
        from .external_agents import enabled as xa_enabled
        out["external_agents_enabled"] = bool(xa_enabled())
    except Exception:
        out["external_agents_enabled"] = False
    try:
        from .agent_edr import posture
        out["posture"] = posture().to_dict()
    except Exception:
        out["posture"] = {}
    return out


__all__ = [
    "AgentPrincipal",
    "BulkControlResult",
    "BulkSelection",
    "ControlPlaneDisabled",
    "ControlPlaneDependencyError",
    "ControlPlaneError",
    "ControlPlaneSnapshot",
    "ControlPlaneStaleSelection",
    "ControlResult",
    "KIND_EXTERNAL",
    "KIND_NATIVE",
    "attenuate",
    "bulk_action",
    "clear_halt",
    "contain",
    "contain_timeboxed",
    "enabled",
    "halt_all",
    "is_external",
    "ledger",
    "lookup",
    "release",
    "resume",
    "roster",
    "snapshot",
    "status",
    "suspend",
    "sweep_timeboxed_releases",
    "select_bulk",
    "timeboxed_containments",
    "valid_principal",
]
