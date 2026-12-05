"""Refuse changed native approval targets at the real PostgreSQL vote lock."""
from __future__ import annotations

from hashlib import sha256
from secrets import token_bytes

import pytest

from maverick import paths, world_model
from maverick.approval_cards import decode_approval_detail, encode_operation_approval_detail
from maverick.approval_vote_review import approval_review_identity
from maverick.channel_approvals import ChannelApprovalRefused
from maverick.logging_config import _goal_id_var
from maverick.world_model_backends import postgres
from maverick_dashboard.approval_queue_operations import guard


def _detail(revision: int) -> str:
    return encode_operation_approval_detail(
        action="records.update", summary="Review the operation", target_label="Sample record",
        target={"id": 1}, parameters={"revision": revision}, parameter_summary=["Sample operation"],
        actor="user:requester", role="agent", known_effects=["Records a decision"],
        unresolved_assumptions=[], before="Pending operation", after="Decided", irreversible=False,
    )


@pytest.fixture(params=[False, True], ids=["scoped-query", "row-security"])
def postgres_review_pair(request, records_in_postgres, monkeypatch):
    from tools.load_check import test_database as limited_database

    rls = request.param
    monkeypatch.setenv("MAVERICK_PG_RLS", "1" if rls else "0")
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
    key = token_bytes(32)
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    monkeypatch.setattr(world_model, "_notify_approval_created", lambda *_: None)
    monkeypatch.setattr(postgres.PostgresWorldModel, "_emit_approval_event", lambda *_: None)
    tenant = paths.set_tenant("locked-approval-drift-fixture")
    try:
        with (
            limited_database(records_in_postgres) as (_, _, dsn),
            postgres.PostgresWorldModel(dsn=dsn) as world,
            postgres.PostgresWorldModel(dsn=dsn) as other,
        ):
            with world._tx() as cur:
                cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
                assert cur.fetchone() == (False, False)
            assert world._rls is rls and other._rls is rls
            yield world, other
    finally:
        paths.reset_tenant(tenant)


@pytest.mark.parametrize("drift", ["owner", "claim", "card"])
def test_postgres_native_review_rechecks_goal_owner_claim_and_card_under_lock(postgres_review_pair, drift):
    world, other = postgres_review_pair
    actor, owner, changed_owner = "user:reviewer", "user:owner", "user:new-owner"
    detail = _detail(1)
    binding = decode_approval_detail(detail)["binding_sha256"]
    goal_id = world.create_goal("Review a local sample", owner=owner, domain="fixture-domain")
    token = _goal_id_var.set(goal_id)
    try:
        approval_id = world.create_approval("records.update", detail=detail, approvals_required=2,
                                            requested_by="user:requester")
        control_id = world.create_approval("records.update", detail=detail, approvals_required=2,
                                           requested_by="user:requester")
    finally:
        _goal_id_var.reset(token)
    original = world.get_approval(approval_id)
    assert original is not None and original.goal_id == goal_id
    review = guard(world, original, actor, "approved", binding)
    assert review["state"] is None and review["content_owner"] == owner

    # An unchanged native review on that goal does work. This prevents a
    # bad binding, key or role fixture from satisfying the refusal assertions.
    control = guard(world, world.get_approval(control_id), actor, "approved", binding)
    accepted = world.decide_approval_audited(control_id, "approved", decided_by=actor, reviewed_card=control)
    assert accepted is not None and accepted.final_status is None

    # Commit on an independent connection after review, but before the
    # first connection's real approval lock. Web preflight cannot refuse for it.
    with other._tx() as cur:
        if drift == "owner":
            cur.execute("UPDATE goals SET owner = %s WHERE id = %s", (changed_owner, goal_id))
        elif drift == "claim":
            cur.execute("UPDATE approvals SET claimed_by = %s WHERE id = %s", (changed_owner, approval_id))
        else:
            new_detail = _detail(2)
            sealed = postgres._seal(new_detail, "approvals.detail")
            assert sealed != new_detail
            cur.execute("UPDATE approvals SET detail = %s WHERE id = %s", (sealed, approval_id))
        assert cur.rowcount == 1

    current = world.get_approval(approval_id)
    assert current is not None and current.status == "pending"
    if drift == "owner":
        assert approval_review_identity(current) == review["identity"]
        assert world.get_goal(goal_id).owner == changed_owner
    elif drift == "claim":
        assert current.claimed_by == changed_owner
    else:
        assert decode_approval_detail(current.detail)["binding_sha256"] != binding

    with pytest.raises(ChannelApprovalRefused) as refused:
        world.decide_approval_audited(approval_id, "approved", decided_by=actor, reviewed_card=review)
    assert refused.value.reason == "stale_card"
    assert other.get_approval(approval_id) == current
    assert other.get_approval_audit_event(review["event_id"]) is None
    assert other.pending_approval_audit_events(approval_id=approval_id) == []
    with other._tx() as cur:
        cur.execute("SELECT COUNT(*) FROM approval_signoffs WHERE approval_id = %s", (approval_id,))
        assert cur.fetchone() == (0,)
        cur.execute("SELECT COUNT(*) FROM approval_audit_outbox WHERE approval_id = %s", (approval_id,))
        assert cur.fetchone() == (0,)
