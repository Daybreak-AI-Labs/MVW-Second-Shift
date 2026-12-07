"""Only the exact authorized outside-agent scorecard presents live run status."""
from __future__ import annotations

import json
import re
import sqlite3
import time
from copy import deepcopy

import pytest

from maverick import external_agents, record_documents, world_model
from maverick_dashboard import _shared, ui_visibility
from tests.new import test_workspace_copilot as copilot

person = copilot.person
signing_key = copilot.signing_key

_PRIMARY = "/external-agents/helpdesk"
_NEIGHBOR = "/external-agents/helpdesk-staging"
_PANEL = 'id="outside-agent-live-runs"'
_LIVE = {"goal_id": 801, "state": "live", "heartbeat_at": 1_800_000_000.0, "expired_at": None}
_EXPIRED = {"goal_id": 802, "state": "expired", "heartbeat_at": 1_800_000_000.0, "expired_at": 1_800_000_080.0}


@pytest.fixture
def live_listing(monkeypatch):
    saved = {"helpdesk": [_LIVE, _EXPIRED], "helpdesk-staging": []}
    original = external_agents.agent_detail

    def detail(agent_id, **kwargs):
        result = original(agent_id, **kwargs)
        if agent_id in saved:
            result["live_runs"] = deepcopy(saved[agent_id])
        return result

    monkeypatch.setattr(external_agents, "agent_detail", detail)
    return saved


@pytest.mark.parametrize("role", ["viewer", "operator"])
def test_exact_copilot_link_shows_native_run_status_without_counting_it_as_spend(person, live_listing, role):
    external_agents.record_run("helpdesk", {"title": "Completed synthetic task", "outcome": "success", "cost_dollars": 0.37})
    client = person(role)
    exact = copilot.lookup(client)
    assert exact.status_code == 200 and exact.json()["href"] == _PRIMARY
    assert "live_runs" not in exact.json()  # Copilot only opens the native record.
    if role == "viewer":
        assert exact.json()["control"] is None

    native = client.get(exact.json()["href"])
    assert native.status_code == 200
    assert _PANEL in native.text
    activity = native.text.split(_PANEL, 1)[1].split("</section>", 1)[0]
    assert "Live run status" in activity and "Last check-in" in activity
    assert re.search(r"Task 801</th>.*?>Active</span>", activity, flags=re.S)
    assert re.search(r"Task 802</th>.*?>Expired</span>", activity, flags=re.S)
    assert "Stopped checking in" in activity
    assert "Cost" not in activity and "$" not in activity
    assert "1 task · $0.37" in native.text and "Succeeded" in native.text

    api = client.get("/api/v1" + _PRIMARY)
    assert api.status_code == 200 and api.headers["Cache-Control"] == "private, no-store"
    assert api.json()["live_runs"] == [_LIVE, _EXPIRED]
    assert api.json()["record"]["runs"] == 1 and len(api.json()["episodes"]) == 1

    neighbor = copilot.lookup(client, "helpdesk-staging").json()
    assert neighbor["description"] == exact.json()["description"] and neighbor["href"] == _NEIGHBOR
    other = client.get(neighbor["href"])
    assert other.status_code == 200 and _PANEL not in other.text
    assert "Task 801" not in other.text and "Task 802" not in other.text
    assert client.get("/api/v1" + _NEIGHBOR).json()["live_runs"] == []


def test_hidden_scorecard_and_copilot_cannot_disclose_run_status(person, live_listing):
    record_documents.at(ui_visibility.store_path()).write_text(json.dumps({"/external-agents": {"viewer": False}}))
    viewer = person("viewer")
    hidden = viewer.get(_PRIMARY)
    result = copilot.lookup(viewer)
    assert hidden.status_code == result.status_code == 403
    assert "Task 801" not in hidden.text and "live_runs" not in result.json()


@pytest.mark.parametrize("malformed", [
    [{**_LIVE, "state": "unexpected-saved-state"}],
    [{**_LIVE, "heartbeat_at": "unexpected-saved-state"}],
    [{**_EXPIRED, "expired_at": None}],
    [_LIVE, _LIVE],
    [{**_LIVE, "goal_id": 900 + index} for index in range(11)],
])
def test_unreadable_run_status_is_not_presented_as_active_or_empty(person, live_listing, malformed):
    live_listing["helpdesk"] = malformed
    viewer = person("viewer")
    for path in (_PRIMARY, "/api/v1" + _PRIMARY):
        response = viewer.get(path)
        assert response.status_code == 503
        assert "unexpected-saved-state" not in response.text
        assert "Task 801" not in response.text


