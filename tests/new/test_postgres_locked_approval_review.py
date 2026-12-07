"""A locked vote reads a quorum snapshot only when the reviewer bound one."""
from __future__ import annotations

from contextlib import nullcontext
from dataclasses import astuple
from hashlib import sha256
from secrets import token_bytes
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from maverick.approval_cards import decode_approval_detail, encode_operation_approval_detail
from maverick.approval_vote_review import approval_review_identity
from maverick.channel_approvals import ChannelApprovalRefused
from maverick.world_model_backends import postgres
from maverick.world_records import Approval


def _detail() -> str:
    return encode_operation_approval_detail(
        action="records.update", summary="Review the operation", target_label="Sample record",
        target={"id": 1}, parameters={}, parameter_summary=["Sample operation"],
        actor="user:requester", role="agent", known_effects=["Records a decision"],
        unresolved_assumptions=[], before="Pending operation", after="Decided", irreversible=False,
    )


@pytest.mark.parametrize("review_kind", ["native", "missing-state", "state-bearing", "empty-state", "invalid-review"])
def test_postgres_locked_review_reads_only_the_snapshot_it_must_compare(monkeypatch, review_kind):
    from maverick import crypto_at_rest

    key = token_bytes(32)
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    actor, owner = "user:reviewer", "user:owner"
    detail = _detail()
    approval = Approval(
        id=19, action="records.update", risk="medium", scope="Sample record", detail=detail,
        provenance=None, status="pending", requested_at=1.0, decided_at=None, claimed_by=actor,
        approvals_required=2, requested_by="user:requester", goal_id=71,
    )
    record = list(astuple(approval))
    for index, field in ((1, "action"), (3, "scope"), (4, "detail")):
        record[index] = postgres._seal(record[index], f"approvals.{field}")
        assert record[index] != getattr(approval, field)

    world = object.__new__(postgres.PostgresWorldModel)
    cursor = Mock()
    source_guard = Mock()
    policy = Mock(wraps=crypto_at_rest.at_rest_enabled)
    load = Mock(wraps=crypto_at_rest._load_existing_key)
    monkeypatch.setattr(crypto_at_rest, "at_rest_enabled", policy)
    monkeypatch.setattr(crypto_at_rest, "_load_existing_key", load)
    queries = []

    def execute(query, _params):
        if query.startswith("SELECT id, action, "):
            queries.append("card")
            cursor.fetchone.return_value = tuple(record)
        elif query.startswith("SELECT approver, decision FROM approval_signoffs "):
            queries.append("signoffs")
            cursor.fetchall.return_value = [("user:other-reviewer", "approved")]
        elif query.startswith("SELECT COUNT(*) FROM approval_audit_outbox "):
            queries.append("audit-pending")
            cursor.fetchone.return_value = (1,)
        elif query.startswith("SELECT owner,domain FROM goals ") and query.endswith(" FOR SHARE"):
            queries.append("owner-for-share")
            cursor.fetchone.return_value = (owner, "fixture-domain")
        else:
            pytest.fail("Unexpected locked review query")

    cursor.execute.side_effect = execute
    state = None
    if review_kind == "state-bearing":
        state = {"status": "pending", "approvals_required": 2, "approved_count": 1,
                 "approvers": ["user:other-reviewer"], "requested_by": "user:requester",
                 "audit_pending_count": 1, "effective": False}
    elif review_kind == "empty-state":
        state = {}  # Falsey is not the same as absent.
    review = {"actor": actor, "approval_id": approval.id, "status": "approved",
              "event_id": "locked-review-fixture", "identity": approval_review_identity(approval),
              "content_owner": owner, "binding": decode_approval_detail(detail)["binding_sha256"],
              "state": state}
    if review_kind == "missing-state":
        review.pop("state")
    malformed = review_kind == "invalid-review"
    outcome = pytest.raises(ChannelApprovalRefused) if review_kind == "empty-state" or malformed else nullcontext()
    with outcome as refused:
        world._require_locked_approval_review(
            cursor, approval.id, "approved", actor, review["event_id"], [] if malformed else review,
            SimpleNamespace(approval_source=source_guard),
        )
    if refused is not None:
        assert refused.value.reason == "stale_card"
    assert (policy.call_count, load.call_count) == (1, 1)
    source_guard.assert_called_once_with(71, owner, "fixture-domain")
    if review_kind in {"state-bearing", "empty-state"}:
        assert queries == ["card", "signoffs", "audit-pending", "owner-for-share"]
    else:
        assert queries == ["card", "owner-for-share"]


