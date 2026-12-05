"""The approvals queue: a person approves or rejects what an agent has parked."""
from __future__ import annotations

import json
import time

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def app(tmp_path, monkeypatch):
    from maverick import world_model

    monkeypatch.setattr(world_model, "DEFAULT_DB", tmp_path / "world.db")
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "1")
    monkeypatch.delenv("MAVERICK_DASHBOARD_TOKEN", raising=False)
    from maverick_dashboard.app import app

    return app


@pytest.fixture
def client(app):
    with TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://127.0.0.1"}) as c:
        yield c


@pytest.fixture
def world(app):
    from maverick_dashboard._shared import _world

    return _world()


def test_approval_queue_scans_a_repeated_display_label_once_per_render(monkeypatch):
    from types import SimpleNamespace

    from maverick.safety import secret_detector
    from maverick_dashboard.app import _approval_queue_context

    read = []

    class Pattern:
        def finditer(self, text):
            read.append(text)
            return iter(())

    monkeypatch.setattr(secret_detector, "_PATTERNS", [("test", Pattern())])
    rows = [SimpleNamespace(id=i, provenance="", action="Review", scope="Object", detail="")
            for i in range(3)]
    for _ in range(2):
        context = _approval_queue_context(rows)
        assert list(context["approval_actions"].values()) == ["Review"] * 3
    assert read.count("Review") == 2


def test_postgres_queue_opens_its_encryption_key_once_per_read(records_in_postgres, monkeypatch):
    from hashlib import sha256

    from maverick import crypto_at_rest
    from maverick.world_model_backends.postgres import PostgresWorldModel

    key = bytes(range(32))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    world = PostgresWorldModel(dsn=records_in_postgres)
    try:
        for label in ("First", "Second", "Third"):
            world.create_approval(label, scope="Object", detail="Details")

        loaded = []
        original = crypto_at_rest._load_existing_key

        def tracked():
            loaded.append(1)
            return original()

        monkeypatch.setattr(crypto_at_rest, "_load_existing_key", tracked)
        for _ in range(2):
            rows = world.pending_approvals()
            assert [(row.action, row.scope, row.detail) for row in rows] == [
                (label, "Object", "Details") for label in ("First", "Second", "Third")]
        assert loaded == [1, 1]
    finally:
        world.close()


@pytest.mark.parametrize("locked_review", [False, True], ids=["exact-read", "locked-review"])
def test_postgres_exact_approval_opens_its_key_once_per_fresh_row(monkeypatch, locked_review):
    from contextlib import nullcontext
    from dataclasses import astuple
    from hashlib import sha256
    from unittest.mock import Mock, call

    from maverick import crypto_at_rest
    from maverick.approval_cards import encode_approval_detail
    from maverick.approval_vote_review import approval_review_identity
    from maverick.channel_approvals import ChannelApprovalRefused
    from maverick.world_model_backends import postgres
    from maverick.world_records import Approval

    key = bytes(range(32))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    card = _card()
    approval = Approval(id=19, action="records.update", risk="medium", scope="Synthetic target",
                        detail=encode_approval_detail(card), provenance=None, status="pending",
                        requested_at=1.0, decided_at=None, requested_by="user:owner")
    row = list(astuple(approval))
    for index, field in ((1, "action"), (3, "scope"), (4, "detail")):
        row[index] = postgres._seal(row[index], f"approvals.{field}")
        assert row[index] != getattr(approval, field)

    world = object.__new__(postgres.PostgresWorldModel)
    cursor = Mock()
    transaction = Mock(return_value=nullcontext(cursor))
    monkeypatch.setattr(world, "_tx", transaction)
    policy = Mock(wraps=crypto_at_rest.at_rest_enabled)
    load = Mock(wraps=crypto_at_rest._load_existing_key)
    monkeypatch.setattr(crypto_at_rest, "at_rest_enabled", policy)
    monkeypatch.setattr(crypto_at_rest, "_load_existing_key", load)

    review = {"actor": "user:reviewer", "approval_id": approval.id, "status": "approved",
              "event_id": "reviewed-event", "identity": approval_review_identity(approval),
              "content_owner": approval.requested_by, "binding": card["binding_sha256"]}

    def check_review(values):
        cursor.fetchone.side_effect = [tuple(row), (0,)]
        cursor.fetchall.return_value = []
        world._require_locked_approval_review(cursor, approval.id, "approved", review["actor"],
                                             review["event_id"], values)

    for _ in range(2):
        if locked_review:
            check_review(review)
        else:
            cursor.fetchone.return_value = (*row, False)
            assert world.get_approval(approval.id, strict_tenant=True) == approval
    assert (policy.call_count, load.call_count) == (2, 2)

    if locked_review:
        with pytest.raises(ChannelApprovalRefused) as refused:
            check_review({**review, "binding": "0" * 64})
        assert refused.value.reason == "stale_card"
    else:
        assert transaction.call_args_list == [call(), call()]


