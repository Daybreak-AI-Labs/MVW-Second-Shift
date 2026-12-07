"""Stage exact expiry audit evidence without changing live stop or spend semantics."""
from __future__ import annotations

import sqlite3
import time
from dataclasses import replace

import pytest

from tests.new import test_live_finish_atomic as records

backend = records.backend
_AGENT = records._AGENT
_WORKSPACE = "expiry-outbox-own"
_EXPIRY_KIND = "external_live_expiry"


def _overdue(name, world, *, marked=True):
    if marked:
        goal = world._create_live_external_goal("Fixture live work", "", agent_id=_AGENT, domain="")
    else:
        goal = world.create_goal("Fixture unrelated work", owner=f"agent:{_AGENT}")
        world.set_goal_status(goal, "active")
    records._execute(name, world, f"UPDATE goals SET heartbeat_at={time.time() - 600!r} WHERE id={goal}")
    return goal


def _expire(world, *, mode=False, limit=50):
    return world._expire_live_external_goals(window=60.0, limit=limit, expiry_signing_required=mode)


@pytest.mark.parametrize("source", ["heartbeat", "finish", "timer"])
def test_every_expiry_stages_one_exact_durable_event_without_accounting(backend, source):
    name, connect = backend
    with records._workspace(_WORKSPACE):
        world = connect(_WORKSPACE)
        goal = _overdue(name, world)
        if source == "heartbeat":
            assert world._heartbeat_live_external_goal(
                goal, agent_id=_AGENT, window=60.0, expiry_signing_required=False,
            ) == "expired"
        elif source == "finish":
            assert not world._finish_live_external_goal(
                goal, agent_id=_AGENT, summary="Late result", outcome="success", steps=["Late step"],
                cost_dollars=2.25, input_tokens=15, output_tokens=21, tool_calls=2,
                request_hash="f" * 64, heartbeat_window=60.0, expiry_signing_required=False,
            )
        else:
            assert _expire(world) == 1
        world.close()

        restarted = connect(_WORKSPACE)
        receipts, cursor = restarted._pending_live_expiry_audits(limit=1)
        receipt, = receipts
        event = restarted.query("SELECT id,ts FROM goal_events WHERE goal_id=? AND kind='external_run_expired'",
                                (goal,), system=True)[0]
        assert cursor is None
        assert (receipt.goal_id, receipt.event_id, receipt.occurred_at) == (goal, event[0], event[1])
        assert (receipt.agent_id, receipt.signing_required) == (_AGENT, False)
        assert restarted.get_goal(goal).status == "blocked"
        assert records._counts(restarted, goal) == (1, 0, 0)
        assert _expire(restarted) == 0
        assert restarted._pending_live_expiry_audits(limit=1) == (receipts, None)


def test_pending_pages_skip_invalid_and_cas_retains_original_workspace(backend):
    name, connect = backend
    with records._workspace(_WORKSPACE):
        world = connect(_WORKSPACE)
        goals = [_overdue(name, world) for _ in range(5)]
        assert _expire(world) == 5
        # A malformed historical event remains unreadable, but must not
        # prevent a bounded scan from reaching subsequent rows.
        records._execute(name, world, f"UPDATE goal_events SET ts=0 WHERE goal_id={goals[0]}")
        first, after = world._pending_live_expiry_audits(limit=2)
        assert [receipt.goal_id for receipt in first] == goals[1:2]
        assert after is not None and after[0] == goals[1]
        second, after = world._pending_live_expiry_audits(after=after, limit=2)
        assert [receipt.goal_id for receipt in second] == goals[2:4]
        final, after = world._pending_live_expiry_audits(after=after, limit=2)
        assert [receipt.goal_id for receipt in final] == goals[4:]
        assert after is None

        receipt, = first
        assert not world._ack_live_expiry_audit(replace(receipt, occurred_at=receipt.occurred_at + 1))
        assert not world._ack_live_expiry_audit(replace(receipt, agent_id=records._OTHER))
        assert world._require_live_expiry_audit_signing(receipt)
        assert not world._ack_live_expiry_audit(receipt)
        strengthened, _ = world._pending_live_expiry_audits(limit=2)
        assert strengthened == [replace(receipt, signing_required=True)]

    with records._workspace("expiry-outbox-neighbor"):
        neighbor = connect("expiry-outbox-neighbor")
        assert neighbor._pending_live_expiry_audits() == ([], None)
        assert not neighbor._ack_live_expiry_audit(strengthened[0])

    with records._workspace(_WORKSPACE):
        # A later edit does not erase the historical fact of the expiry.
        world.set_goal_status(goals[1], "cancelled")
        assert world._ack_live_expiry_audit(strengthened[0])
        assert not world._ack_live_expiry_audit(strengthened[0])
        assert world.get_goal(goals[1]).status == "cancelled"
        assert records._counts(world, goals[1]) == (1, 0, 0)


