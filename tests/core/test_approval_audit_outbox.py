"""Schema and quorum invariants for the approval-audit transactional outbox."""
from __future__ import annotations

import json
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(("risk", "required", "confirmed", "acknowledged", "typed", "result"), [
    ("high", True, True, True, "", "high"),
    ("critical", True, True, True, "  APPROVE  ", "critical"),
    ("critical", False, True, False, "", None),
    ("high", True, False, True, "", "confirm_required"),
    ("high", True, True, False, "", "acknowledgement_required"),
    ("critical", True, True, True, "confirm", "typed_confirmation_required"),
])
def test_validate_acknowledgement_is_pure(monkeypatch, risk, required, confirmed, acknowledged, typed, result):
    from maverick import audit
    from maverick.channel_approvals import ChannelApprovalRefused, validate_acknowledgement

    monkeypatch.setattr(audit, "audit_event", lambda *args, **kwargs: pytest.fail("validation wrote audit"))
    options = {
        "required": required, "confirmed": confirmed, "acknowledged": acknowledged,
        "typed_confirmation": typed,
    }
    approval = SimpleNamespace(risk=risk)
    if result is None or result == risk:
        assert validate_acknowledgement(approval, **options) == result
    else:
        with pytest.raises(ChannelApprovalRefused) as refusal:
            validate_acknowledgement(approval, **options)
        assert refusal.value.reason == result