@pytest.mark.parametrize("pool_size", ["0", "1"], ids=["unpooled", "one-connection-pool"])
def test_postgres_exact_approval_observes_late_migration_with_its_scoped_read(
    records_in_postgres, monkeypatch, pool_size,
):
    from hashlib import sha256

    import psycopg

    from maverick import paths, world_model
    from maverick.encryption_migrate import postgres_migration_scope
    from maverick.world_model_backends.postgres import PostgresWorldModel

    key = bytes(range(32))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "0")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    monkeypatch.setenv("MAVERICK_PG_POOL_SIZE", pool_size)
    monkeypatch.setenv("MAVERICK_PG_RLS", "0")
    monkeypatch.setattr(world_model, "_POSTGRES_STORE_POSTURES", {})
    monkeypatch.setattr(world_model, "_MIGRATED_STORES", set())
    monkeypatch.setattr(world_model, "_LEGACY_STORES", set())

    with PostgresWorldModel(dsn=records_in_postgres) as world:
        other = paths.set_tenant("exact-approval-other")
        try:
            foreign = world.create_approval("Other workspace action", detail="Other workspace detail")
        finally:
            paths.reset_tenant(other)

        tenant = paths.set_tenant("exact-approval-main")
        try:
            approval_id = world.create_approval("Encrypted action", scope="Encrypted target", detail="Encrypted detail")
            sql_tenant = paths.current_tenant_strict()
            with psycopg.connect(records_in_postgres) as independent:
                sealed, = independent.execute(
                    "SELECT action FROM approvals WHERE id = %s AND tenant_id = %s",
                    (approval_id, sql_tenant),
                ).fetchone()
                assert sealed != "Encrypted action"
                independent.execute(
                    "UPDATE approvals SET detail = %s WHERE id = %s AND tenant_id = %s",
                    ("Synthetic pre-migration detail", approval_id, sql_tenant),
                )

            notes = []
            original_note = world._note_encryption_posture

            def note(cursor):
                notes.append(1)
                original_note(cursor)

            monkeypatch.setattr(world, "_note_encryption_posture", note)
            old = world.get_approval(approval_id, strict_tenant=True)
            assert (old.action, old.scope, old.detail) == (
                "Encrypted action", "Encrypted target", "Synthetic pre-migration detail",
            )
            assert world.get_approval(max(approval_id, foreign) + 1, strict_tenant=True) is None
            assert not world_model.auto_strict_at_rest()
            assert notes == []

            with psycopg.connect(records_in_postgres) as independent:
                independent.execute(
                    "INSERT INTO encryption_migrations (scope, tenant_id, migrated_at) VALUES (%s, %s, %s)",
                    (postgres_migration_scope(sql_tenant), sql_tenant, time.time()),
                )

            assert world.get_approval(foreign, strict_tenant=True) is None
            assert world_model.auto_strict_at_rest()
            # A pre-migration read may publish its result after a newer read.
            posture = world._encryption_posture_key()
            assert posture is not None
            world._remember_encryption_posture(posture, False)
            current = world.get_approval(approval_id, strict_tenant=True)
            assert (current.action, current.scope, current.detail) == (
                old.action, old.scope, world_model._UNSEALED_WITHHELD,
            )
            assert notes == []
            with world._tx():
                assert world.get_approval(approval_id, strict_tenant=True) == current
                assert notes == [1]
        finally:
            paths.reset_tenant(tenant)


