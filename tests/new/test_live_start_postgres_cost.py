"""A sealed PostgreSQL live start does not read the decryption migration marker."""
from __future__ import annotations

import threading
from hashlib import sha256
from unittest.mock import Mock

import pytest

from maverick import crypto_at_rest, world_model
from maverick.world_model_backends import postgres
from tests.new.test_live_finish_atomic import _workspace

_AGENT = "fixture-live-start"
_TITLE = "Synthetic live run title"
_SUMMARY = "Synthetic starting context"


def _start(world):
    return world._create_live_external_goal(_TITLE, _SUMMARY, agent_id=_AGENT, domain="fixture")


def _statement_kind(query):
    if query.startswith("SELECT set_config('maverick.tenant'"):
        return "workspace"
    if query.startswith("SELECT 1 FROM encryption_migrations"):
        return "migration marker"
    if query.startswith("INSERT INTO goals("):
        return "goal"
    if query.startswith("INSERT INTO goal_origins("):
        return "origin"
    raise AssertionError("Unexpected SQL in a single live start.")


def test_live_start_only_binds_workspace_and_writes_goal_and_origin(monkeypatch):
    pytest.importorskip("psycopg")
    connection = Mock(closed=False)
    cursor = connection.cursor.return_value
    statements = []

    def execute(query, params):
        statements.append(_statement_kind(query))
        if statements[-1] == "migration marker":
            cursor.fetchone.return_value = None
        elif statements[-1] in ("goal", "origin"):
            cursor.fetchone.return_value = (42,)

    cursor.execute.side_effect = execute
    world = object.__new__(postgres.PostgresWorldModel)
    world.conn, world._pool, world._rls = connection, None, True
    world._lock, world._tx_depth = threading.RLock(), threading.local()
    world._posture_ready, world._posture_identity = True, "fixture-live-start"
    monkeypatch.setattr(world_model, "_POSTGRES_STORE_POSTURES", {})
    monkeypatch.setattr(postgres, "_seal", lambda text, field: f"sealed:{field}")

    with _workspace("live-start-cost-owner"):
        assert _start(world) == 42

    assert statements == ["workspace", "goal", "origin"]
    connection.commit.assert_called_once_with()
    connection.rollback.assert_not_called()


@pytest.mark.parametrize("pool_size", ["0", "2"], ids=["single-connection", "pooled"])
def test_live_start_seals_and_keeps_forced_rls_and_atomic_rollback(records_in_postgres, monkeypatch, pool_size):
    import psycopg
    from psycopg.errors import RaiseException

    from tools.load_check import test_database as limited_database

    key = bytes(range(32))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_PER_TENANT", "0")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    monkeypatch.setenv("MAVERICK_PG_RLS", "1")
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", pool_size)
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
    monkeypatch.setattr(world_model, "_POSTGRES_STORE_POSTURES", {})

    with limited_database(records_in_postgres) as (_, _, dsn), postgres.PostgresWorldModel(dsn) as world:
        with _workspace("live-start-cost-owner"), world._tx(observe_encryption_posture=False) as cur:
            cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
            assert cur.fetchone() == (False, False)
            cur.execute("SELECT relforcerowsecurity FROM pg_class "
                        "WHERE oid IN ('goals'::regclass, 'goal_origins'::regclass)")
            assert cur.fetchall() == [(True,), (True,)]

        statements = []
        actual_execute = psycopg.Cursor.execute

        def execute(cursor, query, *args, **kwargs):
            statements.append(_statement_kind(query))
            return actual_execute(cursor, query, *args, **kwargs)

        with _workspace("live-start-cost-owner"):
            with monkeypatch.context() as trace:
                trace.setattr(psycopg.Cursor, "execute", execute)
                goal_id = _start(world)
            assert statements == ["workspace", "goal", "origin"]

            with world._tx(observe_encryption_posture=False) as cur:
                cur.execute("SELECT title,description,connection_selection,status,owner,created_at,heartbeat_at "
                            "FROM goals WHERE id=%s", (goal_id,))
                title, summary, selection, status, owner, created, heartbeat = cur.fetchone()
                assert (status, owner, heartbeat) == ("active", f"agent:{_AGENT}", created)
                assert (title, summary, selection) != (_TITLE, _SUMMARY, "")
                assert crypto_at_rest.bound_str_context(title) == "goals.title"
                assert crypto_at_rest.bound_str_context(summary) == "goals.description"
                assert crypto_at_rest.bound_str_context(selection) == "goals.connection_selection"
                cur.execute("SELECT kind,ref,created_at FROM goal_origins WHERE goal_id=%s", (goal_id,))
                assert cur.fetchone() == ("external_live_run", _AGENT, created)
            goal = world.get_goal(goal_id)
            assert (goal.title, goal.description) == (_TITLE, _SUMMARY)

        with _workspace("live-start-cost-neighbor"), world._tx(observe_encryption_posture=False) as cur:
            cur.execute("SELECT id FROM goals WHERE id=%s", (goal_id,))
            assert cur.fetchone() is None
            cur.execute("SELECT goal_id FROM goal_origins WHERE goal_id=%s", (goal_id,))
            assert cur.fetchone() is None

        with _workspace("live-start-cost-owner"):
            def unavailable():
                raise crypto_at_rest.EncryptionUnavailable("Fixture key unavailable")

            with monkeypatch.context() as no_key:
                no_key.setattr(crypto_at_rest, "_load_or_create_key", unavailable)
                with pytest.raises(crypto_at_rest.EncryptionUnavailable, match="Fixture key unavailable"):
                    _start(world)

            with world._tx(observe_encryption_posture=False) as cur:
                cur.execute("CREATE FUNCTION refuse_cost_origin() RETURNS trigger LANGUAGE plpgsql "
                            "AS $$ BEGIN RAISE EXCEPTION 'Fixture origin unavailable'; END; $$")
                cur.execute("CREATE TRIGGER refuse_cost_origin BEFORE INSERT ON goal_origins "
                            "FOR EACH ROW EXECUTE FUNCTION refuse_cost_origin()")
            with pytest.raises(RaiseException, match="Fixture origin unavailable"):
                _start(world)

            with world._tx(observe_encryption_posture=False) as cur:
                cur.execute("SELECT id FROM goals ORDER BY id")
                assert cur.fetchall() == [(goal_id,)]
                cur.execute("SELECT goal_id FROM goal_origins ORDER BY goal_id")
                assert cur.fetchall() == [(goal_id,)]
