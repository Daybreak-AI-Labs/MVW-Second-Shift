"""A live external finish commits its Operating Record changes once or not at all."""
from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack, contextmanager

import pytest

from maverick import audit, config
from maverick import external_agents as xa
from maverick.paths import reset_tenant, set_tenant
from maverick.world_model import WorldModel, _dec_field

_AGENT = "fixture-helpdesk"
_OTHER = "fixture-operations"
_NOT_LIVE = "run is not live under this agent"
_FAULT = "fixture refused live finish"


@contextmanager
def _workspace(tenant):
    token = set_tenant(tenant)
    try:
        yield
    finally:
        reset_tenant(token)


@pytest.fixture(params=["sqlite", "postgres"])
def backend(request, tmp_path, monkeypatch):
    name = request.param
    dsn = None
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "1")
    monkeypatch.setenv("MAVERICK_WORLD_BACKEND", name)
    monkeypatch.setenv("MAVERICK_AUDIT_SIGNING_KEY", "8f" * 32)
    if name == "postgres":
        # Verify exact tenant predicates independently of RLS with the
        # disposable database's administrative test login.
        monkeypatch.setenv("MAVERICK_PG_RLS", "0")
        dsn = request.getfixturevalue("records_in_postgres")
    config.reset_config_cache()
    with ExitStack() as stack:
        def connect(workspace="local"):
            if dsn:
                from maverick.world_model_backends.postgres import PostgresWorldModel

                world = PostgresWorldModel(dsn)
            else:
                world = WorldModel(tmp_path / f"{workspace}.sqlite3")
            stack.callback(world.close)
            return world

        try:
            yield name, connect
        finally:
            config.reset_config_cache()


@pytest.fixture
def finish_audits(monkeypatch):
    actual = audit.audit_event
    seen = []

    def capture(kind, **fields):
        written = actual(kind, **fields)
        if kind == audit.EventKind.EXTERNAL_RUN_INGESTED and fields.get("live"):
            seen.append((written, fields))
        return written

    monkeypatch.setattr(audit, "audit_event", capture)
    return seen


def _enroll(agent_id=_AGENT):
    xa.enroll(agent_id, "custom", description="Synthetic regression fixture", max_dollars=10.0)


def _start(world):
    return xa.start_run(
        _AGENT, {"title": "Synthetic helpdesk run"},
        world_factory=lambda: world, halt_world_factory=lambda: world,
    )["goal_id"]


def _report(label="first", *, cost=1.25):
    return {
        "summary": f"Finished {label} report",
        "outcome": "success",
        "steps": [f"Recorded {label} work"],
        "cost_dollars": cost,
        "input_tokens": 15,
        "output_tokens": 21,
        "tool_calls": 2,
        "idempotency_key": f"finish-report-{label}",
    }


def _finish(world, goal_id, report=None, *, agent_id=_AGENT):
    return xa.finish_run(agent_id, goal_id, report or _report(), world_factory=lambda: world)


def _meter(agent_id=_AGENT):
    entry = xa._load_sidecar(strict=True)[agent_id]
    return entry.get("spent_dollars", 0.0), entry.get("runs", 0), entry.get("run_keys", {})


def _counts(world, goal_id):
    counts = []
    for table in ("goal_events", "episodes", "signoffs"):
        rows = world.query(
            f"SELECT COUNT(*) FROM {table} WHERE goal_id = ?", (goal_id,), system=True,
        )
        counts.append(rows[0][0])
    return tuple(counts)


def _execute(backend_name, world, statement):
    if backend_name == "sqlite":
        with world._writing() as connection:
            connection.execute(statement)
    else:
        with world._tx() as cursor:
            cursor.execute(statement)


def _seed_signoff(backend_name, world, goal_id):
    # A decidable prior record can exist after reopening. Seed it independently
    # of the finish and verify successful replacement revokes it atomically.
    _execute(backend_name, world,
             "INSERT INTO signoffs(goal_id, decision, decided_by, created_at) "
             f"VALUES ({goal_id}, 'approved', 'fixture-reviewer', 1)")


def _completed_at(world, goal_id):
    rows = world.query("SELECT completed_at FROM goals WHERE id = ?", (goal_id,), system=True)
    return rows[0][0]


def _assert_one_finish(world, goal_id, report, seen):
    goal = world.get_goal(goal_id)
    assert goal.status == "done"
    assert goal.result == report["summary"]
    assert _completed_at(world, goal_id) is not None
    assert _counts(world, goal_id) == (1, 1, 0)
    stored = world.query("SELECT summary FROM episodes WHERE goal_id = ?", (goal_id,), system=True)
    assert _dec_field(stored[0][0], context="episodes.summary") == report["summary"]
    events = world.query(
        "SELECT agent, kind, content FROM goal_events WHERE goal_id = ? ORDER BY id",
        (goal_id,), system=True,
    )
    assert [(row[0], row[1], _dec_field(row[2], context="goal_events.content"))
            for row in events] == [(f"agent:{_AGENT}", "status", report["steps"][0])]
    episode = world.list_episodes(goal_id=goal_id)[0]
    assert episode.ended_at is not None
    assert episode.outcome == "success"
    assert episode.cost_dollars == report["cost_dollars"]
    assert (episode.input_tokens, episode.output_tokens, episode.tool_calls) == (15, 21, 2)
    assert _meter() == (report["cost_dollars"], 1, {report["idempotency_key"]: goal_id})
    assert len(seen) == 1
    written, entry = seen[0]
    assert written is True
    assert entry["goal_id"] == goal_id and entry["cost_dollars"] == report["cost_dollars"]
    assert entry["external_agent"] == _AGENT and entry["steps"] == 1