def test_unmarked_and_already_expired_historical_rows_are_not_staged(backend):
    name, connect = backend
    with records._workspace(_WORKSPACE):
        world = connect(_WORKSPACE)
        normal = _overdue(name, world, marked=False)
        old = _overdue(name, world)
        world.set_goal_status(old, "blocked")
        world.append_event(old, "external_agents", "external_run_expired", "Synthetic legacy expiry")
        new = _overdue(name, world)
        assert _expire(world, mode=True) == 1
        receipts, cursor = world._pending_live_expiry_audits()
        assert [receipt.goal_id for receipt in receipts] == [new]
        assert receipts[0].signing_required is True
        assert cursor is None
        assert world.get_goal(normal).status == "active"
        assert world.get_goal(old).status == "blocked"


def test_expiry_receipt_failure_rolls_back_block_and_goal_event(backend):
    name, connect = backend
    with records._workspace(_WORKSPACE):
        world, witness = connect(_WORKSPACE), connect(_WORKSPACE)
        goal = _overdue(name, world)
        saved = witness.get_goal(goal)
        if name == "sqlite":
            records._execute(
                name, world, "CREATE TRIGGER refuse_expiry_receipt AFTER INSERT ON goal_mutation_receipts "
                             f"WHEN NEW.kind='{_EXPIRY_KIND}' "
                             "BEGIN SELECT RAISE(ABORT, 'Fixture refused expiry receipt'); END",
            )
            error = sqlite3.IntegrityError
        else:
            from psycopg.errors import RaiseException

            records._execute(name, world, "CREATE FUNCTION refuse_expiry_receipt() RETURNS trigger LANGUAGE plpgsql "
                                         "AS $$ BEGIN RAISE EXCEPTION 'Fixture refused expiry receipt'; END; $$")
            records._execute(name, world, "CREATE TRIGGER refuse_expiry_receipt AFTER INSERT ON goal_mutation_receipts "
                                         f"FOR EACH ROW WHEN (NEW.kind='{_EXPIRY_KIND}') "
                                         "EXECUTE FUNCTION refuse_expiry_receipt()")
            error = RaiseException
        with pytest.raises(error, match="Fixture refused expiry receipt"):
            _expire(world)
        assert witness.get_goal(goal) == saved
        assert records._counts(witness, goal) == (0, 0, 0)
        assert witness._pending_live_expiry_audits() == ([], None)


def test_expiry_audit_delivery_respects_forced_postgres_rls(records_in_postgres, monkeypatch):
    from maverick.world_model_backends.postgres import PostgresWorldModel
    from tools.load_check import test_database as limited_database

    monkeypatch.setenv("MAVERICK_PG_RLS", "1")
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
    with limited_database(records_in_postgres) as (_, _, dsn), PostgresWorldModel(dsn) as world:
        with records._workspace(_WORKSPACE):
            assert world._rls and world.login_bypasses_rls is None
            goal = _overdue("postgres", world)
            assert _expire(world) == 1
            receipts, cursor = world._pending_live_expiry_audits()
            receipt, = receipts
            assert receipt.goal_id == goal and cursor is None
        with records._workspace("expiry-outbox-rls-neighbor"):
            assert world._pending_live_expiry_audits() == ([], None)
            assert not world._require_live_expiry_audit_signing(receipt)
            assert not world._ack_live_expiry_audit(receipt)
        with records._workspace(_WORKSPACE):
            assert world._pending_live_expiry_audits() == ([receipt], None)
            assert world._ack_live_expiry_audit(receipt)
            assert world.get_goal(goal).status == "blocked"
