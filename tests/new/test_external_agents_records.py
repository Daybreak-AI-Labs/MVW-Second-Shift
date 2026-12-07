"""The enrollment record with Postgres: enrolling an agent keeps its record
(and its trust entry) in the database, and an unreadable row is refused."""
from __future__ import annotations

import json

import pytest

from maverick import external_agents as xa
from tests.new.conftest import saved_records


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "0")
    from maverick import config, world_model
    from maverick.audit import writer as audit_writer
    monkeypatch.setattr(world_model, "DEFAULT_DB", tmp_path / "world.db")
    monkeypatch.setattr(audit_writer, "_default", None)
    audit_writer._defaults.clear()
    config.reset_config_cache()
    yield
    config.reset_config_cache()


def _enroll():
    return xa.enroll("sf-quotebot", "agentforce", description="quoting agent",
                     owner="jordan@corp.test", department="sales", max_risk="medium",
                     max_dollars=5.0, enrolled_by="admin@corp.test",
                     allow_tools=["crm_update:low", "research:low"])


def test_with_postgres_an_enrollment_is_kept_there(tmp_path, records_in_postgres):
    _enroll()

    meta = xa._load_sidecar(strict=True)["sf-quotebot"]
    assert meta["platform"] == "agentforce"
    assert not (tmp_path / "external_agents.json").exists()
    assert not (tmp_path / "agent_trust.json").exists()
    keys = saved_records(records_in_postgres)
    assert "external_agents.json" in keys
    assert "agent_trust.json" in keys


@pytest.mark.parametrize("body", ["{not json", '{"sf-quotebot": {}, "other-agent": null}'])
def test_with_postgres_an_unreadable_enrollment_record_is_refused(records_in_postgres, body):
    import psycopg

    _enroll()
    with psycopg.connect(records_in_postgres) as connection:
        connection.execute("UPDATE second_shift_records SET body = %s WHERE key = %s",
                           (body, "external_agents.json"))
    with pytest.raises(xa.ExternalAgentsDependencyError):
        xa._load_sidecar(strict=True)
    with pytest.raises(xa.ExternalAgentsDependencyError):
        xa._save_sidecar({"x": {}})
    with pytest.raises(xa.ExternalAgentsDependencyError):
        xa._settle_spend("sf-quotebot", 42, cost=3.0, idem="", over_wall=False, cap=None)
    assert saved_records(records_in_postgres)["external_agents.json"] == body


def test_postgres_live_spend_reads_the_locked_record_once(records_in_postgres, monkeypatch):
    from maverick.record_documents import RecordDocument, at

    path = xa.registry_path()
    doc = at(path)
    other_agent = {"contained": True, "spent_dollars": 21.5, "runs": 2}
    doc.write_text(json.dumps({
        "sf-quotebot": {"period": "monthly", "period_key": "1999-12", "period_spent": 8.5},
        "other-agent": other_agent,
    }))
    reads = []
    original = RecordDocument.read_text

    def observe(record):
        if record.path == path:
            reads.append(record.path)
        return original(record)

    with monkeypatch.context() as tracing:
        tracing.setattr(RecordDocument, "read_text", observe)
        result = xa._settle_spend("sf-quotebot", 42, cost=3.0, idem="report-42", over_wall=True, cap=2.0)

    assert result is True
    assert reads == [path]
    body = saved_records(records_in_postgres)["external_agents.json"]
    assert not path.exists()
    rows = json.loads(body)
    assert rows["other-agent"] == other_agent
    actual = rows["sf-quotebot"]
    assert actual["period_key"] != "1999-12"
    assert actual["period_spent"] == actual["spent_dollars"] == 3.0
    assert actual["runs"] == actual["wall_violations"] == 1
    assert actual["run_keys"] == {"report-42": 42}


@pytest.mark.parametrize("backend", ["files", "postgres"])
def test_live_spend_refuses_an_unreadable_initial_snapshot(tmp_path, request, monkeypatch, backend):
    from maverick.record_documents import RecordDocument, RecordDocumentError, at

    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    path = xa.registry_path()
    doc = at(path)
    original_body = json.dumps({"sf-quotebot": {"spent_dollars": 1.0}, "other-agent": {"contained": True}})
    doc.write_text(original_body)
    original_read = RecordDocument.read_text
    faults = []

    def fail_once(record):
        if record.path == path and not faults:
            faults.append(True)
            raise RecordDocumentError("Test-only read failure")
        return original_read(record)

    with monkeypatch.context() as fault:
        fault.setattr(RecordDocument, "read_text", fail_once)
        with pytest.raises(xa.ExternalAgentsDependencyError):
            xa._settle_spend("sf-quotebot", 42, cost=3.0, idem="", over_wall=False, cap=None)

    assert faults == [True]
    assert doc.read_text() == original_body
    assert xa._settle_spend("sf-quotebot", 42, cost=3.0, idem="", over_wall=False, cap=None) is False
    saved = json.loads(doc.read_text())
    assert saved["sf-quotebot"]["spent_dollars"] == 4.0
    assert saved["other-agent"] == {"contained": True}