def test_live_finish_race_accepts_one_report(backend, finish_audits, monkeypatch):
    name, connect = backend
    _enroll()
    first, second = connect(), connect()
    goal_id = _start(first)
    _seed_signoff(name, first, goal_id)
    both_saw_live = threading.Barrier(2)

    def pause_after_initial_read(world):
        read = world.get_goal
        first_read = True

        def stale_read(requested):
            nonlocal first_read
            result = read(requested)
            if requested == goal_id and first_read:
                first_read = False
                assert result.status == "active"
                # The initial gateway read is speculative, before any writer lock.
                both_saw_live.wait(timeout=8)
            return result

        monkeypatch.setattr(world, "get_goal", stale_read)

    pause_after_initial_read(first)
    pause_after_initial_read(second)
    reports = [_report("first"), _report("second", cost=2.25)]

    def finish(world, report):
        try:
            return _finish(world, goal_id, report)
        except xa.ExternalAgentsError as exc:
            assert _NOT_LIVE in str(exc)
            return None

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(finish, world, report)
                   for world, report in zip((first, second), reports, strict=True)]
        results = [future.result(timeout=15) for future in futures]
    winners = [report for report, result in zip(reports, results, strict=True) if result is not None]
    assert len(winners) == 1
    _assert_one_finish(first, goal_id, winners[0], finish_audits)


@pytest.mark.parametrize("phase", ["after-episode-insert", "before-terminal-update"])
def test_live_finish_write_failure_rolls_back_and_can_retry(backend, finish_audits, phase):
    name, connect = backend
    _enroll()
    writer, witness = connect(), connect()
    goal_id = _start(writer)
    _seed_signoff(name, writer, goal_id)
    before = witness.get_goal(goal_id)
    before_meter = _meter()
    where = f"NEW.goal_id = {goal_id}"
    on = "AFTER INSERT ON episodes"
    if phase == "before-terminal-update":
        where = f"NEW.id = {goal_id} AND NEW.status IN ('done', 'blocked')"
        on = "BEFORE UPDATE OF status ON goals"

    if name == "sqlite":
        _execute(name, writer, f"CREATE TRIGGER refuse_finish {on} WHEN ({where}) "
                 f"BEGIN SELECT RAISE(ABORT, '{_FAULT}'); END")
        drop = "DROP TRIGGER refuse_finish"
        driver_error = sqlite3.IntegrityError
    else:
        from psycopg.errors import RaiseException

        _execute(name, writer, "CREATE FUNCTION refuse_finish() RETURNS trigger LANGUAGE plpgsql "
                 f"AS $$ BEGIN RAISE EXCEPTION '{_FAULT}'; END; $$")
        _execute(name, writer, f"CREATE TRIGGER refuse_finish {on} FOR EACH ROW "
                 f"WHEN ({where}) EXECUTE FUNCTION refuse_finish()")
        drop = f"DROP TRIGGER refuse_finish ON {on.split()[-1]}"
        driver_error = RaiseException

    with pytest.raises(driver_error, match=_FAULT):
        _finish(writer, goal_id)
    assert _counts(witness, goal_id) == (0, 0, 1)
    assert witness.get_goal(goal_id) == before
    assert _meter() == before_meter
    assert finish_audits == []

    _execute(name, writer, drop)
    _finish(writer, goal_id)
    _assert_one_finish(witness, goal_id, _report(), finish_audits)


def test_live_finish_respects_prior_reclaim_after_initial_read(backend, finish_audits, monkeypatch):
    _, connect = backend
    _enroll()
    writer, reclaimer = connect(), connect()
    goal_id = _start(writer)
    before_meter = _meter()
    original = writer.get_goal
    marker = "Synthetic reclaim won before finish"

    def read_then_reclaim(requested):
        initial = original(requested)
        assert initial.status == "active"
        # Represent the reclaimer's already-committed terminal record on an
        # independent connection, before finish enters its database write.
        reclaimer.set_goal_status(goal_id, "blocked", result=marker)
        return initial

    monkeypatch.setattr(writer, "get_goal", read_then_reclaim)
    with pytest.raises(xa.ExternalAgentsError, match=_NOT_LIVE):
        _finish(writer, goal_id)
    goal = reclaimer.get_goal(goal_id)
    assert (goal.status, goal.result, _completed_at(reclaimer, goal_id)) == ("blocked", marker, None)
    assert _counts(reclaimer, goal_id) == (0, 0, 0)
    assert _meter() == before_meter
    assert finish_audits == []


def test_live_finish_refuses_other_agent_and_workspace_without_writes(backend, finish_audits):
    _, connect = backend
    with _workspace("fixture-own"):
        _enroll()
        _enroll(_OTHER)
        owner = connect("own")
        goal_id = _start(owner)
        before = owner.get_goal(goal_id)
        owner_meter = _meter()
        other_meter = _meter(_OTHER)
        with pytest.raises(xa.ExternalAgentsError, match=_NOT_LIVE):
            _finish(owner, goal_id, agent_id=_OTHER)
        assert _meter(_OTHER) == other_meter

    with _workspace("fixture-other"):
        _enroll()
        foreign = connect("foreign")
        foreign_meter = _meter()
        with pytest.raises(xa.ExternalAgentsError, match=_NOT_LIVE):
            _finish(foreign, goal_id)
        assert _meter() == foreign_meter

    with _workspace("fixture-own"):
        assert owner.get_goal(goal_id) == before
        assert _counts(owner, goal_id) == (0, 0, 0)
        assert _meter() == owner_meter
        assert finish_audits == []
