"""Outside-run idle policy. Only the world store can change a saved run."""
from __future__ import annotations

import math
import os

LIVE_RUN_ORIGIN_KIND = "external_live_run"
LIVE_RUN_EXPIRY_KIND = "external_run_expired"
LIVE_RUN_EXPIRY_MESSAGE = "Live run stopped because its agent stopped checking in."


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


def sweep_live_external_runs(window: float) -> int:
    """Persist a bounded batch of expirations in the configured workspace."""
    if not 0 < window < math.inf:
        return 0
    from .world_model import close_world_if_owned, open_world

    world = open_world()
    try:
        return world._expire_live_external_goals(window=window, limit=50)
    finally:
        close_world_if_owned(world)