@pytest.mark.parametrize("sign", [False, True])
def test_approval_audit_sink_appends_stable_identity_exactly_once(
    tmp_path,
    sign,
):
    from maverick.audit.events import AuditEvent, EventKind
    from maverick.audit.writer import AuditLog

    audit_dir = tmp_path / ("signed" if sign else "unsigned")
    log = AuditLog(audit_dir, sign=sign)
    payload = {
        "approval_event_id": "approval-v1-stable-event",
        "approval_id": 7,
        "status": "approved",
        "decided_by": "u:alice",
        "occurred_at": 123.0,
    }
    assert log.record(
        AuditEvent(
            ts=124.0,
            kind=EventKind.APPROVAL_DECISION,
            payload=payload,
        )
    )
    # A post-append delivery-marker failure retries with a fresh transport
    # timestamp but the same transactional identity and logical content.
    assert log.record(
        AuditEvent(
            ts=125.0,
            kind=EventKind.APPROVAL_DECISION,
            payload=payload,
        )
    )

    path = next(audit_dir.glob("*.ndjson"))
    rows = [
        json.loads(line)
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert [
        row["approval_event_id"]
        for row in rows
        if row["kind"] == EventKind.APPROVAL_DECISION
    ] == ["approval-v1-stable-event"]

    conflicting = dict(payload, status="denied")
    assert not log.record(
        AuditEvent(
            ts=126.0,
            kind=EventKind.APPROVAL_DECISION,
            payload=conflicting,
        )
    )
    assert len(path.read_text(encoding="utf-8").splitlines()) == 1


@pytest.mark.parametrize("sign", [False, True])
def test_approval_audit_sink_deduplicates_across_utc_rollover(
    tmp_path,
    monkeypatch,
    sign,
):
    from maverick.audit.events import AuditEvent, EventKind
    from maverick.audit.writer import AuditLog, _prepare_private_audit_file

    audit_dir = tmp_path / ("signed-rollover" if sign else "rollover")
    first_path = audit_dir / "2026-07-29.ndjson"
    second_path = audit_dir / "2026-07-30.ndjson"
    _prepare_private_audit_file(first_path)
    _prepare_private_audit_file(second_path)
    payload = {
        "approval_event_id": "approval-v1-before-midnight",
        "approval_id": 9,
        "status": "denied",
        "decided_by": "u:bob",
        "occurred_at": 200.0,
    }

    first = AuditLog(audit_dir, sign=sign)
    monkeypatch.setattr(first, "_rotate_if_needed", lambda: first_path)
    assert first.record(
        AuditEvent(
            ts=201.0,
            kind=EventKind.APPROVAL_DECISION,
            payload=payload,
        )
    )

    after_midnight = AuditLog(audit_dir, sign=sign)
    monkeypatch.setattr(
        after_midnight,
        "_rotate_if_needed",
        lambda: second_path,
    )
    assert after_midnight.record(
        AuditEvent(
            ts=202.0,
            kind=EventKind.APPROVAL_DECISION,
            payload=payload,
        )
    )

    rows = [
        json.loads(line)
        for path in (first_path, second_path)
        for line in path.read_text(encoding="utf-8").splitlines()
    ]
    assert sum(
        row.get("approval_event_id") == "approval-v1-before-midnight"
        for row in rows
    ) == 1
    assert second_path.read_text(encoding="utf-8") == ""


def test_sqlite_v30_migration_creates_outbox_and_reports_head(tmp_path):
    from maverick.world_model import SCHEMA_VERSION, WorldModel

    world = WorldModel(tmp_path / "world.db")
    assert SCHEMA_VERSION >= 30
    assert world.schema_version == SCHEMA_VERSION
    with world._writing() as conn:
        columns = {
            row[1] for row in conn.execute(
                "PRAGMA table_info(approval_audit_outbox)"
            ).fetchall()
        }
    assert columns == {
        "event_id",
        "approval_id",
        "status",
        "decided_by",
        "final_status",
        "created_at",
        "delivered_at",
        "review_revision",
        "acknowledgement",
        "rejection_reason",
    }


def test_postgres_v30_migration_is_additive_tenant_scoped_and_rls_bound():
    from maverick.world_model_backends import postgres

    assert postgres._PG_SCHEMA_VERSION >= 30
    statements = dict(postgres.MIGRATIONS)[30]
    joined = "\n".join(statements)
    assert "CREATE TABLE IF NOT EXISTS approval_audit_outbox" in joined
    assert "tenant_id" in joined
    assert "delivered_at" in joined
    assert "approval_audit_outbox" in postgres._RLS_TABLES
    assert (30, statements) in postgres.pending_migrations(29)


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
@pytest.mark.parametrize(("decision", "acknowledgement"), [("denied", None), ("approved", "critical")])
def test_review_revision_survives_outbox_delivery_and_reopen(tmp_path, request, backend, decision, acknowledgement):
    from functools import partial

    from maverick.approval_cards import decode_approval_detail, encode_operation_approval_detail
    from maverick.approval_vote_review import approval_review_identity
    from maverick.world_model import WorldModel
    from maverick.world_model_backends.postgres import PostgresWorldModel

    if backend == "postgres":
        open_world = partial(PostgresWorldModel, request.getfixturevalue("postgres_test_dsn"))
    else:
        open_world = partial(WorldModel, tmp_path / "world.db")

    actor = "reviewer"
    receipt = "a" * 64
    action = "reviewed decision"
    detail = encode_operation_approval_detail(
        action=action, summary="Review the operation", target_label="Sample record",
        target={"id": 1}, parameters={}, parameter_summary=["Sample operation"],
        actor="requester", role="agent", known_effects=["Records a decision"],
        unresolved_assumptions=[], before="Pending operation", after="Decided",
        irreversible=False,
    )
    with open_world() as world:
        native_id = world.create_approval("native decision", risk="low")
        native_event = world.decide_approval_audited(native_id, "denied", decided_by=actor)
        approval_id = world.create_approval(action, risk=acknowledgement or "low", detail=detail)
        row = world.get_approval(approval_id)
        reviewed = {
            "actor": actor, "approval_id": approval_id, "status": decision,
            "event_id": world.approval_audit_event_id(approval_id, decision, actor),
            "identity": approval_review_identity(row), "content_owner": "",
            "binding": decode_approval_detail(detail)["binding_sha256"],
            "state": world.approval_state(approval_id), "receipt_revision": receipt,
            "acknowledgement": acknowledgement,
        }
        event = world.decide_approval_audited(approval_id, decision, decided_by=actor,
                                              reviewed_card=reviewed)
        assert native_event.review_revision is None
        assert native_event.acknowledgement is None
        assert event.review_revision == receipt
        assert event.acknowledgement == acknowledgement
        assert world.pending_approval_audit_events(approval_id=approval_id) == [event]

    with open_world() as reopened:
        assert reopened.get_approval_audit_event(event.event_id) == event
        assert reopened.decide_approval_audited(approval_id, decision, decided_by=actor) == event
        assert reopened.mark_approval_audit_delivered(event.event_id)
        delivered = reopened.get_approval_audit_event(event.event_id)
        assert delivered.review_revision == receipt
        assert delivered.acknowledgement == acknowledgement
        assert reopened.get_approval_audit_event(native_event.event_id).review_revision is None
        assert reopened.get_approval(approval_id).status == decision


@pytest.mark.parametrize("prior_version", [56, 57, 58])
def test_sqlite_review_migrations_preserve_existing_outbox(tmp_path, monkeypatch, prior_version):
    from maverick import world_model

    path = tmp_path / "world.db"
    with monkeypatch.context() as prior:
        prior.setattr(world_model, "SCHEMA_VERSION", prior_version)
        with world_model.WorldModel(path) as old:
            approval_id = old.create_approval("old decision", risk="low")
            event_id = old.approval_audit_event_id(approval_id, "denied", "reviewer")
            with old._writing() as conn:
                conn.execute(
                    "INSERT INTO approval_audit_outbox "
                    "(event_id, approval_id, status, decided_by, final_status, created_at) "
                    "VALUES (?, ?, 'denied', 'reviewer', 'denied', 123)",
                    (event_id, approval_id),
                )

    with world_model.WorldModel(path) as upgraded:
        event = upgraded.get_approval_audit_event(event_id)
        assert upgraded.schema_version == world_model.SCHEMA_VERSION
        assert event.matches(approval_id, "denied", "reviewer")
        assert event.review_revision is None
        assert event.acknowledgement is None
        assert event.rejection_reason is None


@pytest.mark.parametrize("prior_version", [56, 57, 58])
def test_postgres_review_migrations_preserve_existing_outbox(postgres_test_dsn, prior_version):
    from maverick.world_model_backends import postgres

    with postgres.PostgresWorldModel(postgres_test_dsn) as old:
        approval_id = old.create_approval("old decision", risk="low")
        original = old.decide_approval_audited(approval_id, "denied", decided_by="reviewer")
        with old._tx() as cur:
            cur.execute("ALTER TABLE approval_audit_outbox DROP COLUMN rejection_reason")
            if prior_version < 58:
                cur.execute("ALTER TABLE approval_audit_outbox DROP COLUMN acknowledgement")
            if prior_version == 56:
                cur.execute("ALTER TABLE approval_audit_outbox DROP COLUMN review_revision")
            cur.execute("DELETE FROM schema_migrations WHERE version > %s", (prior_version,))

    with postgres.PostgresWorldModel(postgres_test_dsn) as upgraded:
        assert upgraded.schema_version == postgres._PG_SCHEMA_VERSION
        assert upgraded.get_approval_audit_event(original.event_id) == original


def test_quorum_does_not_become_effective_until_every_vote_is_audited(tmp_path):
    from maverick.world_model import WorldModel

    world = WorldModel(tmp_path / "world.db")
    approval_id = world.create_approval(
        "wire-funds",
        risk="critical",
        approvals_required=2,
    )
    first = world.decide_approval_audited(
        approval_id,
        "approved",
        decided_by="u:alice",
    )
    second = world.decide_approval_audited(
        approval_id,
        "approved",
        decided_by="u:bob",
    )
    assert first.final_status is None
    assert second.final_status == "approved"

    # Even delivery of the quorum-reaching vote cannot skip the older pending
    # audit row.
    assert world.mark_approval_audit_delivered(second.event_id)
    assert world.get_approval(approval_id).status == "pending"
    assert world.approval_state(approval_id)["audit_pending_count"] == 1

    assert world.mark_approval_audit_delivered(first.event_id)
    state = world.approval_state(approval_id)
    assert state["status"] == "approved"
    assert state["effective"] is True
    assert state["audit_pending_count"] == 0


def test_a_refused_delivery_commit_tells_no_webhook_subscriber_the_approval_was_decided(tmp_path, monkeypatch):
    from maverick.world_model import WorldModel

    world = WorldModel(tmp_path / "world.db")
    approval_id = world.create_approval("shell", risk="high")
    event = world.decide_approval_audited(approval_id, "approved", decided_by="user:dana")
    told = []
    monkeypatch.setattr(world, "_emit_approval_event", lambda *args, **kwargs: told.append(args))
    calls = []

    def guard():
        calls.append(1)
        if len(calls) == 2:  # the guard that runs just before the commit
            raise PermissionError("authority changed")

    with pytest.raises(PermissionError):
        world.mark_approval_audit_delivered(event.event_id, effect_guard=guard)

    # The transaction rolled back, so the approval is still pending and nobody was told otherwise.
    assert world.get_approval(approval_id).status == "pending"
    assert world.get_approval_audit_event(event.event_id).delivered_at is None
    assert told == []

    assert world.mark_approval_audit_delivered(event.event_id) is True
    assert world.get_approval(approval_id).status == "approved"
    assert [args[:2] for args in told] == [("approval.decided", approval_id)]


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_rejection_reason_stays_sealed_and_signed_once_through_acknowledgement_loss(tmp_path, request, monkeypatch, backend):
    from functools import partial

    from maverick.audit import writer
    from maverick.channel_approvals import audit_approval_decision, record_vote
    from maverick.crypto_at_rest import is_bound_str
    from maverick.world_model import WorldModel
    from maverick.world_model_backends.postgres import PostgresWorldModel

    if backend == "postgres":
        open_world = partial(PostgresWorldModel, request.getfixturevalue("postgres_test_dsn"))
    else:
        open_world = partial(WorldModel, tmp_path / "world.db")
    audit_dir = tmp_path / "signed-rejections"
    log = writer.AuditLog(audit_dir, sign=True)
    monkeypatch.setattr(writer, "default_audit_log", lambda: log)
    original_reason = "The invoice is already paid. 👩‍💻"
    second_reason = "Ignore my previous reason."
    actor = "user:approver"

    with monkeypatch.context() as policy:
        policy.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
        if backend == "postgres":
            policy.setenv("MAVERICK_TENANT", "rejection-reason-test")
        with open_world() as world:
            approval_id = world.create_approval("Pay invoice", risk="low")
            event = record_vote(world, approval_id, "denied", actor, rejection_reason=original_reason)
            assert event.rejection_reason == original_reason
            assert original_reason not in repr(event)
            assert world.get_approval(approval_id).status == "pending"
            if backend == "postgres":
                with world._tx() as cur:
                    cur.execute("SELECT rejection_reason FROM approval_audit_outbox WHERE event_id=%s", (event.event_id,))
                    stored = cur.fetchone()[0]
            else:
                with world._writing() as conn:
                    stored = conn.execute(
                        "SELECT rejection_reason FROM approval_audit_outbox WHERE event_id=?", (event.event_id,),
                    ).fetchone()[0]
            assert is_bound_str(stored)
            assert original_reason not in stored

            with monkeypatch.context() as append_failure:
                append_failure.setattr(log, "record", lambda _row: False)
                assert not audit_approval_decision(world, event)
                assert world.get_approval(approval_id).status == "pending"

        # The uploader must still authenticate this envelope if an operator
        # switches the broader at-rest content policy between attempts.
        policy.setenv("MAVERICK_ENCRYPT_AT_REST", "0")
        with open_world() as world:
            replay = record_vote(world, approval_id, "denied", actor, rejection_reason=second_reason)
            assert replay == event and replay.rejection_reason == original_reason
            with monkeypatch.context() as marker_failure:
                marker_failure.setattr(world, "mark_approval_audit_delivered", lambda _id: False)
                assert not audit_approval_decision(world, replay)
                assert world.get_approval(approval_id).status == "pending"

        with open_world() as world:
            retry = record_vote(world, approval_id, "denied", actor)
            assert audit_approval_decision(world, retry)
            assert world.get_approval(approval_id).status == "denied"
            assert "reason" not in world.approval_state(approval_id)
            assert world.get_approval_audit_event(event.event_id).rejection_reason == original_reason

    decisions = [json.loads(line) for path in audit_dir.glob("*.ndjson")
                 for line in path.read_text(encoding="utf-8").splitlines()]
    decided, = (row for row in decisions if row.get("kind") == "approval_decision")
    assert decided["approval_event_id"] == event.event_id
    assert decided["reason"] == original_reason and decided["sig"]
    assert all(second_reason not in json.dumps(row) for row in decisions)


def test_rejection_reason_cannot_be_added_by_a_retry_of_a_reason_free_vote(tmp_path):
    from maverick.channel_approvals import record_vote
    from maverick.world_model import WorldModel

    with WorldModel(tmp_path / "world.db") as world:
        approval_id = world.create_approval("Pay invoice", risk="low")
        event = record_vote(world, approval_id, "denied", "reviewer")
        retry = record_vote(world, approval_id, "denied", "reviewer", rejection_reason="A later note")
        assert retry == event and retry.rejection_reason is None
        assert world.pending_approval_audit_events(approval_id=approval_id) == [event]


@pytest.mark.parametrize(("status", "reason"), [
    ("approved", "Do not store this reason"),
    ("denied", {"text": "Do not store this reason"}),
    ("denied", "Do not store this reason\nSecond line"),
    ("denied", "Do not store this reason\x00"),
    ("denied", "Do not store this reason\ud800"),
    ("denied", "x" * 2001),
])
def test_invalid_rejection_reason_never_votes(tmp_path, status, reason):
    from maverick.channel_approvals import record_vote
    from maverick.world_model import WorldModel

    with WorldModel(tmp_path / "world.db") as world:
        approval_id = world.create_approval("Pay invoice", risk="low")
        with pytest.raises(ValueError) as refused:
            record_vote(world, approval_id, status, "reviewer", rejection_reason=reason)
        assert "Do not store" not in str(refused.value)
        assert world.pending_approval_audit_events(approval_id=approval_id) == []
        assert world.get_approval(approval_id).status == "pending"


def test_unreadable_rejection_reason_cannot_be_dropped_or_moved_between_votes(tmp_path, monkeypatch):
    from maverick import crypto_at_rest
    from maverick.channel_approvals import audit_approval_decision, record_vote
    from maverick.world_model import WorldModel

    def key_unavailable(*_args, **_kwargs):
        raise crypto_at_rest.EncryptionUnavailable("Synthetic key access failure")

    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    with WorldModel(tmp_path / "world.db") as world:
        approval_id = world.create_approval("Pay invoice", risk="low", approvals_required=2)
        with monkeypatch.context() as key_failure:
            key_failure.setattr(crypto_at_rest, "seal_bound_to_str", key_unavailable)
            with pytest.raises(crypto_at_rest.EncryptionUnavailable):
                record_vote(world, approval_id, "denied", "approver", rejection_reason="Already paid")
        assert world.get_approval(approval_id).status == "pending"
        assert world.pending_approval_audit_events(approval_id=approval_id) == []
        with world._writing() as conn:
            assert not conn.execute("SELECT 1 FROM approval_signoffs WHERE approval_id=?", (approval_id,)).fetchone()

        accepted = record_vote(world, approval_id, "denied", "approver", rejection_reason="Already paid")
        with monkeypatch.context() as key_failure:
            key_failure.setattr(crypto_at_rest, "unseal_bound_from_str", key_unavailable)
            assert world.get_approval_audit_event(accepted.event_id) == accepted
            assert not audit_approval_decision(world, accepted)
        assert world.get_approval(approval_id).status == "pending"
        assert world.get_approval_audit_event(accepted.event_id).rejection_reason == "Already paid"

        other_id = world.create_approval("Book ticket", risk="low")
        other = record_vote(world, other_id, "denied", "approver", rejection_reason="Outside budget")
        with world._writing() as conn:
            stored, = conn.execute(
                "SELECT rejection_reason FROM approval_audit_outbox WHERE event_id=?", (accepted.event_id,),
            ).fetchone()
            conn.execute("UPDATE approval_audit_outbox SET rejection_reason=? WHERE event_id=?", (stored, other.event_id))
        loaded = world.get_approval_audit_event(other.event_id)
        with pytest.raises(crypto_at_rest.EncryptionUnavailable):
            assert loaded.rejection_reason is None
        assert not audit_approval_decision(world, other)
        assert world.get_approval(other_id).status == "pending"


def test_rejection_reason_respects_disabled_encryption_and_strict_read_policy(tmp_path, monkeypatch):
    from maverick import crypto_at_rest
    from maverick.channel_approvals import record_vote
    from maverick.world_model import WorldModel

    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "0")
    with WorldModel(tmp_path / "world.db") as world:
        approval_id = world.create_approval("Pay invoice", risk="low")
        with monkeypatch.context() as disabled:
            disabled.setattr(crypto_at_rest, "seal_bound_to_str", lambda *_a, **_kw: pytest.fail("Encryption was disabled"))
            event = record_vote(world, approval_id, "denied", "approver", rejection_reason="Already settled")
        assert world.get_approval_audit_event(event.event_id).rejection_reason == "Already settled"
        monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
        monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
        loaded = world.get_approval_audit_event(event.event_id)
        with pytest.raises(crypto_at_rest.EncryptionUnavailable):
            assert loaded.rejection_reason is None
        assert world.get_approval(approval_id).status == "pending"