def test_postgres_approval_state_reads_one_scoped_snapshot(request, monkeypatch):
    from hashlib import sha256

    from maverick import paths
    from maverick.world_model import _UNSEALED_WITHHELD
    from maverick.world_model_backends.postgres import PostgresWorldModel

    key = bytes(range(32))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_STRICT", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", key.hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY_DIGEST", "sha256:" + sha256(key).hexdigest())
    monkeypatch.setenv("MAVERICK_PG_RLS", "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "0")
    monkeypatch.delenv("MAVERICK_TENANT", raising=False)

    with PostgresWorldModel(dsn=request.getfixturevalue("records_in_postgres")) as world:
        original = world._tx
        checkouts = []

        def counted(*args, **kwargs):
            checkouts.append(1)
            return original(*args, **kwargs)

        def state(approval_id):
            before = len(checkouts)
            result = world.approval_state(approval_id)
            assert len(checkouts) - before == 1
            return result

        monkeypatch.setattr(world, "_tx", counted)
        root = paths.set_tenant(None)
        try:
            legacy = world.create_approval("Legacy", detail="Unbound request")
            world.decide_approval_audited(legacy, "denied", decided_by="user:reviewer")
            assert state(legacy)["audit_pending_count"] == 1

            tenant = paths.set_tenant("approval-state-workspace")
            try:
                assert state(legacy)["audit_pending_count"] == 0
                monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "1")
                assert state(legacy) is None
                approval = world.create_approval("Update", scope="Synthetic target", detail="Review",
                                                 approvals_required=2, requested_by="user:owner")
                first = world.decide_approval_audited(approval, "approved", decided_by="user:bob")
                assert state(approval) == {
                    "status": "pending", "approvals_required": 2, "approved_count": 1,
                    "approvers": ["user:bob"], "requested_by": "user:owner",
                    "audit_pending_count": 1, "effective": False,
                }
                second = world.decide_approval_audited(approval, "approved", decided_by="user:alice")
                assert world.mark_approval_audit_delivered(second.event_id)
                assert state(approval)["effective"] is False
                assert world.mark_approval_audit_delivered(first.event_id)
                final = state(approval)
                assert final["status"] == "approved"
                assert final["approvers"] == ["user:bob", "user:alice"]
                assert final["approved_count"] == 2 and final["audit_pending_count"] == 0

                with world._tx() as cursor:
                    cursor.execute("UPDATE approvals SET detail = detail || '!' WHERE id = %s", (approval,))
                details = []
                decode = world._decode_approval_rows

                def observed(rows):
                    decoded = decode(rows)
                    details.extend(row.detail for row in decoded)
                    return decoded

                monkeypatch.setattr(world, "_decode_approval_rows", observed)
                assert state(approval) == final
                assert details == [_UNSEALED_WITHHELD]
            finally:
                paths.reset_tenant(tenant)

            other = paths.set_tenant("other-approval-state-workspace")
            try:
                assert state(approval) is None
            finally:
                paths.reset_tenant(other)
        finally:
            paths.reset_tenant(root)


