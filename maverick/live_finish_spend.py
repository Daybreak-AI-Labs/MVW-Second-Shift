"""Apply one live-finish charge and save its acknowledgment with the meter.

The caller supplies a fresh, exact world receipt read. This module neither
authorizes a live finish nor delivers its audit event.
"""
from __future__ import annotations

import re
import time
from collections.abc import Callable
from sys import float_info
from typing import TypedDict

from . import external_agents as xa
from . import record_documents

_LEDGER = "live_finish_spend_acks"
_RECEIPT_ID = re.compile(r"[0-9a-f]{64}")
_PERIOD_KEY = re.compile(r"(?!0000)[0-9]{4}-(?:0[1-9]|1[0-2])")


class _SpendAck(TypedDict):
    goal_id: int
    over_budget: bool
    over_wall: bool


class _SpendMarker(_SpendAck):
    request_hash: str


def _valid_amount(value: object) -> bool:
    return type(value) in (int, float) and 0 <= value <= float_info.max


def _valid_goal(value: object) -> bool:
    return type(value) is int and value > 0


def _valid_receipt_id(value: object) -> bool:
    return isinstance(value, str) and _RECEIPT_ID.fullmatch(value) is not None


def _ack(value: object) -> _SpendAck:
    if (not isinstance(value, dict) or not _valid_goal(value.get("goal_id"))
            or type(value.get("over_budget")) is not bool or type(value.get("over_wall")) is not bool):
        raise xa.ExternalLiveFinishPending
    # Confirmed responses can also carry a containment flag. The sidecar
    # records only what is necessary to acknowledge the applied meter update.
    return {"goal_id": value["goal_id"], "over_budget": value["over_budget"], "over_wall": value["over_wall"]}


def _read_acks(meta: dict) -> dict[str, _SpendMarker]:
    raw = meta.get(_LEDGER, {})
    if not isinstance(raw, dict):
        raise xa.ExternalLiveFinishPending
    acks: dict[str, _SpendMarker] = {}
    for identity, value in raw.items():
        if not _valid_receipt_id(identity):
            raise xa.ExternalLiveFinishPending
        saved = _ack(value)
        request_hash = value.get("request_hash")
        if not _valid_receipt_id(request_hash) or {*saved, "request_hash"} != value.keys():
            raise xa.ExternalLiveFinishPending
        acks[identity] = {**saved, "request_hash": request_hash}
    return acks


def _require_readable_meter(meta: dict) -> None:
    # Missing fields in an old enrollment mean no previous usage. An explicit
    # malformed value cannot be treated like an empty or unlimited meter.
    if (any(not _valid_amount(meta.get(field, 0)) for field in ("spent_dollars", "period_spent"))
            or any(type(value := meta.get(field, 0)) is not int or value < 0
                   for field in ("runs", "wall_violations"))
            or meta.get("period", "total") not in ("monthly", "total")
            or type(meta.get("over_budget", False)) is not bool):
        raise xa.ExternalLiveFinishPending
    if "period_key" in meta:
        period = meta["period_key"]
        if not isinstance(period, str) or _PERIOD_KEY.fullmatch(period) is None:
            raise xa.ExternalLiveFinishPending
    keys = meta.get("run_keys", {})
    if (not isinstance(keys, dict)
            or any(not isinstance(key, str) or not 1 <= len(key) <= 128 or not _valid_goal(value)
                   for key, value in keys.items())):
        raise xa.ExternalLiveFinishPending


def _matching_enrollment(sidecar: dict[str, dict], agent_id: str,
                         enrollment: tuple[str, str | int | float]) -> dict:
    meta = sidecar.get(agent_id)
    if meta is None or xa._live_finish_enrollment_binding(meta) != enrollment:
        raise xa.ExternalLiveFinishPending
    return meta


def _current(read_current: Callable[[], dict | None]) -> dict:
    stage = read_current()
    if not isinstance(stage, dict) or stage.get("state") not in ("prepared", "spent", "confirmed"):
        raise xa.ExternalLiveFinishPending
    return stage


def _save(sidecar: dict[str, dict]) -> None:
    if record_documents.using_postgres():
        # This payload was read strictly under the same database row lock.
        xa._write_sidecar_payload(sidecar)
    else:
        # Outside file editors need not take the advisory lock.
        xa._save_sidecar(sidecar)


def _release_prior_ack(acks: dict[str, _SpendMarker], read_prior: Callable[[int, str], dict | None]) -> None:
    if not acks:
        return
    identity = max(acks, key=lambda key: acks[key]["goal_id"])
    marker = acks[identity]
    try:
        saved = read_prior(marker["goal_id"], marker["request_hash"])
        if (isinstance(saved, dict) and saved.get("state") in ("spent", "confirmed")
                and _ack(saved.get("response")) == _ack(marker)):
            del acks[identity]
    except Exception:  # noqa: BLE001 - preserve the marker if optional cleanup cannot prove delivery
        pass


def settle_live_finish(*, agent_id: str, goal_id: int, enrollment: tuple[str, str | int | float],
                       receipt_id: str, request_hash: str, cost: float, idem: str, over_wall: bool, cap: float | None,
                       read_current: Callable[[], dict | None], read_prior: Callable[[int, str], dict | None]) -> bool:
    """Return this finish's original budget flag, metering at most once."""
    if (not _valid_receipt_id(receipt_id) or not _valid_receipt_id(request_hash)
            or not _valid_goal(goal_id) or not _valid_amount(cost)
            or (cap is not None and not _valid_amount(cap)) or type(over_wall) is not bool
            or not isinstance(idem, str) or len(idem) > 128):
        raise xa.ExternalLiveFinishPending
    with xa._sidecar_locked():
        sidecar = xa._load_sidecar(strict=True)
        meta = _matching_enrollment(sidecar, agent_id, enrollment)
        acks = _read_acks(meta)
        saved = acks.get(receipt_id)
        if saved is not None and saved["request_hash"] != request_hash:
            raise xa.ExternalLiveFinishPending
        # A caller could have read "prepared" before a different worker
        # persisted the spend and a later charge removed this marker. Read
        # again inside the same lock before treating an absent marker as new.
        current = _current(read_current)
        if current["state"] != "prepared":
            applied = _ack(current.get("response"))
            if (applied["goal_id"] != goal_id or applied["over_wall"] != over_wall
                    or (saved is not None and _ack(saved) != applied)):
                raise xa.ExternalLiveFinishPending
            return applied["over_budget"]
        if saved is not None:
            if saved["goal_id"] != goal_id or saved["over_wall"] != over_wall:
                raise xa.ExternalLiveFinishPending
            return saved["over_budget"]

        _require_readable_meter(meta)
        over_budget = xa._meter_spend(meta, goal_id, cost=cost, idem=idem, over_wall=over_wall, cap=cap, now=time.time())
        _require_readable_meter(meta)  # refuse arithmetic overflow before saving
        # The previous spend acknowledgment is only redundant after that exact
        # charge was copied into the world receipt. Piggyback one cleanup on
        # this save without holding a separate lock or delaying any replay.
        _release_prior_ack(acks, read_prior)
        acks[receipt_id] = {"goal_id": goal_id, "request_hash": request_hash,
                            "over_budget": over_budget, "over_wall": over_wall}
        meta[_LEDGER] = acks
        _save(sidecar)
    return over_budget
