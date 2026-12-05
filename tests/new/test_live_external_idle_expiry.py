"""An overdue outside run cannot revive or overwrite its Operating Record."""
from __future__ import annotations

import sqlite3
import time
from contextlib import contextmanager
from importlib import import_module
from types import SimpleNamespace

import pytest

from maverick import external_agents as xa
from tests.new import test_live_finish_atomic as records

backend = records.backend
_EXPIRY_KIND = "external_run_expired"


def _set_heartbeat(name, world, goal_id, instant):
    records._execute(name, world,
                     f"UPDATE goals SET heartbeat_at={instant!r} WHERE id={int(goal_id)}")


def _heartbeat(world, goal_id, agent_id=records._AGENT):
    return xa.heartbeat(agent_id, goal_id, world_factory=lambda: world, halt_world_factory=lambda: world)


def _saved_heartbeat(world, goal_id):
    return world.query("SELECT heartbeat_at FROM goals WHERE id = ?", (goal_id,), system=True)[0][0]


def _event_kinds(world, goal_id):
    return [row[0] for row in world.query(
        "SELECT kind FROM goal_events WHERE goal_id = ? ORDER BY id", (goal_id,), system=True,
    )]


def _expire(world, *, window=60.0, limit=50):
    return world._expire_live_external_goals(window=window, limit=limit)


def _refusal_trigger(name, world, table, condition):
    fault = "fixture aborted idle lifecycle write"
    if name == "sqlite":
        records._execute(name, world, f"CREATE TRIGGER refuse_idle_write AFTER INSERT ON {table} "
                         f"WHEN ({condition}) BEGIN SELECT RAISE(ABORT, '{fault}'); END")
        return sqlite3.IntegrityError, fault, "DROP TRIGGER refuse_idle_write"

    from psycopg.errors import RaiseException

    records._execute(name, world, "CREATE FUNCTION refuse_idle_write() RETURNS trigger LANGUAGE plpgsql "
                     f"AS $$ BEGIN RAISE EXCEPTION '{fault}'; END; $$")
    records._execute(name, world, f"CREATE TRIGGER refuse_idle_write AFTER INSERT ON {table} FOR EACH ROW "
                     f"WHEN ({condition}) EXECUTE FUNCTION refuse_idle_write()")
    return RaiseException, fault, f"DROP TRIGGER refuse_idle_write ON {table}"


def test_new_run_is_marked_and_fresh_heartbeat_keeps_signoff_and_review_version(backend, monkeypatch):
    name, connect = backend
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "60")
    records._enroll()
    first, witness = connect(), connect()
    goal_id = records._start(first)
    state = witness.get_goal(goal_id)
    origin = witness.query("SELECT kind, ref FROM goal_origins WHERE goal_id = ?",
                           (goal_id,), system=True)[0]
    assert (origin[0], origin[1]) == ("external_live_run", records._AGENT)
    assert _saved_heartbeat(witness, goal_id) >= state.created_at
    records._seed_signoff(name, first, goal_id)
    previous = time.time() - 10
    _set_heartbeat(name, first, goal_id, previous)

    assert _heartbeat(first, goal_id)["continue"] is True
    assert _saved_heartbeat(witness, goal_id) > previous
    assert witness.get_goal(goal_id) == state
    assert records._counts(witness, goal_id) == (0, 0, 1)


def test_initial_heartbeat_window_starts_after_storage_wait(backend, monkeypatch):
    name, connect = backend
    writer, witness = connect(), connect()
    queued = float(int(time.time()))
    acquired, now = queued + 3.0, queued
    model_module = import_module(type(writer).__module__)
    monkeypatch.setattr(model_module, "time", SimpleNamespace(
        time=lambda: now, monotonic=time.monotonic, sleep=time.sleep,
    ))

    if name == "sqlite":
        writing = writer._writing

        @contextmanager
        def after_writer_wait():
            with writing() as connection:
                class Connection:
                    @property
                    def in_transaction(self):
                        return connection.in_transaction

                    def execute(self, statement, *args, **kwargs):
                        nonlocal now
                        result = connection.execute(statement, *args, **kwargs)
                        if statement.strip().upper().startswith("BEGIN IMMEDIATE"):
                            # The local lock is not enough. Other SQLite handles
                            # share the real writer reserved by this statement.
                            now = acquired
                        return result

                yield Connection()

        monkeypatch.setattr(writer, "_writing", after_writer_wait)
    else:
        tx = writer._tx

        @contextmanager
        def after_transaction_wait(*args, **kwargs):
            nonlocal now
            with tx(*args, **kwargs) as cursor:
                now = acquired
                yield cursor

        monkeypatch.setattr(writer, "_tx", after_transaction_wait)

    goal_id = writer._create_live_external_goal("New run after storage wait", "", agent_id=records._AGENT, domain="")
    assert _saved_heartbeat(witness, goal_id) == acquired
    assert witness._heartbeat_live_external_goal(goal_id, agent_id=records._AGENT, window=1) == "live"