@pytest.mark.parametrize("rls", [False, True], ids=["scoped-query", "row-security"])
def test_postgres_channel_decision_summary_is_exact_and_does_not_open_content(records_in_postgres, monkeypatch, rls):
    from maverick import paths
    from maverick.world_model_backends import postgres
    from tools.load_check import test_database as limited_database

    monkeypatch.setenv("MAVERICK_PG_RLS", "1" if rls else "0")
    monkeypatch.setenv("MAVERICK_STRICT_TENANT_ISOLATION", "0")
    tenant = paths.set_tenant("summary-workspace")
    try:
        with limited_database(records_in_postgres) as (_, _, dsn), postgres.PostgresWorldModel(dsn=dsn) as world:
            with world._tx() as cur:
                cur.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user")
                assert cur.fetchone() == (False, False)
            assert world._rls is rls
            single = world.create_approval("One reviewer", detail="Details are not part of the receipt")
            vote = world.decide_approval_audited(single, "approved", decided_by="user:reviewer")
            quorum = world.create_approval("Two reviewers", approvals_required=2)
            with world._tx() as cur:
                cur.executemany(
                    "INSERT INTO approval_signoffs (approval_id, approver, decision, decided_at) VALUES (%s, %s, %s, %s)",
                    [(quorum, "user:reviewer", "approved", 10), (quorum, "USER:REVIEWER", "approved", 11),
                     (quorum, "user:denier", "denied", 12)],
                )

            def summary(approval_id):
                with monkeypatch.context() as no_content:
                    no_content.setattr(world, "_decode_approval_rows", lambda *_: pytest.fail("opened full approval"))
                    no_content.setattr(postgres, "_unseal", lambda *_, **__: pytest.fail("opened sealed fields"))
                    no_content.setattr(world, "_note_encryption_posture", lambda *_: pytest.fail("read encryption marker"))
                    return world.approval_decision_summary(approval_id)

            assert summary(single) == {"status": "pending", "approvals_required": 1, "approved_count": 0}
            assert world.mark_approval_audit_delivered(vote.event_id)
            assert summary(single) == {"status": "approved", "approvals_required": 1, "approved_count": 1}
            assert summary(quorum) == {"status": "pending", "approvals_required": 2, "approved_count": 1}
            assert summary(max(single, quorum) + 1) is None

            other = paths.set_tenant("unrelated-summary-workspace")
            try:
                assert summary(single) is None
            finally:
                paths.reset_tenant(other)
            if not rls:
                unbound = paths.set_tenant(None)
                try:
                    legacy = world.create_approval("Unbound approval")
                    assert summary(legacy) == {"status": "pending", "approvals_required": 1, "approved_count": 0}
                finally:
                    paths.reset_tenant(unbound)
                assert world.approval_state(legacy) is not None
                assert summary(legacy) is None
    finally:
        paths.reset_tenant(tenant)


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_screening_backlog_reads_pending_approvals_together(backend, request, monkeypatch, tmp_path):
    from maverick import external_agents, paths
    from maverick.approval_cards import encode_operation_approval_detail
    from maverick.world_model import WorldModel

    if backend == "postgres":
        from maverick.world_model_backends.postgres import PostgresWorldModel

        world = PostgresWorldModel(dsn=request.getfixturevalue("records_in_postgres"))
        query_context = "_tx"
    else:
        world = WorldModel(tmp_path / "approval-window.db")
        query_context = "_read_all"

    def add(owner, value):
        return world.create_approval(
            "external:helpdesk:send_contract", risk="high", detail=value,
            requested_by=owner, provenance="external_agents",
        )

    with world:
        pin = paths.set_tenant("approval-workspace")
        try:
            detail = encode_operation_approval_detail(
                action="external:helpdesk:send_contract", summary="Review the request",
                target_label="Synthetic record", target={}, parameters={},
                actor="agent:helpdesk", role="external_agent_operator",
                parameter_summary=["Read a synthetic record"],
                known_effects=["Read one record"], unresolved_assumptions=["None declared"],
                before="Waiting", after="Decided", irreversible=False,
            )
            add("agent:helpdesk", detail)
            add("agent:someone-else", detail)
            add("agent:helpdesk", "Legacy plain detail")
            if backend == "postgres":
                other_workspace = paths.set_tenant("another-workspace")
                try:
                    add("agent:helpdesk", detail)
                finally:
                    paths.reset_tenant(other_workspace)
            queries = []
            original = getattr(world, query_context)

            def count(*args, **kwargs):
                queries.append(1)
                return original(*args, **kwargs)

            monkeypatch.setattr(world, query_context, count)
            monkeypatch.setattr(world, "get_approval", lambda *a, **kw: pytest.fail("per-card read"))
            assert external_agents._live_screening_approvals(world, "helpdesk", window=1800) == 1
            assert len(queries) == 1
            monkeypatch.setattr(external_agents, "_SCREEN_BACKLOG_SCAN", 1)
            assert external_agents._live_screening_approvals(world, "helpdesk", window=1800) is None
        finally:
            paths.reset_tenant(pin)


