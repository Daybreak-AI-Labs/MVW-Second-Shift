"""Outside-run idle policy and delivery of already saved expiry evidence."""
from __future__ import annotations

import logging
import math
import os
from dataclasses import replace
from typing import Any

log = logging.getLogger(__name__)

LIVE_RUN_ORIGIN_KIND = "external_live_run"
LIVE_RUN_EXPIRY_KIND = "external_run_expired"
LIVE_RUN_EXPIRY_MESSAGE = "Live run stopped because its agent stopped checking in."
_EXPIRY_AUDIT_BATCH = 8


def live_run_window_seconds() -> float | None:
    """Return a positive idle window or explicit zero. Unknown policy is None."""
    raw: object = os.environ.get("MAVERICK_ORPHAN_RECLAIM_SECONDS")
    if raw is None:
        from .config import config_source_errors, load_config, single_read

        with single_read():
            section = load_config().get("world_model", {})
            if config_source_errors() or not isinstance(section, dict):
                return None
        raw = section.get("orphan_reclaim_seconds", 60.0)
    if type(raw) not in (int, float, str):
        return None
    try:
        window = float(raw)
    except (ValueError, OverflowError):
        return None
    return window if math.isfinite(window) and window >= 0 else None


def valid_heartbeat(stamp: object) -> bool:
    """Missing or corrupt liveness is not proof that a run can continue."""
    return type(stamp) in (int, float) and 0 < stamp < math.inf


def live_expiry_signing_required() -> bool:
    """Snapshot known effective audit choice before entering a world lock."""
    from ._envparse import coerce_bool
    from .audit import default_audit_log
    from .audit.writer import _resolve_signing
    from .config import config_source_errors, load_config, single_read

    def recognised(value: object) -> bool:
        return type(value) is bool or (
            isinstance(value, str) and bool(value.strip()) and coerce_bool(value, False) == coerce_bool(value, True)
        )

    try:
        with single_read():
            config = load_config()
            if config_source_errors(include_tenant=True) or not isinstance(config, dict):
                return True
            override = os.environ.get("MAVERICK_AUDIT_SIGN")
            if override is not None:
                if not recognised(override):
                    return True
            else:
                section = config.get("audit", {})
                if not isinstance(section, dict) or ("sign" in section and not recognised(section["sign"])):
                    return True
            return default_audit_log().live_expiry_signing_required or _resolve_signing(None)
    # failure-policy: fail_closed -- do not turn uncertainty into unsigned evidence.
    except Exception:
        return True


def drain_live_expiry_audits(world: Any, *, after: tuple[int, str] | None) -> tuple[int, str] | None:
    """Deliver one page of committed expiries, not holding any world lock."""
    from .approval_cards import digest
    from .audit import EventKind, audit_event
    from .paths import current_tenant_id_strict

    pending, cursor = world._pending_live_expiry_audits(after=after, limit=_EXPIRY_AUDIT_BATCH)
    if not pending:
        return cursor  # The storage cursor still advances past malformed candidates.
    workspace = current_tenant_id_strict()
    strengthen = any(not item.signing_required for item in pending) and live_expiry_signing_required()
    for receipt in pending:
        try:
            if strengthen and not receipt.signing_required:
                if not world._require_live_expiry_audit_signing(receipt):
                    continue  # Re-read the exact current receipt on a later pass.
                receipt = replace(receipt, signing_required=True)
            event_id = digest(["external-live-run-expiry/v1", workspace, receipt.goal_id,
                               receipt.event_id, receipt.agent_id, receipt.occurred_at])
            recorded = audit_event(
                EventKind.EXTERNAL_RUN_EXPIRY_RECORDED, agent="external_agents", goal_id=receipt.goal_id,
                external_agent=receipt.agent_id, live_expiry_event_id=event_id, occurred_at=receipt.occurred_at,
                _require_signed=receipt.signing_required,
            )
            if recorded is True:
                world._ack_live_expiry_audit(receipt)
        # failure-policy: fail_closed -- leave this receipt pending without blocking later rows.
        except Exception:
            log.debug("An expired run's audit has not been confirmed. It will be retried.")
    return cursor
