"""The Outside agents roster: every agent at one of three levels.

* **Watched**: a platform check found it on its platform, nobody added it to
  Second Shift, so it works outside the rules.
* **Added**: enrolled, but Second Shift has not heard from it yet (no
  screening call and no run report).
* **Connected**: enrolled, and it has called Second Shift at least once.

This module only joins what other modules already record (the enrollment
roster and the platform check's list of agents nobody added) into one list,
counts and filters it, and answers the small "has it called yet" question the
guided connect path polls. It enrolls nothing and calls no platform.
"""
from __future__ import annotations

import re
from collections import Counter
from typing import Any

from . import external_agents as xa

LEVELS = ("watched", "added", "connected")
LEVEL_LABELS = {"watched": "Watched", "added": "Added", "connected": "Connected"}

#: A platform check's name to the platform an agent found there is added as.
CHECK_PLATFORMS = {"foundry": "foundry", "copilot_studio": "copilot",
                   "servicenow": "servicenow", "workday": "workday"}
_OTHER_AGENT_BEARER = re.compile(r"ss-(?:a2a|grpc)-[A-Za-z0-9_-]{20,}")


def safe_discovery_ref(entry: object) -> str:
    """The exact cached reference, or empty if it is unfit to display or claim."""
    from .agent_watch import _looks_secret

    if not isinstance(entry, dict):
        return ""
    platform, external_id, ref = (entry.get(key) for key in ("platform", "external_id", "external_ref"))
    if (not all(isinstance(part, str) for part in (platform, external_id, ref))
            or len(platform) > 40 or len(external_id) > 250
            or not xa._EXTERNAL_REF.fullmatch(ref) or not ref.isprintable()
            or ref != f"{platform}:{external_id}" or _looks_secret(ref) or _looks_secret(external_id)
            or _OTHER_AGENT_BEARER.search(ref)):
        return ""
    return ref


def eligible_discoveries(checks: dict | None) -> list[dict]:
    """The same configured, currently unclaimed cache rows every Add surface offers."""
    status = (checks or {}).get("status") or {}
    if not status.get("enabled"):
        return []
    configured = {row["name"] for row in status["platforms"]}
    candidates = [(ref.casefold(), entry) for entry in checks.get("not_enrolled", [])
                  if (ref := safe_discovery_ref(entry)) and entry["platform"] in configured]
    counts = Counter(key for key, _ in candidates)
    return [entry for key, entry in candidates if counts[key] == 1]


def _discovery_text(entry: dict, field: str, limit: int) -> str:
    from .agent_watch import _text

    value = entry.get(field)
    return _text(value, limit) if isinstance(value, str) and len(value) <= 500 else ""


def discovery_revision(entry: dict) -> str:
    """Bind exact cached identity and reviewed fields, ignoring the last poll time."""
    from .approval_cards import digest

    first_seen = entry.get("first_seen_at")
    return digest({
        "external_ref": safe_discovery_ref(entry),
        "name": _discovery_text(entry, "name", 160),
        "description": _discovery_text(entry, "description", 500),
        "owner": _discovery_text(entry, "owner", 200),
        "state": _discovery_text(entry, "state", 64),
        "version": _discovery_text(entry, "version", 160),
        "updated_at": _discovery_text(entry, "updated_at", 160),
        "first_seen_at": float(first_seen) if type(first_seen) in (int, float) and 0 < first_seen < 253402300800 else None,
    })


def enrollment_fields(entry: dict) -> dict[str, str]:
    """Project a discovered agent into the administrator's add form."""
    ref = safe_discovery_ref(entry)
    return {"name": _discovery_text(entry, "name", 64) or ref.partition(":")[2][:64],
            "description": _discovery_text(entry, "description", 500), "owner": _discovery_text(entry, "owner", 200),
            "platform": CHECK_PLATFORMS.get(entry.get("platform"), "custom"),
            "external_ref": ref, "discovery_revision": discovery_revision(entry)}


def _heard_at(row: dict) -> float | None:
    """When Second Shift last heard from an enrolled agent, or ``None``."""
    stamps = [row.get("last_seen"), row.get("last_run_at")]
    good = [float(s) for s in stamps if isinstance(s, (int, float)) and not isinstance(s, bool)]
    return max(good) if good else None


def level_of(row: dict) -> str:
    """The level of one enrolled agent's roster row."""
    return "connected" if _heard_at(row) is not None or int(row.get("runs") or 0) > 0 else "added"


def _received(row: dict) -> str | None:
    """What the agent's last contact was, in words, or ``None`` before any."""
    if level_of(row) != "connected":
        return None
    kind = row.get("last_seen_kind")
    if kind in xa.HEARD_KINDS:
        return xa.HEARD_KINDS[kind]
    return "a run report" if row.get("last_run_at") or row.get("runs") else "a call"


def _enrolled_row(row: dict) -> dict:
    level = level_of(row)
    name = row.get("description") or row["id"]
    return {**row, "level": level, "level_label": LEVEL_LABELS[level], "name": name,
            "platform_key": row["platform"], "heard_at": _heard_at(row), "received": _received(row)}


def _watched_row(entry: dict) -> dict:
    key = CHECK_PLATFORMS.get(str(entry.get("platform")), str(entry.get("platform") or "custom"))
    label = xa.PLATFORMS.get(key) or str(entry.get("platform") or "").replace("_", " ").capitalize()
    return {"id": None, "level": "watched", "level_label": LEVEL_LABELS["watched"],
            "name": entry.get("name") or entry.get("external_id") or "", "platform_key": key,
            "platform_label": label, "state": entry.get("state") or "",
            "external_ref": entry.get("external_ref") or "",
            "first_seen_at": entry.get("first_seen_at"), "last_seen_at": entry.get("last_seen_at"),
            "add_as": CHECK_PLATFORMS.get(str(entry.get("platform")), "")}


def build(agents: list[dict], found: list[dict], *, level: str | None = None,
          platform: str | None = None) -> dict[str, Any]:
    """The roster as ``{"rows", "counts", "platforms"}``.

    ``agents`` is :func:`external_agents.roster`; ``found`` is the platform
    check's agents nobody added. ``counts`` and ``platforms`` always describe
    the whole roster; ``level`` and ``platform`` (ignored when not one of the
    listed values) narrow only ``rows``. Rows are Connected first, then Added,
    then Watched, by name."""
    rows = [_enrolled_row(a) for a in agents] + [_watched_row(f) for f in found]
    order = {"connected": 0, "added": 1, "watched": 2}
    rows.sort(key=lambda r: (order[r["level"]], str(r["name"]).casefold(), str(r["id"] or r["external_ref"])))
    counts = {name: sum(1 for r in rows if r["level"] == name) for name in LEVELS}
    counts["total"] = len(rows)
    keys = sorted({r["platform_key"] for r in rows})
    platforms = [{"key": k, "label": xa.PLATFORMS.get(k) or k.replace("_", " ").capitalize()} for k in keys]
    shown = [r for r in rows
             if (level not in LEVELS or r["level"] == level)
             and (platform not in keys or r["platform_key"] == platform)]
    return {"rows": shown, "counts": counts, "platforms": platforms}


def connection(agent_id: str) -> dict | None:
    """Level, last-heard time and what was received for one enrolled agent,
    or ``None`` when it is not enrolled. Nothing else about the agent."""
    for row in xa.roster():
        if row["id"] == agent_id:
            built = _enrolled_row(row)
            return {"id": agent_id, "level": built["level"], "last_heard_at": built["heard_at"],
                    "received": built["received"]}
    return None