@pytest.fixture
def agent(app, client):
    """An enrolled outside agent's own view: a client that carries only its access key."""
    enrolled = client.post("/api/v1/external-agents", json={
        "id": "helpdesk", "platform": "copilot", "owner": "ops@example.com", "max_risk": "high"})
    assert enrolled.status_code == 201, enrolled.text
    minted = client.post("/api/v1/external-agents/helpdesk/credentials", json={"surface": "rest"})
    assert minted.status_code == 200, minted.text
    return TestClient(app, base_url="http://127.0.0.1",
                      headers={"Authorization": f"Bearer {minted.json()['token']}"})


def _park(agent, tool="send_contract"):
    parked = agent.post("/api/v1/external/screen", json={"tool": tool, "risk": "high"}).json()
    assert parked["requires_approval"] is True, parked
    return parked


def _poll(agent, parked):
    return agent.get(f"/api/v1/external/approvals/{parked['approval_id']}",
                     params={"binding_sha256": parked["approval_binding_sha256"]}).json()


def _card(**fields):
    from maverick.approval_cards import build_approval_card

    values = dict(
        action="records.update", summary="Approve the reviewed customer change",
        target_label="<script>target</script>",
        target={"page": "https://customer.example/settings", "selector": "#save"},
        parameters={"note": "never-render-this"}, parameter_summary=["Save the reviewed setting once"],
        actor="user:alice", workspace="tenant-a", role="operator",
        authority_versions={"role_revision": "role-v1"}, input_versions={"page_revision": "page-v1"},
        credential_versions={"session_sha256": "a" * 64}, budget={"currency": "USD", "maximum": 0.25},
        expires_at=time.time() + 300, known_effects=["Changes the reviewed customer setting."],
        unresolved_assumptions=["The page may send a notification."],
        before="The setting is unchanged.", after="The reviewed setting is saved.", irreversible=True)
    values.update(fields)
    return build_approval_card(**values)


# --- an outside agent's parked action, end to end ----------------------------

def test_a_parked_action_waits_in_the_queue_and_goes_ahead_once_a_person_approves(client, agent):
    parked = _park(agent)
    assert _poll(agent, parked)["status"] == "pending"
    listed = client.get("/api/v1/approvals").json()
    (row,) = listed["approvals"]
    assert row["id"] == parked["approval_id"] and listed["private_count"] == 0
    assert client.get("/api/v1/approvals/waiting-count").json() == {"waiting": 1}

    page = client.get("/approvals")
    assert page.status_code == 200 and page.headers["cache-control"] == "private, no-store"
    assert f'id="approval-{row["id"]}"' in page.text and "Outside agent" in page.text
    assert "1 waiting" in page.text

    binding = {"X-Second-Shift-Approval-Binding": parked["approval_binding_sha256"]}
    approved = client.post(f"/api/v1/approvals/{row['id']}/approve", json={"acknowledged": True}, headers=binding)
    assert approved.status_code == 204, approved.text
    assert approved.headers["X-Second-Shift-Approval-State"] == "approved"
    assert _poll(agent, parked)["status"] == "approved"
    assert client.get("/api/v1/approvals").json()["approvals"] == []
    assert client.get("/api/v1/approvals/waiting-count").json() == {"waiting": 0}