def test_live_start_rolls_back_when_its_origin_cannot_be_saved(backend):
    name, connect = backend
    records._enroll()
    writer, witness = connect(), connect()
    error, text, drop = _refusal_trigger(name, writer, "goal_origins", "NEW.kind = 'external_live_start_pending'")
    run = {"title": "Synthetic run after origin recovery", "idempotency_key": "origin-write-retry"}

    def start():
        return xa.start_run(records._AGENT, run, world_factory=lambda: writer, halt_world_factory=lambda: writer)

    with pytest.raises(xa.ExternalLiveStartPending) as failure:
        start()
    assert isinstance(failure.value.__cause__, error)
    assert text in str(failure.value.__cause__)
    assert text not in str(failure.value)
    for table in ("goals", "goal_origins", "goal_mutation_receipts"):
        assert witness.query(f"SELECT COUNT(*) FROM {table}", system=True)[0][0] == 0

    records._execute(name, writer, drop)
    recovered = start()
    goal_id = recovered["goal_id"]
    assert witness.get_goal(goal_id).status == "active"
    origin = witness.query("SELECT kind,ref FROM goal_origins WHERE goal_id=?", (goal_id,), system=True)[0]
    assert (origin[0], origin[1]) == ("external_live_run", records._AGENT)
    assert start() == recovered
    assert witness.query("SELECT COUNT(*) FROM goal_mutation_receipts", system=True)[0][0] == 1


def test_late_heartbeat_blocks_once_and_does_not_meter_after_reopen(backend, monkeypatch):
    name, connect = backend
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "1")
    records._enroll()
    first = connect()
    goal_id = records._start(first)
    before_meter = records._meter()
    old_beat = time.time() - 5
    _set_heartbeat(name, first, goal_id, old_beat)
    before = first.get_goal(goal_id)
    first.close()

    reopened = connect()
    assert _heartbeat(reopened, goal_id)["continue"] is False
    stopped = reopened.get_goal(goal_id)
    assert stopped.status == "blocked"
    assert stopped.updated_at > before.updated_at
    assert stopped.result
    assert _saved_heartbeat(reopened, goal_id) == old_beat
    assert records._completed_at(reopened, goal_id) is None
    assert _event_kinds(reopened, goal_id) == [_EXPIRY_KIND]
    assert records._counts(reopened, goal_id)[:2] == (1, 0)
    assert records._meter() == before_meter
    reopened.close()

    again = connect()
    assert _heartbeat(again, goal_id)["continue"] is False
    assert again.get_goal(goal_id) == stopped
    assert _event_kinds(again, goal_id) == [_EXPIRY_KIND]


def test_first_finish_cannot_overwrite_expired_liveness(backend, monkeypatch):
    name, connect = backend
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "1")
    records._enroll()
    writer, witness = connect(), connect()
    goal_id = records._start(writer)
    _set_heartbeat(name, writer, goal_id, time.time() - 5)
    before_meter = records._meter()

    with pytest.raises(xa.ExternalAgentsError):
        records._finish(witness, goal_id)
    assert writer.get_goal(goal_id).status == "blocked"
    assert _event_kinds(writer, goal_id) == [_EXPIRY_KIND]
    assert records._counts(writer, goal_id)[:2] == (1, 0)
    assert records._meter() == before_meter


def test_heartbeat_does_not_touch_unmarked_work_with_same_owner(backend):
    _, connect = backend
    records._enroll()
    first, witness = connect(), connect()
    goal_id = first.create_goal("Unrelated pending fixture", owner=f"agent:{records._AGENT}")
    before = witness.get_goal(goal_id)
    beat = _saved_heartbeat(witness, goal_id)

    assert _heartbeat(first, goal_id)["continue"] is False
    assert witness.get_goal(goal_id) == before
    assert _saved_heartbeat(witness, goal_id) == beat
    assert _event_kinds(witness, goal_id) == []


def test_store_does_not_confuse_unknown_live_run_with_no_run(backend):
    name, connect = backend
    records._enroll()
    world = connect()
    goal_id = records._start(world)
    records._execute(name, world, f"UPDATE goals SET heartbeat_at=NULL WHERE id={goal_id}")

    # Preserve the invalid record on the read path. The scorecard can then
    # report that status is unavailable rather than silently omitting it.
    assert [tuple(row) for row in world._list_live_external_goals(records._AGENT)] == [(goal_id, None, None)]
    assert _heartbeat(world, goal_id)["continue"] is False
    assert not _event_kinds(world, goal_id)


