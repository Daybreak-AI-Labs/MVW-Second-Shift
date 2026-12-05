"""A live start remains inert until the same durable receipt is activated."""
from __future__ import annotations

import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

import pytest

from maverick import crypto_at_rest
from maverick.goal_mutations import LiveStartConflict
from tests.new import test_live_finish_atomic as records

backend = records.backend
_AGENT = records._AGENT
_STAGED = '{"state":"prepared","value":"Synthetic private receipt"}'
_ACTIVE = '{"state":"active"}'
_WORKSPACE = "prepare-external-live-fixture"


def _digest(text):
    return sha256(text.encode()).hexdigest()


def _prepare(world, key="first", *, agent_id=_AGENT, request_hash=None):
    return world._prepare_live_external_goal(
        "Synthetic live run", "Start after the required audit", agent_id=agent_id, domain="fixture",
        operation_id=_digest(key), request_hash=request_hash or _digest(f"request-{key}"), receipt=_STAGED,
    )


def _lookup(world, key="first", *, agent_id=_AGENT, request_hash=None):
    return world._get_live_start_receipt(agent_id=agent_id, operation_id=_digest(key),
                                         request_hash=request_hash or _digest(f"request-{key}"))


def _activate(world, goal_id, key="first", expected=_STAGED):
    return world._activate_live_external_goal(goal_id, agent_id=_AGENT, operation_id=_digest(key),
                                             request_hash=_digest(f"request-{key}"),
                                             expected_receipt=expected, response=_ACTIVE)


def _origin(world, goal_id):
    return tuple(world.query("SELECT kind,ref FROM goal_origins WHERE goal_id=?", (goal_id,), system=True)[0])


def test_prepare_is_inert_and_exact_repeat_activates_once_on_reopen(backend, monkeypatch):
    _, connect = backend
    with records._workspace(_WORKSPACE):
        writer, witness = connect(_WORKSPACE), connect(_WORKSPACE)
        monkeypatch.setattr("time.time", lambda: 1_800_000_000.0)
        pending = _prepare(writer)
        goal_id = pending.goal_id
        assert (pending.state, pending.receipt, pending.heartbeat_at) == ("prepared", _STAGED, None)
        assert witness.get_goal(goal_id).status == "blocked"
        assert _origin(witness, goal_id) == ("external_live_start_pending", _AGENT)
        assert witness._heartbeat_live_external_goal(goal_id, agent_id=_AGENT, window=60.0) == "inactive"
        assert witness._expire_live_external_goals(window=1.0) == 0
        assert not witness.claim_goal_for_run(goal_id)
        assert not _activate(witness, goal_id, expected="other review")
        assert _lookup(witness) == pending
        writer.close()

        with pytest.raises(LiveStartConflict):
            _prepare(witness, request_hash=_digest("changed"))
        assert _prepare(witness) == pending

        monkeypatch.setattr("time.time", lambda: 1_800_000_020.0)
        assert _activate(witness, goal_id)
        reopened = connect(_WORKSPACE)
        active = _lookup(reopened)
        assert (active.goal_id, active.state, active.receipt, active.heartbeat_at) == (
            goal_id, "active", _ACTIVE, 1_800_000_020.0,
        )
        assert _prepare(reopened) == active
        assert not _activate(reopened, goal_id)
        assert _origin(reopened, goal_id) == ("external_live_run", _AGENT)
        assert reopened.query("SELECT COUNT(*) FROM goals", system=True)[0][0] == 1


def test_manual_status_changes_do_not_activate_staged_run_or_generic_claim(backend):
    name, connect = backend
    with records._workspace(_WORKSPACE):
        world = connect(_WORKSPACE)
        goal_id = _prepare(world).goal_id
        world.set_goal_status(goal_id, "pending")
        assert world.get_goal(goal_id).status == "blocked"
        world.set_goal_status(goal_id, "active")
        assert world.get_goal(goal_id).status == "blocked"
        # Even after direct administrative edits there is no live origin.
        records._execute(name, world, f"UPDATE goals SET status='pending' WHERE id={goal_id}")
        assert not world.claim_goal_for_run(goal_id)
        records._execute(name, world, f"UPDATE goals SET status='active' WHERE id={goal_id}")
        assert world._heartbeat_live_external_goal(goal_id, agent_id=_AGENT, window=0.0) == "inactive"
        assert not _activate(world, goal_id)
        assert _lookup(world).state == "terminal"
        assert _origin(world, goal_id) == ("external_live_start_pending", _AGENT)