def test_a_rejected_action_does_not_go_ahead(client, agent):
    parked = _park(agent)
    rejected = client.post(f"/api/v1/approvals/{parked['approval_id']}/deny", json={"reason": "Not this quarter"})
    assert rejected.status_code == 204, rejected.text
    assert rejected.headers["X-Second-Shift-Approval-State"] == "denied"
    assert _poll(agent, parked)["status"] == "denied"


@pytest.mark.parametrize("reason", [42, ["not text"], "x" * 2001, "bad\x00text", "bad\ud800text"])
def test_rejection_reason_rejects_unusable_input_without_recording_a_vote(client, agent, world, reason):
    parked = _park(agent)
    approval_id = parked["approval_id"]
    rejected = client.post(f"/api/v1/approvals/{approval_id}/deny",
                           content=json.dumps({"reason": reason}), headers={"Content-Type": "application/json"})
    assert rejected.status_code == 400
    assert rejected.json() == {"detail": "Enter a rejection reason of up to 2,000 characters."}
    assert world.pending_approval_audit_events(approval_id=approval_id) == []
    assert _poll(agent, parked)["status"] == "pending"


def test_native_rejection_keeps_first_redacted_reason_through_pending_audit(client, agent, world, monkeypatch):
    from maverick import audit

    parked = _park(agent)
    approval_id = parked["approval_id"]
    secret = "sk-ant-" + "a" * 40  # pragma: allowlist secret
    attempts = []

    def record(kind, **payload):
        if payload.get("approval_id") == approval_id:
            attempts.append((kind, payload))
            return len(attempts) > 1
        return True

    monkeypatch.setattr(audit, "record", record)
    url = f"/api/v1/approvals/{approval_id}/deny"
    first = client.post(url, json={"reason": f"  Révision\nreportée <b>à revoir</b> 👩‍💻. {secret}  "})
    assert first.status_code == 202
    decision_id = first.headers["X-Second-Shift-Decision-Id"]
    original = world.get_approval_audit_event(decision_id).rejection_reason
    assert original.startswith("Révision reportée <b>à revoir</b> 👩‍💻. [REDACTED:") and secret not in original
    assert original not in first.text
    assert _poll(agent, parked)["status"] == "pending"

    retry = client.post(url, json={"reason": "Text entered during retry"})
    assert retry.status_code == 204
    assert retry.headers["X-Second-Shift-Decision-Id"] == decision_id
    assert world.get_approval_audit_event(decision_id).rejection_reason == original
    assert [kind for kind, _payload in attempts] == [audit.EventKind.APPROVAL_DECISION] * 2
    assert [payload["reason"] for _kind, payload in attempts] == [original, original]
    state = _poll(agent, parked)
    assert state["status"] == "denied" and original not in str(state)


def test_rejection_reason_failure_reports_no_vote_or_private_text(client, agent, world, monkeypatch, caplog):
    from maverick.safety import secret_detector

    parked = _park(agent)
    approval_id = parked["approval_id"]
    private_text = "private rejection reason"

    def unavailable(text):
        raise RuntimeError(text)

    with monkeypatch.context() as patch:
        patch.setattr(secret_detector, "redact", unavailable)
        rejected = client.post(f"/api/v1/approvals/{approval_id}/deny", json={"reason": private_text})
    assert rejected.status_code == 503
    assert private_text not in rejected.text + caplog.text
    assert world.pending_approval_audit_events(approval_id=approval_id) == []
    assert _poll(agent, parked)["status"] == "pending"


