"""Use a fresh, joint PostgreSQL trust and enrollment snapshot for live runs."""
from __future__ import annotations

import json
import secrets
from hashlib import sha256
from types import SimpleNamespace

import pytest

from maverick import agent_trust, audit, config, live_run_expiry, record_documents
from maverick import external_agents as xa

_AGENT = "snapshot-agent"
_GOAL = 714
_RUN = {"title": "Local synthetic live run"}
_TRUST = {"id": _AGENT, "direction": "inbound", "max_risk": "low"}
_ENROLLMENT = {"department": "Current workspace", "contained": False, "enrolled_at": 123.0}
_DIAGNOSTIC = "synthetic-private-read-diagnostic"


def _trusted(*entries):
    return json.dumps(entries)


def _enrolled(meta=None):
    return json.dumps({_AGENT: _ENROLLMENT if meta is None else meta})


def _staged():
    return _trusted({
        **_TRUST,
        agent_trust._DISCOVERY_ENROLLMENT: {
            "state": "pending",
            "enrollment_id": "a" * 32,
            "request_digest": "b" * 64,
            "actor": "user:fixture-admin",
            "metadata": {
                "platform": "foundry",
                "external_ref": "foundry:project/snapshot-agent",
                "enrollment_generation": "c" * 32,
                "description": "Synthetic reviewed enrollment",
                "tool_risks": {"lookup": "low"},
            },
        },
    })


