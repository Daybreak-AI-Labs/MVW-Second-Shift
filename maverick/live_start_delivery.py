"""Keep a new outside run inactive until its exact admission is durable."""
from __future__ import annotations

import json
import math
import re
import secrets
import time
from collections.abc import Callable
from typing import Any

from . import external_agents as xa
from .approval_cards import ApprovalCardError, digest
from .goal_mutations import START_RETRY_KEY_PATTERN, LiveStartConflict, LiveStartSnapshot
from .live_run_expiry import valid_heartbeat

_PREPARED = {"operation_id", "request_hash", "event_id", "occurred_at", "signing_required"}


def _address(agent_id: str, enrollment: tuple, run: dict) -> tuple[str, str]:
    from .paths import current_tenant_id_strict

    key = run.get("idempotency_key")
    if key is not None and (not isinstance(key, str) or re.fullmatch(START_RETRY_KEY_PATTERN, key) is None):
        raise xa.ExternalAgentsError("Enter a retry key of 1 to 128 letters, numbers or URL-safe symbols.")
    scope = [current_tenant_id_strict(), agent_id, enrollment]
    try:
        seed = ["key", key] if key is not None else ["new", secrets.token_hex(32)]
        operation = digest(["external-live-start-operation/v1", scope, seed])
        request = {name: run.get(name, "" if name != "declared" else None)
                   for name in ("title", "summary", "department", "declared")}
        return operation, digest(["external-live-start-request/v1", operation, request])
    except ApprovalCardError as exc:
        raise xa.ExternalAgentsError("The live run start could not be read.") from exc


def _encode(value: dict) -> str:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _read(snapshot: LiveStartSnapshot, operation_id: str, request_hash: str, event_id: str) -> dict:
    try:
        entry = json.loads(snapshot.receipt)
    except (TypeError, ValueError) as exc:
        raise xa.ExternalLiveStartPending from exc
    expected = _PREPARED | {"heartbeat_seconds"} if snapshot.state == "active" else _PREPARED
    if (type(snapshot.goal_id) is not int or snapshot.goal_id <= 0
            or not isinstance(entry, dict) or entry.keys() != expected
            or (entry["operation_id"], entry["request_hash"], entry["event_id"])
               != (operation_id, request_hash, event_id)
            or not valid_heartbeat(entry["occurred_at"])
            or type(entry["signing_required"]) is not bool):
        raise xa.ExternalLiveStartPending
    if snapshot.state == "active":
        seconds = entry["heartbeat_seconds"]
        if type(seconds) not in (float, int) or not (0 < seconds <= 15):
            raise xa.ExternalLiveStartPending
    return entry


def _cadence(window: float) -> float:
    # Zero disables expiry, not checking whether work can continue.
    return 1.0 if window == 0 else min(15.0, max(window / 4.0, min(1.0, window / 2.0)))


def _active_response(snapshot: LiveStartSnapshot, window: float, entry: dict) -> dict:
    stamp = snapshot.heartbeat_at
    if (snapshot.state != "active" or not valid_heartbeat(stamp)
            or (window > 0 and stamp <= time.time() - window)):
        raise xa.ExternalLiveStartConflict
    return {"goal_id": snapshot.goal_id, "heartbeat_seconds": min(entry["heartbeat_seconds"], _cadence(window))}


def admit_live_start(
    world: Any, *, agent_id: str, enrollment: tuple, run: dict,
    title: str, summary: str, domain: str,
    refresh_authority: Callable[[], float],
) -> tuple[dict, bool]:
    """Prepare, record admission, then activate once. Never audit inside a DB lock."""
    from .audit import EventKind, audit_event, default_audit_log
    from .authority_effects import authority_effect_fence

    operation, request = _address(agent_id, enrollment, run)
    event_id = digest(["external-live-start-admission/v1", operation, request])
    address = {"agent_id": agent_id, "operation_id": operation, "request_hash": request}
    try:
        receipt = _encode({"operation_id": operation, "request_hash": request, "event_id": event_id,
                           "occurred_at": time.time(), "signing_required": default_audit_log().signing_enabled})
        stage = world._prepare_live_external_goal(title, summary, domain=domain, receipt=receipt, **address)
        if stage is None:
            raise xa.ExternalLiveStartPending
        if stage.state not in {"prepared", "active"}:
            raise xa.ExternalLiveStartConflict
        entry = _read(stage, operation, request, event_id)
        if stage.state == "prepared":
            recorded = audit_event(
                EventKind.EXTERNAL_RUN_START_ADMISSION_RECORDED, agent="external_agents",
                goal_id=stage.goal_id, external_agent=agent_id, live_start_event_id=event_id,
                occurred_at=entry["occurred_at"],
                _require_signed=entry["signing_required"] or default_audit_log().signing_enabled,
            )
            if recorded is not True:
                raise xa.ExternalLiveStartPending

        # Recheck after waiting for audit, not before it. Hold the existing
        # authority fence only for this short bound decision and activation.
        with authority_effect_fence():
            window = refresh_authority()
            if type(window) not in (float, int) or not math.isfinite(window) or window < 0:
                raise xa.ExternalLiveStartPending
            if stage.state == "prepared":
                seconds = _cadence(window)
                if seconds <= 0:
                    raise xa.ExternalLiveStartPending
                response = _encode({**entry, "heartbeat_seconds": seconds})
                if world._activate_live_external_goal(
                    stage.goal_id, expected_receipt=stage.receipt, response=response, **address,
                ):
                    return {"goal_id": stage.goal_id, "heartbeat_seconds": seconds}, True
            # An exact retry must not refresh heartbeat or claim a goal that
            # finished while it waited. Never redisclose a stale snapshot.
            current = world._get_live_start_receipt(**address)
            if current is None or current.goal_id != stage.goal_id or current.state == "prepared":
                raise xa.ExternalLiveStartPending
            if current.state != "active":
                raise xa.ExternalLiveStartConflict
            return _active_response(current, window, _read(current, operation, request, event_id)), False
    except LiveStartConflict as exc:
        raise xa.ExternalLiveStartConflict from exc
    except xa.ExternalAgentsError:
        raise
    # failure-policy: fail_closed -- storage, audit or activation could not confirm an active run.
    except Exception as exc:
        raise xa.ExternalLiveStartPending from exc