def test_rejection_reason_key_failure_reports_no_vote_or_private_text(client, agent, world, monkeypatch, caplog):
    from maverick.crypto_at_rest import EncryptionUnavailable

    parked = _park(agent)
    approval_id = parked["approval_id"]
    private_text = "private rejection reason"

    def unavailable(*_args, **options):
        assert options["rejection_reason"] == private_text
        raise EncryptionUnavailable("private key diagnostic")

    monkeypatch.setattr(type(world), "decide_approval_audited", unavailable)
    rejected = client.post(f"/api/v1/approvals/{approval_id}/deny", json={"reason": private_text})
    assert rejected.status_code == 503
    assert rejected.json() == {"detail": "The decision could not be saved. Try again."}
    assert "private" not in rejected.text
    assert "private key diagnostic" not in caplog.text
    assert world.pending_approval_audit_events(approval_id=approval_id) == []
    assert _poll(agent, parked)["status"] == "pending"


def test_a_high_risk_approval_needs_the_person_to_acknowledge_it(client, agent):
    parked = _park(agent)
    binding = {"X-Second-Shift-Approval-Binding": parked["approval_binding_sha256"]}
    bare = client.post(f"/api/v1/approvals/{parked['approval_id']}/approve", json={}, headers=binding)
    assert bare.status_code in (400, 409, 422), bare.text
    assert _poll(agent, parked)["status"] == "pending"


def test_an_approval_must_name_the_exact_request_the_person_saw(client, agent):
    parked = _park(agent)
    address = f"/api/v1/approvals/{parked['approval_id']}/approve"
    missing = client.post(address, json={"acknowledged": True})
    assert missing.status_code == 409
    stale = client.post(address, json={"acknowledged": True}, headers={"X-Second-Shift-Approval-Binding": "b" * 64})
    assert stale.status_code == 409
    assert _poll(agent, parked)["status"] == "pending"


def test_a_decision_from_another_site_is_refused(app, client, agent):
    parked = _park(agent)
    elsewhere = TestClient(app, base_url="http://127.0.0.1", headers={"Origin": "http://elsewhere.example"})
    assert elsewhere.post(f"/api/v1/approvals/{parked['approval_id']}/deny", json={}).status_code == 403
    assert _poll(agent, parked)["status"] == "pending"


def test_the_agent_cannot_decide_its_own_request(agent):
    parked = _park(agent)
    assert agent.post(f"/api/v1/approvals/{parked['approval_id']}/approve",
                      json={"acknowledged": True}).status_code in (401, 403)
    assert _poll(agent, parked)["status"] == "pending"


# --- what the person deciding is shown ----------------------------------------

def _park_with(agent, detail):
    parked = agent.post("/api/v1/external/screen", json={"tool": "refund_guest", "risk": "high", "detail": detail}).json()
    assert parked["requires_approval"] is True, parked
    return parked


def test_the_person_deciding_sees_what_the_agent_said_it_would_do(client, agent):
    _park_with(agent, "Refund 450 USD to reservation 81234 <b>now</b>")
    page = client.get("/approvals").text
    assert "The agent says: Refund 450 USD to reservation 81234 &lt;b&gt;now&lt;/b&gt;" in page
    assert "<b>now</b>" not in page
    assert ">Refund guest</h2>" in page and 'href="/external-agents/helpdesk"' in page


def test_a_long_description_is_shortened_and_a_secret_in_it_is_removed(client, agent):
    secret = "sk-ant-" + "a" * 40  # pragma: allowlist secret
    _park_with(agent, f"Use key {secret} to refund. " + "word " * 300)
    page = client.get("/approvals").text
    assert secret not in page
    assert "(shortened)" in page and page.count("word ") < 120


def test_the_description_can_be_kept_out_of_the_request(client, agent, tmp_path, monkeypatch):
    from maverick import config

    settings = tmp_path / "config.toml"
    settings.write_text("[external_agents]\nshow_request_detail = false\n", encoding="utf-8")
    monkeypatch.setenv("MAVERICK_CONFIG", str(settings))
    config.reset_config_cache()
    try:
        _park_with(agent, "Refund 450 USD to reservation 81234")
        page = client.get("/approvals").text
        assert "Refund guest" in page and "81234" not in page and "The agent says" not in page
    finally:
        monkeypatch.delenv("MAVERICK_CONFIG")
        config.reset_config_cache()


