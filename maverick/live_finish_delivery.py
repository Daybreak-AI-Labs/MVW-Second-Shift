"""Resume the spend and audit effects of an already accepted live finish."""
from __future__ import annotations

import json
import logging
import math
import time
from typing import Any

from . import external_agents as xa
from .approval_cards import digest
from .goal_mutations import LIVE_FINISH_RECOVERY_OPERATION

log = logging.getLogger(__name__)
_PREPARED_FIELDS = {"state", "cost", "cap", "over_wall", "contained", "outcome",
                    "steps", "occurred_at", "signing_required"}


def _money(value: Any) -> bool:
    return type(value) in (int, float) and 0 <= value < math.inf


def _encode(receipt: dict) -> str:
    return json.dumps(receipt, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _decode(raw: str, goal_id: int) -> dict:
    try:
        entry = json.loads(raw)
    except (TypeError, ValueError) as exc:
        raise xa.ExternalLiveFinishPending from exc
    if not isinstance(entry, dict) or entry.get("state") not in ("prepared", "spent", "confirmed"):
        raise xa.ExternalLiveFinishPending
    fields = _PREPARED_FIELDS if entry["state"] == "prepared" else _PREPARED_FIELDS | {"response"}
    if (entry.keys() != fields or not _money(entry["cost"])
            or (entry["cap"] is not None and not _money(entry["cap"]))
            or type(entry["over_wall"]) is not bool or type(entry["contained"]) is not bool
            or entry["outcome"] not in ("success", "failure")
            or type(entry["steps"]) is not int or not 0 <= entry["steps"] <= xa._MAX_STEPS
            or not _money(entry["occurred_at"]) or not entry["occurred_at"]
            or type(entry["signing_required"]) is not bool):
        raise xa.ExternalLiveFinishPending
    if "response" in entry:
        response = xa._validated_live_finish_response(entry["response"], goal_id)
        if response["over_wall"] != entry["over_wall"] or response.get("contained", False) != entry["contained"]:
            raise xa.ExternalLiveFinishPending
    return entry


def prepare_live_finish_receipt(*, cost: float, cap: float | None, over_wall: bool,
                                contained: bool, outcome: str, steps: int) -> str:
    """Reserve only the facts needed to complete delivery, never the raw report."""
    from .audit import default_audit_log

    if not _money(cost) or (cap is not None and not _money(cap)):
        raise xa.ExternalLiveFinishPending
    return _encode({
        "state": "prepared", "cost": cost, "cap": cap, "over_wall": over_wall,
        "contained": contained, "outcome": outcome, "steps": steps,
        "occurred_at": time.time(), "signing_required": default_audit_log().signing_enabled,
    })


def deliver_live_finish(
    world: Any, goal_id: int, *, agent_id: str, request_hash: str,
    enrollment: tuple[str, str | int | float], run: dict, initial: str,
) -> dict:
    """Advance a v2 receipt. A failed phase remains recoverable on the same request."""
    from .audit import AuditRefused, EventKind, audit_event, default_audit_log
    from .live_finish_spend import prune_confirmed_live_spend, settle_live_finish

    address = {"agent_id": agent_id, "request_hash": request_hash, "operation_id": LIVE_FINISH_RECOVERY_OPERATION}
    effect_id = digest(["external-live-finish-effect/v2", request_hash])
    raw, entry = initial, _decode(initial, goal_id)
    intent = {key: entry[key] for key in _PREPARED_FIELDS - {"state"}}

    def read() -> str | None:
        return world._get_live_finish_receipt(goal_id, **address)

    def decode_current(saved: str) -> dict:
        current = _decode(saved, goal_id)
        if any(current[key] != value for key, value in intent.items()):
            raise xa.ExternalLiveFinishPending
        return current

    def read_current() -> dict | None:
        saved = read()
        return None if saved is None else decode_current(saved)

    if entry["state"] == "prepared":
        try:
            over_budget = settle_live_finish(
                agent_id=agent_id, goal_id=goal_id, enrollment=enrollment, receipt_id=effect_id,
                cost=entry["cost"], idem=str(run.get("idempotency_key") or "").strip()[:128],
                over_wall=entry["over_wall"], cap=entry["cap"], read_current=read_current,
            )
            result = {"goal_id": goal_id, "over_budget": over_budget, "over_wall": entry["over_wall"]}
            if entry["contained"]:
                result["contained"] = True
            spent = {**entry, "state": "spent", "response": result}
            written = _encode(spent)
            if world._complete_live_finish_receipt(goal_id, **address, expected_receipt=raw, response=written):
                raw, entry = written, spent
            else:
                # Another request may have copied the same charge already.
                current = read()
                if current is None:
                    raise xa.ExternalLiveFinishPending
                raw, entry = current, decode_current(current)
                if entry["state"] == "prepared":
                    raise xa.ExternalLiveFinishPending
        except (xa.ExternalAgentsDependencyError, OSError) as exc:
            raise xa.ExternalLiveFinishPending from exc

    result = entry["response"]
    if entry["state"] == "confirmed":
        return result
    try:
        audited = audit_event(
            EventKind.EXTERNAL_RUN_INGESTED, agent="external_agents", goal_id=goal_id,
            external_agent=agent_id, outcome=entry["outcome"], cost_dollars=entry["cost"], steps=entry["steps"],
            over_budget=result["over_budget"], over_wall=result["over_wall"], live=True,
            live_finish_event_id=effect_id, occurred_at=entry["occurred_at"],
            _require_signed=entry["signing_required"] or default_audit_log().signing_enabled,
        )
        if audited is not True:
            raise xa.ExternalLiveFinishPending
        confirmed = _encode({**entry, "state": "confirmed"})
        if not world._complete_live_finish_receipt(goal_id, **address, expected_receipt=raw, response=confirmed):
            current_entry = read_current()
            if current_entry is None or current_entry["state"] != "confirmed":
                raise xa.ExternalLiveFinishPending
            return current_entry["response"]
    except (AuditRefused, xa.ExternalAgentsDependencyError, OSError) as exc:
        raise xa.ExternalLiveFinishPending from exc

    try:
        prune_confirmed_live_spend(agent_id=agent_id, enrollment=enrollment, receipt_id=effect_id,
                                   read_current=read_current)
    except Exception:  # noqa: BLE001 - a retained marker cannot undo a confirmed finish
        log.warning("Could not release a confirmed live-finish spend marker")
    if not entry["contained"]:
        xa._observe_drift_run(agent_id, run, outcome=entry["outcome"], cost=entry["cost"])
    return result