def test_zero_window_keeps_older_run_live_for_valid_heartbeat_and_finish(backend, monkeypatch):
    name, connect = backend
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "0")
    records._enroll()
    first, witness = connect(), connect()
    goal_id = records._start(first)
    old_beat = time.time() - 1000
    _set_heartbeat(name, first, goal_id, old_beat)

    assert _expire(witness, window=0) == 0
    assert witness.get_goal(goal_id).status == "active"
    assert _heartbeat(witness, goal_id)["continue"] is True
    assert _saved_heartbeat(first, goal_id) > old_beat
    _set_heartbeat(name, first, goal_id, old_beat)
    assert records._finish(witness, goal_id)["goal_id"] == goal_id
    assert _expire(first, window=60) == 0
    assert first.get_goal(goal_id).status == "done"
    assert records._counts(first, goal_id) == (1, 1, 0)
    assert _event_kinds(first, goal_id) == ["status"]


@pytest.mark.parametrize("invalid", ["unreadable", "inf", "nan"])
def test_invalid_idle_window_stops_work_without_touching_saved_run(backend, monkeypatch, invalid):
    _, connect = backend
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "60")
    records._enroll()
    first, witness = connect(), connect()
    goal_id = records._start(first)
    before = witness.get_goal(goal_id)
    before_beat = _saved_heartbeat(witness, goal_id)
    meter = records._meter()

    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", invalid)
    with pytest.raises(xa.ExternalAgentsError):
        records._start(first)
    assert _heartbeat(first, goal_id)["continue"] is False
    with pytest.raises(xa.ExternalAgentsError):
        records._finish(first, goal_id)

    assert witness.query("SELECT COUNT(*) FROM goals", system=True)[0][0] == 1
    assert witness.get_goal(goal_id) == before
    assert _saved_heartbeat(witness, goal_id) == before_beat
    assert records._counts(witness, goal_id) == (0, 0, 0)
    assert records._meter() == meter

    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "60")
    assert _heartbeat(first, goal_id)["continue"] is True
    assert records._finish(first, goal_id)["goal_id"] == goal_id


def test_heartbeat_deadline_is_inclusive_under_a_fixed_clock(backend, monkeypatch):
    name, connect = backend
    records._enroll()
    first, witness = connect(), connect()
    at_deadline, still_live = records._start(first), records._start(first)
    now, window = float(int(time.time()) + 5), 60.0
    _set_heartbeat(name, first, at_deadline, now - window)
    _set_heartbeat(name, first, still_live, now - window + 0.5)
    model_module = import_module(type(first).__module__)
    monkeypatch.setattr(model_module, "time", SimpleNamespace(
        time=lambda: now, monotonic=time.monotonic, sleep=time.sleep,
    ))

    assert first._heartbeat_live_external_goal(still_live, agent_id=records._AGENT, window=window) == "live"
    assert _saved_heartbeat(witness, still_live) == now
    assert first._heartbeat_live_external_goal(at_deadline, agent_id=records._AGENT, window=window) == "expired"
    assert witness.get_goal(at_deadline).status == "blocked"
    assert _event_kinds(witness, at_deadline) == [_EXPIRY_KIND]


def test_sweep_is_bounded_and_scoped_to_genuine_live_runs_in_exact_workspace(backend):
    name, connect = backend
    old_beat = time.time() - 600
    with records._workspace("idle-neighbor"):
        records._enroll()
        neighbor = connect("idle-neighbor")
        neighbor_id = records._start(neighbor)
        _set_heartbeat(name, neighbor, neighbor_id, old_beat)

    with records._workspace("idle-own"):
        records._enroll()
        records._enroll(records._OTHER)
        writer, sweeper = connect("idle-own"), connect("idle-own")
        expired = [records._start(writer), records._start(writer)]
        fresh = records._start(writer)
        unmarked = writer.create_goal("Unrelated active fixture", owner=f"agent:{records._AGENT}")
        writer.set_goal_status(unmarked, "active")
        for goal_id in [*expired, unmarked]:
            _set_heartbeat(name, writer, goal_id, old_beat)

        assert _heartbeat(writer, expired[0], records._OTHER)["continue"] is False
        assert sweeper.get_goal(expired[0]).status == "active"
        assert _saved_heartbeat(sweeper, expired[0]) == old_beat
        assert _expire(sweeper, limit=1) == 1
        assert sorted(writer.get_goal(gid).status for gid in expired) == ["active", "blocked"]
        assert _expire(sweeper, limit=1) == 1
        assert _expire(sweeper) == 0
        assert all(writer.get_goal(gid).status == "blocked" for gid in expired)
        assert all(_event_kinds(writer, gid) == [_EXPIRY_KIND] for gid in expired)
        assert writer.get_goal(fresh).status == writer.get_goal(unmarked).status == "active"
        assert _event_kinds(writer, fresh) == _event_kinds(writer, unmarked) == []
        assert records._meter()[:2] == (0.0, 0)

    with records._workspace("idle-neighbor"):
        assert neighbor.get_goal(neighbor_id).status == "active"
        assert _saved_heartbeat(neighbor, neighbor_id) == old_beat
        assert _event_kinds(neighbor, neighbor_id) == []