def test_changing_the_description_makes_it_a_different_request(agent):
    first = _park_with(agent, "Refund 450 USD to reservation 81234")
    second = _park_with(agent, "Refund 9000 USD to reservation 81234")
    assert first["approval_binding_sha256"] != second["approval_binding_sha256"]


# --- the page ----------------------------------------------------------------

def test_an_empty_queue_says_nothing_is_waiting(client):
    page = client.get("/approvals").text
    assert "Nothing is waiting" in page and "0 waiting" in page
    assert "data-ap-decide" not in page.split("<script")[0]


def test_text_from_an_agent_is_shown_as_text_never_as_markup(client, world):
    world.create_approval("<img src=x onerror=alert(1)>", risk="high", scope="<b>scope</b>",
                          detail="<script>alert(2)</script>")
    page = client.get("/approvals").text
    for raw in ("<img src=x", "<b>scope</b>", "<script>alert(2)</script>"):
        assert raw not in page
    assert "&lt;b&gt;scope&lt;/b&gt;" in page and "&lt;script&gt;alert(2)&lt;/script&gt;" in page


def test_a_reviewed_request_shows_its_summary_and_target_but_not_its_parameters(client, world):
    from maverick.approval_cards import encode_approval_detail

    card = _card()
    approval_id = world.create_approval("records.update", risk="high", scope="#save", detail=encode_approval_detail(card))
    page = client.get("/approvals").text
    assert "Approve the reviewed customer change" in page
    assert "&lt;script&gt;target&lt;/script&gt;" in page and "<script>target</script>" not in page
    assert "never-render-this" not in page
    assert "cannot be reversed" in page
    assert f'data-binding="{card["binding_sha256"]}"' in page
    address = f"/api/v1/approvals/{approval_id}/approve"
    assert client.post(address, json={"acknowledged": True}).status_code == 409
    current = client.post(address, json={"acknowledged": True},
                          headers={"X-Second-Shift-Approval-Binding": card["binding_sha256"]})
    assert current.status_code == 204, current.text
    assert world.get_approval(approval_id).status == "approved"


def test_an_expired_request_cannot_be_approved_from_the_page(client, world):
    from maverick.approval_cards import encode_approval_detail

    card = _card(expires_at=time.time() + 1)
    approval_id = world.create_approval("records.update", risk="high", scope="#save", detail=encode_approval_detail(card))
    time.sleep(1.1)
    page = client.get("/approvals").text
    assert "Expired" in page and "can no longer be approved" in page
    refused = client.post(f"/api/v1/approvals/{approval_id}/approve", json={"acknowledged": True},
                          headers={"X-Second-Shift-Approval-Binding": card["binding_sha256"]})
    assert refused.status_code == 409
    assert world.get_approval(approval_id).status == "pending"


def test_the_navigation_offers_approvals(client):
    assert 'href="/approvals"' in client.get("/external-agents").text


def test_calls_the_queue_does_not_offer_are_not_served(client, world):
    approval_id = world.create_approval("records.update", risk="low", scope="x", detail="y")
    for action in ("undo", "revise", "claim", "release"):
        assert client.post(f"/api/v1/approvals/{approval_id}/{action}", json={}).status_code in (404, 405)


def test_pending_progress_does_not_load_each_approval_again(client, world, monkeypatch):
    for index in range(4):
        world.create_approval(f"external:helpdesk:work_{index}", risk="medium",
                              provenance="external_agents", requested_by="agent:helpdesk")
    original = world.approval_state
    reads = []

    def counted(approval_id):
        reads.append(approval_id)
        return original(approval_id)

    monkeypatch.setattr(world, "approval_state", counted)
    result = client.get("/approvals")
    assert result.status_code == 200
    assert result.text.count("One approval is needed.") == 4
    assert not reads