@pytest.fixture
def authority(tmp_path, monkeypatch):
    settings = tmp_path / "config.toml"
    settings.write_text("", encoding="utf-8")
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(settings))
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "1")
    config.reset_config_cache()

    paths = agent_trust.managed_path(), xa.registry_path()
    current = SimpleNamespace(
        settings=settings, paths=paths, postgres=True, stopped=False,
        rows=(_trusted(_TRUST), _enrolled()), fail_read=False,
        events=[], batch_reads=[], single_reads=[], parses=[], decisions=[],
        world_calls=[], record_writes=[], audits=[],
    )
    # The earlier one-record-at-a-time path sees a stale allow. The combined
    # selector is the authority for this new core check, not that old view.
    stale_view = dict(zip(paths, (_trusted(_TRUST), _enrolled({**_ENROLLMENT, "department": "Stale workspace"})), strict=True))
    original_parse = agent_trust.registry_from_managed_record
    original_decide = agent_trust.decide_inbound

    def batch(*selected):
        current.events.append("snapshot")
        current.batch_reads.append(selected)
        if current.fail_read:
            raise record_documents.RecordDocumentError(_DIAGNOSTIC)
        assert selected == paths
        return current.rows

    def single(document):
        current.single_reads.append(document.path)
        return stale_view[document.path]

    def write(document, _text):
        current.record_writes.append(document.path)
        pytest.fail("Live authority must not change a trust or enrollment record.")

    def parse(text):
        registry = original_parse(text)
        current.parses.append((text, registry))
        return registry

    def decide(agent_id, **kwargs):
        current.decisions.append((agent_id, kwargs))
        return original_decide(agent_id, **kwargs)

    def create(title, summary, **kwargs):
        current.world_calls.append(("prepare", title, summary, kwargs))
        return SimpleNamespace(goal_id=_GOAL, receipt=kwargs["receipt"], state="prepared", heartbeat_at=None)

    def activate(goal_id, **kwargs):
        current.world_calls.append(("activate", goal_id, kwargs))
        return True

    def touch(goal_id, **kwargs):
        current.world_calls.append(("heartbeat", goal_id, kwargs))
        return "live"

    world = SimpleNamespace(_prepare_live_external_goal=create, _activate_live_external_goal=activate,
                            _heartbeat_live_external_goal=touch)

    def world_factory():
        current.events.append("world")
        return world

    def halt_factory():
        pytest.fail("The fake emergency-stop guard should not open a database.")

    def stopped(factory, *, force_refresh=False):
        assert factory is halt_factory
        current.events.append("fresh emergency stop" if force_refresh else "emergency stop")
        return current.stopped

    def invoke(operation):
        factories = {"world_factory": world_factory, "halt_world_factory": halt_factory}
        if operation == "start":
            return xa.start_run(_AGENT, _RUN, **factories)
        return xa.heartbeat(_AGENT, _GOAL, **factories)

    monkeypatch.setattr(record_documents, "using_postgres", lambda: current.postgres)
    monkeypatch.setattr(record_documents, "read_texts", batch)
    monkeypatch.setattr(record_documents.RecordDocument, "read_text", single)
    monkeypatch.setattr(record_documents.RecordDocument, "write_text", write)
    monkeypatch.setattr(agent_trust, "registry_from_managed_record", parse)
    monkeypatch.setattr(agent_trust, "decide_inbound", decide)
    monkeypatch.setattr(agent_trust, "record_denied", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(audit, "audit_event", lambda kind, **_kwargs: current.audits.append(kind) or True)
    monkeypatch.setattr(xa, "_emergency_stop_on", stopped)
    monkeypatch.setattr(live_run_expiry, "live_run_window_seconds", lambda: 60.0)
    monkeypatch.setattr(live_run_expiry, "live_expiry_signing_required", lambda: False)
    current.invoke = invoke
    try:
        yield current
    finally:
        config.reset_config_cache()


def _refuses(authority, operation):
    if operation == "start":
        with pytest.raises(xa.ExternalAgentsError) as error:
            authority.invoke(operation)
        return str(error.value)
    reply = authority.invoke(operation)
    assert reply["continue"] is False
    return reply["reason"]


@pytest.mark.parametrize("operation", ["start", "heartbeat"])
def test_pg_live_operation_uses_a_joint_snapshot_at_each_admission_boundary(authority, operation):
    reply = authority.invoke(operation)
    reads = 2 if operation == "start" else 1
    assert authority.batch_reads == [authority.paths] * reads
    assert authority.single_reads == authority.record_writes == []
    expected = ["emergency stop", "snapshot", "world"]
    assert authority.events == expected + (["fresh emergency stop", "snapshot"] if operation == "start" else [])
    for (saved, registry), (agent, arguments) in zip(authority.parses, authority.decisions, strict=True):
        assert saved == authority.rows[0]
        assert agent == _AGENT and arguments["enforced"] is True and arguments["registry"] is registry
    if operation == "start":
        assert reply == {"goal_id": _GOAL, "heartbeat_seconds": 15.0}
        (prepared, title, summary, prepare), (activated, goal_id, activate) = authority.world_calls
        assert (prepared, title, summary) == ("prepare", _RUN["title"], "")
        assert (activated, goal_id) == ("activate", _GOAL)
        assert prepare["agent_id"] == activate["agent_id"] == _AGENT
        assert prepare["domain"] == _ENROLLMENT["department"]
        assert activate["expected_receipt"] == prepare["receipt"]
        assert authority.audits == [audit.EventKind.EXTERNAL_RUN_START_ADMISSION_RECORDED]
    else:
        assert reply == {"continue": True, "reason": "ok"}
        assert authority.world_calls == [
            ("heartbeat", _GOAL, {"agent_id": _AGENT, "window": 60.0, "expiry_signing_required": False}),
        ]
        assert authority.audits == []


@pytest.mark.parametrize("operation", ["start", "heartbeat"])
@pytest.mark.parametrize("scenario", [
    "revoked", "staged", "missing trust", "malformed trust", "contained",
    "missing enrollment", "missing sidecar", "invalid sidecar", "invalid selected entry", "unreadable snapshot",
])
def test_pg_live_operation_fails_closed_on_current_authority(authority, operation, scenario):
    trust, sidecar = authority.rows
    if scenario == "revoked":
        trust = _trusted({**_TRUST, "revoked": True})
    elif scenario == "staged":
        authority.settings.write_text(
            f'[agent_trust]\nagents = [{{ id = "{_AGENT}", direction = "inbound" }}]\n', encoding="utf-8",
        )
        config.reset_config_cache()
        trust = _staged()
    elif scenario == "missing trust":
        trust = None
    elif scenario == "malformed trust":
        trust = "{invalid trust"
    elif scenario == "contained":
        sidecar = _enrolled({**_ENROLLMENT, "contained": True})
    elif scenario == "missing enrollment":
        sidecar = json.dumps({"some-other-agent": _ENROLLMENT})
    elif scenario == "missing sidecar":
        sidecar = None
    elif scenario == "invalid sidecar":
        sidecar = "{invalid sidecar"
    elif scenario == "invalid selected entry":
        sidecar = _enrolled([])
    else:
        authority.fail_read = True
    authority.rows = trust, sidecar

    assert _DIAGNOSTIC not in _refuses(authority, operation)
    assert authority.batch_reads == [authority.paths]
    assert authority.events == ["emergency stop", "snapshot"]
    assert authority.single_reads == authority.world_calls == authority.record_writes == authority.audits == []


def test_heartbeat_does_not_reuse_the_authority_that_allowed_start(authority):
    assert authority.invoke("start")["goal_id"] == _GOAL
    authority.rows = (_trusted({**_TRUST, "revoked": True}), _enrolled())
    _refuses(authority, "heartbeat")
    assert authority.batch_reads == [authority.paths] * 3
    assert authority.single_reads == authority.record_writes == []
    assert [row[0] for row in authority.world_calls] == ["prepare", "activate"]


@pytest.mark.parametrize("operation", ["start", "heartbeat"])
def test_emergency_stop_precedes_the_authority_read(authority, operation):
    authority.stopped = True
    assert "emergency stop" in _refuses(authority, operation)
    assert authority.events == ["emergency stop"]
    assert authority.batch_reads == authority.single_reads == authority.world_calls == authority.record_writes == []


@pytest.mark.parametrize("operation", ["start", "heartbeat"])
def test_sqlite_keeps_the_existing_separate_read_path(authority, operation):
    authority.postgres = False
    authority.fail_read = True
    trust_path, _sidecar_path = authority.paths
    trust_path.touch(mode=0o600)
    result = authority.invoke(operation)
    if operation == "start":
        assert result["goal_id"] == _GOAL
    else:
        assert result["continue"] is True
    assert authority.single_reads == list(authority.paths) * (2 if operation == "start" else 1)
    assert authority.batch_reads == authority.parses == authority.record_writes == []


def test_postgres_authority_snapshot_and_live_goal_use_the_current_workspace(records_in_postgres, monkeypatch):
    from maverick.paths import current_tenant_id_strict
    from maverick.world_model_backends.postgres import PostgresWorldModel
    from tests.new.test_live_finish_atomic import _workspace
    from tools.load_check import test_database as limited_database

    owner, neighbor = "snapshot-own", "snapshot-neighbor"
    with limited_database(records_in_postgres) as (_, _, role_dsn), monkeypatch.context() as scoped:
        key = secrets.token_bytes(32)
        for name, value in {
            "MAVERICK_PG_DSN": role_dsn,
            "MAVERICK_PG_RLS": "1",
            "MAVERICK_STRICT_TENANT_ISOLATION": "1",
            "MAVERICK_PG_POOL_SIZE": "0",
            "MAVERICK_ENCRYPT_AT_REST": "1",
            "MAVERICK_ENCRYPT_PER_TENANT": "0",
            "MAVERICK_ENCRYPT_STRICT": "1",
            "MAVERICK_ENCRYPTION_KEY": key.hex(),
            "MAVERICK_ENCRYPTION_KEY_DIGEST": "sha256:" + sha256(key).hexdigest(),
            "MAVERICK_EXTERNAL_AGENTS": "1",
            "MAVERICK_HALT_FILE": str(agent_trust.managed_path().parent / "HALT"),
            "MAVERICK_ORPHAN_RECLAIM_SECONDS": "60",
        }.items():
            scoped.setenv(name, value)
        scoped.setattr(audit, "audit_event", lambda *_args, **_kwargs: True)
        config.reset_config_cache()
        trace, canonical = [], {}
        try:
            with _workspace(owner), PostgresWorldModel(role_dsn) as world:
                for workspace in (owner, neighbor):
                    with _workspace(workspace):
                        paths = agent_trust.managed_path(), xa.registry_path()
                        canonical[workspace] = paths
                        record_documents.at(paths[0]).write_text(_trusted(_TRUST))
                        record_documents.at(paths[1]).write_text(_enrolled({**_ENROLLMENT, "department": workspace}))
                assert canonical[owner] != canonical[neighbor]

                with world._tx() as cursor:
                    cursor.execute("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname=current_user")
                    assert cursor.fetchone() == (False, False)
                    cursor.execute("SELECT row_security_active('goals'::regclass)")
                    assert cursor.fetchone() == (True,)

                actual_gate = xa._emergency_stop_on
                actual_batch = record_documents.read_texts
                actual_single = record_documents.RecordDocument.read_text
                tracked = {path for pair in canonical.values() for path in pair}

                def gate(factory, *, force_refresh=False):
                    trace.append(("gate", current_tenant_id_strict()))
                    return actual_gate(factory, force_refresh=force_refresh)

                def batch(*paths):
                    if tracked.intersection(paths):
                        trace.append(("snapshot", current_tenant_id_strict(), paths))
                    return actual_batch(*paths)

                def single(document):
                    if document.path in tracked:
                        pytest.fail("The actual PostgreSQL branch separately read a live authority record.")
                    return actual_single(document)

                scoped.setattr(xa, "_emergency_stop_on", gate)
                scoped.setattr(record_documents, "read_texts", batch)
                scoped.setattr(record_documents.RecordDocument, "read_text", single)

                def factory():
                    return world

                factories = {"world_factory": factory, "halt_world_factory": factory}
                goal_id = xa.start_run(_AGENT, _RUN, **factories)["goal_id"]
                assert world.get_goal(goal_id).domain == owner
                before = world.query("SELECT heartbeat_at FROM goals WHERE id=?", (goal_id,), system=True)
                with _workspace(neighbor):
                    # The exact same ID has valid current trust and enrollment
                    # here too, but cannot reach the other workspace's goal.
                    assert xa.heartbeat(_AGENT, goal_id, **factories)["continue"] is False
                    assert world.get_goal(goal_id) is None
                assert world.query("SELECT heartbeat_at FROM goals WHERE id=?", (goal_id,), system=True) == before
                assert xa.heartbeat(_AGENT, goal_id, **factories)["continue"] is True
                assert trace == [
                    event for workspace in (owner, owner, neighbor, owner)
                    for event in (("gate", workspace), ("snapshot", workspace, canonical[workspace]))
                ]
        finally:
            record_documents._reset_for_tests()
            config.reset_config_cache()