def test_live_start_receipt_is_sealed_and_exact_for_owner_and_workspace(backend, monkeypatch):
    name, connect = backend
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_PER_TENANT", "0")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", bytes(range(32)).hex())
    with records._workspace(_WORKSPACE):
        world = connect(_WORKSPACE)
        first = _prepare(world).goal_id
        other = _prepare(world, key="other").goal_id
        raw = world.query("SELECT receipt FROM goal_mutation_receipts WHERE goal_id=?", (first,), system=True)[0][0]
        assert crypto_at_rest.bound_str_context(raw) is not None
        assert _STAGED not in raw
        assert _lookup(world, agent_id=records._OTHER) is None
        with world._writing() if name == "sqlite" else world._tx() as cursor:
            marker = "?" if name == "sqlite" else "%s"
            cursor.execute(f"UPDATE goal_mutation_receipts SET receipt={marker} WHERE goal_id={marker}", (raw, other))
        with pytest.raises(crypto_at_rest.EncryptionUnavailable):
            _lookup(world, key="other")

    with records._workspace("different-live-start-fixture"):
        assert _lookup(connect("different-live-start-fixture")) is None


def test_concurrent_preparations_share_one_exact_receipt(backend):
    _, connect = backend
    with records._workspace(_WORKSPACE):
        worlds = [connect(_WORKSPACE), connect(_WORKSPACE)]
    ready = threading.Barrier(2)

    def prepare(world):
        with records._workspace(_WORKSPACE):
            ready.wait(timeout=5)
            return _prepare(world)

    with ThreadPoolExecutor(2) as pool:
        futures = [pool.submit(prepare, world) for world in worlds]
        left, right = [task.result(timeout=15) for task in futures]
    assert left == right
    with records._workspace(_WORKSPACE):
        assert worlds[0].query("SELECT COUNT(*) FROM goals", system=True)[0][0] == 1


@pytest.mark.parametrize("write", ["INSERT", "UPDATE"])
def test_failed_start_receipt_write_rolls_back_goal_and_origin(backend, write):
    name, connect = backend
    with records._workspace(_WORKSPACE):
        world, witness = connect(_WORKSPACE), connect(_WORKSPACE)
        initial = _prepare(world) if write == "UPDATE" else None
        if name == "sqlite":
            records._execute(
                name, world, f"CREATE TRIGGER refuse_start_receipt BEFORE {write} ON goal_mutation_receipts "
                             "BEGIN SELECT RAISE(ABORT, 'Fixture refused start receipt'); END",
            )
            error = sqlite3.IntegrityError
        else:
            from psycopg.errors import RaiseException

            records._execute(name, world, "CREATE FUNCTION refuse_start_receipt() RETURNS trigger LANGUAGE plpgsql "
                                         "AS $$ BEGIN RAISE EXCEPTION 'Fixture refused start receipt'; END; $$")
            records._execute(name, world, f"CREATE TRIGGER refuse_start_receipt BEFORE {write} ON "
                                         "goal_mutation_receipts FOR EACH ROW EXECUTE FUNCTION refuse_start_receipt()")
            error = RaiseException

        with pytest.raises(error, match="Fixture refused start receipt"):
            if initial is None:
                _prepare(world)
            else:
                _activate(world, initial.goal_id)
        if initial is None:
            for table in ("goals", "goal_origins", "goal_mutation_receipts"):
                assert witness.query(f"SELECT COUNT(*) FROM {table}", system=True)[0][0] == 0
        else:
            assert _lookup(witness) == initial
            assert witness.get_goal(initial.goal_id).status == "blocked"
            assert _origin(witness, initial.goal_id) == ("external_live_start_pending", _AGENT)


def test_start_receipt_and_activation_respect_forced_postgres_rls(records_in_postgres, monkeypatch):
    from maverick.world_model_backends.postgres import PostgresWorldModel
    from tools.load_check import test_database as limited_database

    monkeypatch.setenv("MAVERICK_PG_RLS", "1")
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
    with limited_database(records_in_postgres) as (_, _, dsn), PostgresWorldModel(dsn) as world:
        with records._workspace(_WORKSPACE):
            assert world._rls and world.login_bypasses_rls is None
            prepared = _prepare(world)
            assert _lookup(world) == prepared
        with records._workspace("other-rls-start-fixture"):
            assert _lookup(world) is None
            assert not _activate(world, prepared.goal_id)
        with records._workspace(_WORKSPACE):
            assert _lookup(world) == prepared
            assert _activate(world, prepared.goal_id)
            assert _lookup(world).state == "active"
