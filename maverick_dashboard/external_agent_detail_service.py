"""Authorized, read-only outside-agent detail shared with the page and Copilot."""
from __future__ import annotations

import re

from fastapi import HTTPException, Request

from maverick import external_agents

from ._shared import _world
from .auth import require_page_permission

_STATUS = {"executed": ("Request completed", "active"), "failed": ("Request failed", "failure"),
    "denied": ("Not approved", "failure"), "expired": ("Approval expired", "idle"),
    "executing": ("Request in progress", "idle"), "pending": ("Waiting for approval", "idle"),
    "indeterminate": ("Result unknown — check connected service", "failure"),
    "accepted": ("Accepted; completion unconfirmed", "idle")}
_ACTIONS = {"get": "Read", "post": "Create", "put": "Replace", "patch": "Update", "delete": "Delete"}
_LIVE_RUN_LIMIT = 10
_MAX_TIMESTAMP = 253402300799  # Last supported UTC second in year 9999.


def _human(value):
    return re.sub(r"[_:.-]+", " ", str(value or "Unavailable")).strip().capitalize()


def _readable_timestamp(value: object) -> bool:
    return type(value) in (int, float) and 0 < value <= _MAX_TIMESTAMP


def _live_run_readback(runs: object) -> list[dict]:
    """Keep the bounded status separate from completed episodes and spend."""
    if not isinstance(runs, list) or len(runs) > _LIVE_RUN_LIMIT:
        raise ValueError("Saved live-run status is unreadable.")
    rows = []
    seen: set[int] = set()
    for run in runs:
        if not isinstance(run, dict):
            raise ValueError("Saved live-run status is unreadable.")
        goal, state = run.get("goal_id"), run.get("state")
        heartbeat, expired = run.get("heartbeat_at"), run.get("expired_at")
        if (type(goal) is not int or goal <= 0 or goal in seen or state not in ("live", "expired")
                or not _readable_timestamp(heartbeat) or (state == "live" and expired is not None)
                or (state == "expired" and (not _readable_timestamp(expired) or expired < heartbeat))):
            raise ValueError("Saved live-run status is unreadable.")
        seen.add(goal)
        rows.append({"goal_id": goal, "state": state, "heartbeat_at": heartbeat, "expired_at": expired})
    return rows


def detail_for(request: Request, agent_id: str):
    require_page_permission(request, "/external-agents")
    try:
        detail = external_agents.agent_detail(agent_id, world_factory=_world)
        detail["live_runs"] = _live_run_readback(detail.get("live_runs", []))
    except external_agents.ExternalAgentsDependencyError as exc:
        raise HTTPException(503, "Saved agent status is unavailable. Reload before deciding what to do next.") from exc
    except external_agents.ExternalAgentsError as exc:
        raise HTTPException(404, "This outside agent is no longer available. Open Outside agents to choose a current agent.") from exc
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "Saved agent status is unavailable. Reload before deciding what to do next.") from exc
    rows = []
    for entry in detail.get("executions", []):
        label, tone = _STATUS.get(entry["status"], ("Status unavailable", "idle"))
        if entry["status"] == "pending":
            approval = entry.get("approval_status")
            if approval == "approved":
                label = "Approved; awaiting agent"
            elif approval == "denied":
                label, tone = "Not approved", "failure"
            elif approval == "unknown":
                label = "Approval needs checking"
        rows.append({"execution_id": entry["execution_id"], "status": label, "tone": tone,
            "connector": _human(entry.get("connector")),
            "action": _ACTIONS.get(str(entry.get("op", "")).lower(), _human(entry.get("op"))),
            **{key: entry[key] for key in ("created_at", "claimed_at", "finished_at") if key in entry},
            "notice": ("The change may already have happened. Check the connected service before submitting another request; this execution will not run again."
                       if entry["status"] == "indeterminate" else
                       "The connected service accepted this request for processing. Completion has not been confirmed. Check that service; this execution will not run again."
                       if entry["status"] == "accepted" else
                       "Second Shift received a completed response. Check the connected service for the business result."
                       if entry["status"] == "executed" else "")})
    detail["execution_readback"] = rows
    return detail