def test_scorecard_reads_the_genuine_saved_expiry_without_an_episode(person):
    world = world_model.open_world()

    def start(agent):
        return external_agents.start_run(agent, {"title": "Synthetic live scorecard task"})["goal_id"]

    live, expired, neighbor = start("helpdesk"), start("helpdesk"), start("helpdesk-staging")
    ordinary = world.create_goal("Ordinary synthetic task", owner="agent:helpdesk")
    assert world.claim_goal_for_run(ordinary) is True
    old = time.time() - 120
    with world._writing() as conn:
        conn.execute("UPDATE goals SET heartbeat_at = ? WHERE id = ?", (old, expired))
    assert world._expire_live_external_goals(window=60) == 1

    viewer = person("viewer")
    lookup = copilot.lookup(viewer)
    reply = viewer.get("/api/v1" + lookup.json()["href"])
    assert reply.status_code == 200
    detail = reply.json()
    assert detail["record"]["runs"] == 0 and detail["episodes"] == []
    runs = {item["goal_id"]: item for item in detail["live_runs"]}
    assert set(runs) == {live, expired}
    assert runs[live]["state"] == "live" and runs[live]["expired_at"] is None
    assert runs[expired]["state"] == "expired" and runs[expired]["heartbeat_at"] == old
    assert runs[expired]["expired_at"] > old
    html = viewer.get(lookup.json()["href"])
    assert html.status_code == 200
    assert f"Task {expired}</th>" in html.text and f"Task {live}</th>" in html.text
    assert f"Task {neighbor}</th>" not in html.text and f"Task {ordinary}</th>" not in html.text
    assert "No task reports yet" in html.text

    world.set_goal_status(expired, "active")
    reopened = viewer.get("/api/v1" + _PRIMARY)
    assert reopened.status_code == 200
    assert [run["goal_id"] for run in reopened.json()["live_runs"]] == [live]


def test_unavailable_saved_status_read_does_not_claim_no_runs(person, monkeypatch):
    def unavailable(_world, _agent_id):
        raise sqlite3.OperationalError("private-storage-fixture marker")

    monkeypatch.setattr(world_model.WorldModel, "_list_live_external_goals", unavailable)
    viewer = person("viewer")
    for path in (_PRIMARY, "/api/v1" + _PRIMARY):
        response = viewer.get(path)
        assert response.status_code == 503
        assert "Saved agent status is unavailable. Reload before deciding what to do next." in response.text
        assert "private-storage-fixture marker" not in response.text
        assert "No task reports yet" not in response.text


@pytest.mark.parametrize("path", [_PRIMARY, "/api/v1" + _PRIMARY], ids=["html", "json"])
def test_unreadable_heartbeat_in_a_saved_live_run_is_not_hidden(person, path):
    world = world_model.open_world()
    goal_id = external_agents.start_run("helpdesk", {"title": "Private synthetic scorecard run"})["goal_id"]
    viewer = person("viewer")
    assert viewer.get(path).status_code == 200
    with world._writing() as conn:
        conn.execute("UPDATE goals SET heartbeat_at = NULL WHERE id = ?", (goal_id,))
    assert world.get_goal(goal_id).status == "active"

    response = viewer.get(path)
    assert response.status_code == 503
    assert "Saved agent status is unavailable. Reload before deciding what to do next." in response.text
    assert "Private synthetic scorecard run" not in response.text
    assert "No task reports yet" not in response.text


def test_signed_scorecard_reuses_dashboard_world_without_reopening_or_closing_it(person, monkeypatch):
    world = _shared._world()
    goal_id = external_agents.start_run(
        "helpdesk", {"title": "Synthetic scorecard task"},
        world_factory=lambda: world, halt_world_factory=lambda: world,
    )["goal_id"]
    reads = []
    lifecycle = []
    read_live = world._list_live_external_goals

    def observe(agent_id):
        reads.append(agent_id)
        return read_live(agent_id)

    def reopen(*_args, **_kwargs):
        lifecycle.append("open")
        raise AssertionError("The scorecard must borrow the existing dashboard world.")

    def close():
        lifecycle.append("close")
        raise AssertionError("The borrower must not close the dashboard world.")

    monkeypatch.setattr(world_model, "open_world", reopen)
    monkeypatch.setattr(world, "_list_live_external_goals", observe)
    monkeypatch.setattr(world, "close", close)
    viewer = person("viewer")
    native = viewer.get(_PRIMARY)
    api = viewer.get("/api/v1" + _PRIMARY)
    assert lifecycle == []
    assert reads == ["helpdesk", "helpdesk"]
    assert native.status_code == api.status_code == 200
    assert f"Task {goal_id}</th>" in native.text
    assert [row["goal_id"] for row in api.json()["live_runs"]] == [goal_id]