@pytest.mark.parametrize("rls", [False, True], ids=["scoped-query", "row-security"])
def test_postgres_locked_review_refuses_intervening_vote_only_for_bound_quorum(records_in_postgres, monkeypatch, rls):
    from maverick import paths, world_model
    from maverick_dashboard.approval_queue_operations import guard
    from tools.load_check import test_database as limited_database

    monkeypatch.setenv("MAVERICK_PG_RLS", "1" if rls else "0")
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
    monkeypatch.setattr(world_model, "_notify_approval_created", lambda *_: None)
    monkeypatch.setattr(postgres.PostgresWorldModel, "_emit_approval_event", lambda *_: None)
    tenant = paths.set_tenant("locked-review-fixture")
    try:
        with (limited_database(records_in_postgres) as (_, _, dsn),
              postgres.PostgresWorldModel(dsn=dsn) as world,
              postgres.PostgresWorldModel(dsn=dsn) as competitor):
            with world._tx() as cursor:
                cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
                assert cursor.fetchone() == (False, False)
            assert world._rls is rls and competitor._rls is rls
            detail = _detail()
            approval_id = world.create_approval("records.update", detail=detail, approvals_required=2,
                                                requested_by="user:requester")
            approval = world.get_approval(approval_id)
            assert approval is not None
            binding = decode_approval_detail(detail)["binding_sha256"]
            reviewer = "user:second-reviewer"
            initial = world.approval_state(approval_id)
            assert initial["approved_count"] == initial["audit_pending_count"] == 0
            native = guard(world, approval, reviewer, "approved", binding)
            typed = {**native, "state": initial, "receipt_revision": "a" * 64}

            # Commit from a second connection after review and before the
            # original caller takes its lock. There is no route preflight
            # that could refuse before the database's own locked check.
            first = competitor.decide_approval_audited(approval_id, "approved", decided_by="user:first-reviewer")
            assert first is not None and first.final_status is None
            with pytest.raises(ChannelApprovalRefused) as refused:
                world.decide_approval_audited(approval_id, "approved", decided_by=reviewer, reviewed_card=typed)
            assert refused.value.reason == "stale_card"
            assert world.get_approval_audit_event(typed["event_id"]) is None
            assert [event.event_id for event in world.pending_approval_audit_events(approval_id=approval_id)] == [
                first.event_id,
            ]

            second = world.decide_approval_audited(approval_id, "approved", decided_by=reviewer, reviewed_card=native)
            assert second is not None and second.final_status == "approved"
            assert world.get_approval(approval_id).status == "pending"
            assert competitor.decide_approval_audited(approval_id, "denied", decided_by="user:third-reviewer") is None
            # Exact replay does not create a new vote, and accepting the final
            # vote's receipt does not bypass the first pending audit.
            assert competitor.decide_approval_audited(approval_id, "approved", decided_by=reviewer) == second
            assert {event.event_id for event in world.pending_approval_audit_events(approval_id=approval_id)} == {
                first.event_id, second.event_id,
            }
            assert competitor.mark_approval_audit_delivered(second.event_id)
            assert world.get_approval(approval_id).status == "pending"
            assert competitor.mark_approval_audit_delivered(first.event_id)
            final = world.approval_state(approval_id)
            assert final["status"] == "approved" and final["audit_pending_count"] == 0
            assert final["approved_count"] == 2
    finally:
        paths.reset_tenant(tenant)
