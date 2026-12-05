"""Saved receipts for atomic, revision-bound goal mutations."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from typing import Literal

from .crypto_at_rest import (
    EncryptionUnavailable,
    at_rest_enabled,
    bound_str_context,
    is_sealed_str,
    seal_bound_to_str,
    unseal_from_str,
)
from .live_run_expiry import LIVE_RUN_ORIGIN_KIND, valid_heartbeat

LIVE_FINISH_RECEIPT_KIND = "external_live_finish"
LIVE_FINISH_RECEIPT_OPERATION = "v1"
LIVE_FINISH_RECOVERY_OPERATION = "v2"
LIVE_EXPIRY_RECEIPT_KIND = "external_live_expiry"
LIVE_EXPIRY_PENDING_SIGNED = "pending-signed"
LIVE_EXPIRY_PENDING_UNSIGNED = "pending-unsigned"
LIVE_EXPIRY_DELIVERED = "delivered"
LIVE_EXPIRY_PENDING = (
    f"kind='{LIVE_EXPIRY_RECEIPT_KIND}' AND receipt IN ('{LIVE_EXPIRY_PENDING_SIGNED}', '{LIVE_EXPIRY_PENDING_UNSIGNED}')"
)
LIVE_EXPIRY_PENDING_INDEX = (
    "CREATE INDEX IF NOT EXISTS idx_live_expiry_pending "
    f"ON goal_mutation_receipts(request_hash,goal_id,operation_id) WHERE {LIVE_EXPIRY_PENDING}"
)
LIVE_START_RECEIPT_KIND = "external_live_start"
LIVE_START_PENDING_ORIGIN = "external_live_start_pending"
START_RETRY_KEY_PATTERN = r"^[A-Za-z0-9._~-]{1,128}$"
LIVE_START_INDEX_NAME = "uq_live_start_operation"
LIVE_START_INDEX = (
    f"CREATE UNIQUE INDEX IF NOT EXISTS {LIVE_START_INDEX_NAME} ON goal_mutation_receipts(operation_id) "
    f"WHERE kind='{LIVE_START_RECEIPT_KIND}'"
)
LIVE_START_RECEIPT_SELECT = (
    "SELECT g.id,g.status,g.updated_at,g.heartbeat_at,o.kind,o.ref,r.request_hash,r.receipt,r.created_at "
    "FROM goal_mutation_receipts r JOIN goals g ON g.id=r.goal_id "
    "LEFT JOIN goal_origins o ON o.goal_id=g.id "
    f"WHERE r.kind='{LIVE_START_RECEIPT_KIND}'"
)
_START_DIGEST = re.compile(r"[0-9a-f]{64}\Z")
_MAX_START_RECEIPT = 4096

SCHEMA = (
    "CREATE TABLE IF NOT EXISTS goal_mutation_receipts ("
    "goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE, kind TEXT NOT NULL, "
    "operation_id TEXT NOT NULL, actor TEXT NOT NULL, request_hash TEXT NOT NULL, "
    "receipt TEXT NOT NULL, created_at DOUBLE PRECISION NOT NULL, "
    "PRIMARY KEY(goal_id, kind, operation_id, actor))"
)


@dataclass(frozen=True)
class LiveExpiryAuditReceipt:
    goal_id: int
    event_id: int
    agent_id: str
    occurred_at: float
    signing_required: bool


def live_expiry_workspace_binding(tenant: str | None) -> str:
    # Child RLS follows the current goal. Bind to the *original* workspace so
    # reassigning a goal cannot deliver its old event into a new Audit trail.
    raw = json.dumps(["external-live-expiry-workspace/v1", tenant], separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def live_expiry_pending_state(signing_required: bool) -> str:
    return LIVE_EXPIRY_PENDING_UNSIGNED if signing_required is False else LIVE_EXPIRY_PENDING_SIGNED


def valid_live_expiry_audit_receipt(receipt: LiveExpiryAuditReceipt) -> bool:
    from .agent_trust import valid_agent_id

    return (isinstance(receipt, LiveExpiryAuditReceipt) and valid_agent_id(receipt.agent_id)
            and type(receipt.goal_id) is int and 0 < receipt.goal_id < (1 << 63)
            and type(receipt.event_id) is int and 0 < receipt.event_id < (1 << 63)
            and valid_heartbeat(receipt.occurred_at) and receipt.occurred_at <= 253402300799
            and type(receipt.signing_required) is bool)


def decode_live_expiry_audit_page(rows, limit: int) -> tuple[list[LiveExpiryAuditReceipt], tuple[int, str] | None]:
    """Advance over inspected SQL candidates even when a receipt cannot be trusted."""
    next_page = (rows[limit - 1][0], rows[limit - 1][1]) if len(rows) > limit else None
    read = []
    for goal_id, operation_id, owner, occurred_at, state, event_id, event_time in rows[:limit]:
        if (not isinstance(owner, str) or not owner.startswith("agent:")
                or event_id is None or str(event_id) != operation_id or event_time != occurred_at
                or state not in (LIVE_EXPIRY_PENDING_SIGNED, LIVE_EXPIRY_PENDING_UNSIGNED)):
            continue
        receipt = LiveExpiryAuditReceipt(goal_id, event_id, owner.removeprefix("agent:"), occurred_at,
                                         state == LIVE_EXPIRY_PENDING_SIGNED)
        if valid_live_expiry_audit_receipt(receipt):
            read.append(receipt)
    return read, next_page


def live_expiry_page_limit(after: tuple[int, str] | None, limit: int) -> int:
    if after is not None and not (isinstance(after, tuple) and len(after) == 2
                                  and type(after[0]) is int and -(1 << 63) <= after[0] < (1 << 63)
                                  and isinstance(after[1], str)):
        raise ValueError("The live expiry page position is invalid.")
    return max(0, min(int(limit), 50))


class LiveStartConflict(ValueError):
    """The start address cannot be used for this exact request."""

    def __init__(self) -> None:
        super().__init__("This live start does not match the original request.")


@dataclass(frozen=True)
class LiveStartSnapshot:
    goal_id: int
    receipt: str
    state: Literal["prepared", "active", "terminal"]
    heartbeat_at: float | None


def validate_live_start_address(operation_id: str, request_hash: str) -> None:
    if not all(isinstance(value, str) and _START_DIGEST.fullmatch(value)
               for value in (operation_id, request_hash)):
        raise LiveStartConflict


def _live_start_receipt_context(goal_id: int, agent_id: str, operation_id: str, request_hash: str) -> str:
    # Include the whole row address in the authenticated context. A sealed
    # receipt from another goal cannot be substituted even in this workspace.
    identity = json.dumps([goal_id, agent_id, operation_id, request_hash], separators=(",", ":")).encode()
    return "goal_mutation_receipts.start_" + hashlib.sha256(identity).hexdigest()


def seal_live_start_receipt(receipt: str, *, goal_id: int, agent_id: str,
                            operation_id: str, request_hash: str, bind_tenant: bool) -> str:
    if not isinstance(receipt, str) or not 0 < len(receipt) <= _MAX_START_RECEIPT:
        raise LiveStartConflict
    if not at_rest_enabled():
        return receipt
    context = _live_start_receipt_context(goal_id, agent_id, operation_id, request_hash)
    return seal_bound_to_str(receipt, context, bind_tenant=bind_tenant)


def decode_live_start_snapshot(row, *, agent_id: str, operation_id: str, request_hash: str) -> LiveStartSnapshot:
    goal_id, status, revision, heartbeat, origin, ref, saved_hash, saved_receipt, saved_revision = row
    if saved_hash != request_hash or origin not in (LIVE_START_PENDING_ORIGIN, LIVE_RUN_ORIGIN_KIND) or ref != agent_id:
        raise LiveStartConflict
    if not isinstance(saved_receipt, str):
        raise EncryptionUnavailable("The saved live start receipt could not be read.")
    context = bound_str_context(saved_receipt)
    if context is not None:
        if context != _live_start_receipt_context(goal_id, agent_id, operation_id, request_hash):
            raise EncryptionUnavailable("The saved live start receipt could not be read.")
        receipt = unseal_from_str(saved_receipt)
    elif is_sealed_str(saved_receipt) or at_rest_enabled():
        raise EncryptionUnavailable("The saved live start receipt could not be read.")
    else:
        receipt = saved_receipt
    if not 0 < len(receipt) <= _MAX_START_RECEIPT:
        raise EncryptionUnavailable("The saved live start receipt could not be read.")
    exact_revision = valid_heartbeat(revision) and revision == saved_revision
    if (exact_revision and origin == LIVE_START_PENDING_ORIGIN
            and status == "blocked" and heartbeat is None):
        return LiveStartSnapshot(goal_id, receipt, "prepared", None)
    current_heartbeat = float(heartbeat) if valid_heartbeat(heartbeat) else None
    if (exact_revision and origin == LIVE_RUN_ORIGIN_KIND
            and status == "active" and current_heartbeat is not None):
        return LiveStartSnapshot(goal_id, receipt, "active", current_heartbeat)
    return LiveStartSnapshot(goal_id, receipt, "terminal", current_heartbeat)