def test_expiry_wins_after_the_finish_preflight_and_cannot_be_overwritten(backend, monkeypatch):
    name, connect = backend
    monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", "60")
    records._enroll()
    writer, sweeper = connect(), connect()
    goal_id = records._start(writer)
    read = writer.get_goal
    meter = records._meter()
    read_once = False

    def expire_after_read(requested):
        nonlocal read_once
        snapshot = read(requested)
        if requested == goal_id and not read_once:
            read_once = True
            assert snapshot.status == "active"
            _set_heartbeat(name, sweeper, goal_id, time.time() - 300)
            assert _expire(sweeper) == 1
        return snapshot

    monkeypatch.setattr(writer, "get_goal", expire_after_read)
    with pytest.raises(xa.ExternalAgentsError):
        records._finish(writer, goal_id)
    assert read_once
    assert sweeper.get_goal(goal_id).status == "blocked"
    assert _event_kinds(sweeper, goal_id) == [_EXPIRY_KIND]
    assert records._counts(sweeper, goal_id)[:2] == (1, 0)
    assert records._meter() == meter


def test_confirmed_finish_wins_and_replays_even_after_the_idle_window(backend):
    name, connect = backend
    records._enroll()
    writer, sweeper = connect(), connect()
    goal_id = records._start(writer)
    response = records._finish(writer, goal_id)
    confirmed = sweeper.get_goal(goal_id)
    before_meter = records._meter()
    _set_heartbeat(name, writer, goal_id, time.time() - 600)
    writer.close()

    assert _expire(sweeper) == 0
    assert records._finish(connect(), goal_id) == response
    assert sweeper.get_goal(goal_id) == confirmed
    assert records._counts(sweeper, goal_id) == (1, 1, 0)
    assert _event_kinds(sweeper, goal_id) == ["status"]
    assert records._meter() == before_meter


def test_expiry_rolls_back_status_if_its_event_write_fails(backend):
    name, connect = backend
    records._enroll()
    writer, witness = connect(), connect()
    goal_id = records._start(writer)
    _set_heartbeat(name, writer, goal_id, time.time() - 300)
    records._seed_signoff(name, writer, goal_id)
    before = witness.get_goal(goal_id)
    error, text, drop = _refusal_trigger(
        name, writer, "goal_events", f"NEW.goal_id = {goal_id} AND NEW.kind = '{_EXPIRY_KIND}'",
    )

    with pytest.raises(error, match=text):
        _expire(writer)
    assert witness.get_goal(goal_id) == before
    assert records._counts(witness, goal_id) == (0, 0, 1)

    records._execute(name, writer, drop)
    assert _expire(writer) == 1
    assert witness.get_goal(goal_id).status == "blocked"
    assert _event_kinds(witness, goal_id) == [_EXPIRY_KIND]
    assert records._counts(witness, goal_id) == (1, 0, 0)


def test_postgres_expiry_and_heartbeats_respect_forced_row_security(records_in_postgres, monkeypatch):
    from maverick.world_model_backends.postgres import PostgresWorldModel
    from tools.load_check import test_database as limited_database

    monkeypatch.setenv("MAVERICK_PG_RLS", "1")
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
    with limited_database(records_in_postgres) as (_, _, dsn):
        with records._workspace("forced-idle-neighbor"), PostgresWorldModel(dsn) as neighbor:
            other_id = neighbor._create_live_external_goal(
                "Neighboring live run", "", agent_id=records._AGENT, domain="",
            )
            _set_heartbeat("postgres", neighbor, other_id, time.time() - 600)

        with records._workspace("forced-idle-own"), PostgresWorldModel(dsn) as own:
            assert own._rls
            with own._tx() as cur:
                cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
                assert cur.fetchone() == (False, False)
            goal_id = own._create_live_external_goal("Owned live run", "", agent_id=records._AGENT, domain="")
            assert own._heartbeat_live_external_goal(other_id, agent_id=records._AGENT, window=60) == "inactive"
            assert _expire(own) == 0
            _set_heartbeat("postgres", own, goal_id, time.time() - 600)
            assert _expire(own) == 1
            assert own.get_goal(goal_id).status == "blocked"
            assert _event_kinds(own, goal_id) == [_EXPIRY_KIND]

        with records._workspace("forced-idle-neighbor"), PostgresWorldModel(dsn) as reopened:
            assert reopened.get_goal(other_id).status == "active"
            assert _event_kinds(reopened, other_id) == []
