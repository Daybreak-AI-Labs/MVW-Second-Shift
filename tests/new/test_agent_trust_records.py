"""The trust registry with Postgres: an agent added to it is kept in the
database, and an unreadable row is refused."""
from __future__ import annotations

import json

import pytest

from maverick import agent_trust, external_agents, record_documents
from tests.new.conftest import saved_records


@pytest.fixture(autouse=True)
def _isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "0")
    from maverick import config
    config.reset_config_cache()
    yield
    config.reset_config_cache()


def _entry():
    return {"id": "vega", "direction": "both", "max_risk": "medium",
            "max_dollars": 5.0, "deny_tools": ["shell"]}


def test_with_postgres_a_trusted_agent_is_kept_there(tmp_path, records_in_postgres):
    agent_trust.put_agent(_entry())
    assert "vega" in agent_trust.load_registry_strict()
    assert agent_trust.set_revoked("vega", True) is True
    assert agent_trust.load_registry_strict()["vega"].revoked is True
    assert not (tmp_path / "agent_trust.json").exists()
    assert "agent_trust.json" in saved_records(records_in_postgres)


def test_with_postgres_an_unreadable_trust_record_is_refused(records_in_postgres):
    import psycopg

    agent_trust.put_agent(_entry())
    with psycopg.connect(records_in_postgres) as connection:
        connection.execute("UPDATE second_shift_records SET body = %s WHERE key = %s",
                           ("{not json", "agent_trust.json"))
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.load_registry_strict()
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent(_entry())


def test_postgres_roster_reads_both_records_together_each_time(records_in_postgres, monkeypatch):
    import psycopg

    agent_trust.put_agent(_entry())
    sidecar = record_documents.at(external_agents.registry_path())
    sidecar.write_text(json.dumps({"vega": {"owner": "Before", "platform": "custom"}}))
    tracked = (agent_trust.managed_path(), sidecar.path)
    reads = []
    read_texts = record_documents.read_texts
    read_text = record_documents.RecordDocument.read_text

    def batch(*paths):
        if any(path in tracked for path in paths):
            reads.append(tuple(paths))
        return read_texts(*paths)

    def single(document):
        if document.path in tracked:
            reads.append((document.path,))
        return read_text(document)

    monkeypatch.setattr(record_documents, "read_texts", batch)
    monkeypatch.setattr(record_documents.RecordDocument, "read_text", single)

    first, = external_agents.roster()
    assert (first["owner"], first["active"]) == ("Before", True)
    assert len(reads) == 1 and set(reads[0]) == set(tracked)

    with psycopg.connect(records_in_postgres) as connection:
        connection.execute("UPDATE second_shift_records SET body = %s WHERE key = 'agent_trust.json'",
                           (json.dumps([{**_entry(), "revoked": True}]),))
        connection.execute("UPDATE second_shift_records SET body = %s WHERE key = 'external_agents.json'",
                           (json.dumps({"vega": {"owner": "After", "platform": "custom"}}),))

    second, = external_agents.roster()
    assert (second["owner"], second["active"]) == ("After", False)
    assert len(reads) == 2 and set(reads[1]) == set(tracked)


@pytest.mark.parametrize("record", ["agent_trust.json", "external_agents.json"])
def test_postgres_roster_refuses_invalid_saved_record(records_in_postgres, record):
    import psycopg

    agent_trust.put_agent(_entry())
    record_documents.at(external_agents.registry_path()).write_text(json.dumps({"vega": {}}))
    with psycopg.connect(records_in_postgres) as connection:
        connection.execute("UPDATE second_shift_records SET body = %s WHERE key = %s", ("{not json", record))

    exception = (agent_trust.AgentTrustError if record == "agent_trust.json"
                 else external_agents.ExternalAgentsDependencyError)
    with pytest.raises(exception):
        external_agents.roster()


def _issuance(number):
    return {"issuance_id": f"{number:032x}", "workspace": "local", "actor": "user:admin",
            "surface": "rest", "approval_id": number, "occurred_at": 1_760_000_000,
            "require_signed": True, "delivered": False}


def _with_key(entry, token):
    return {**entry, "rest_token": agent_trust.hash_token(token)}


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_issuance_is_committed_with_hash_and_survives_edits(request, backend):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    token = "synthetic plaintext bearer"
    issuance = _issuance(1)
    agent_trust.put_agent(_with_key(_entry(), token), credential_issuance=issuance)
    stored = record_documents.at(agent_trust.managed_path()).read_text()
    assert token not in stored
    assert json.loads(stored)[0]["rest_token"] == agent_trust.hash_token(token)
    assert agent_trust.agent_for_token(token, "rest").id == "vega"
    assert agent_trust.credential_issuances("other") == []
    records = agent_trust.credential_issuances("vega")
    assert records == [issuance]
    records[0]["actor"] = "changed copy"
    assert agent_trust.credential_issuances("vega") == [issuance]
    assert not hasattr(agent_trust.lookup("vega"), "credential_issuances")

    agent_trust.put_agent({**_entry(), "deny_tools": ["write_file"]}, preserve_existing_identity=True)
    agent_trust.attenuate_agent("vega", deny_tools=["send_email"])
    agent_trust.set_revoked("vega", True)
    agent_trust.set_revoked("vega", False)
    assert agent_trust.credential_issuances("vega") == [issuance]
    assert agent_trust.agent_for_token(token, "rest").id == "vega"
    with pytest.raises(agent_trust.CredentialIssuancePending):
        agent_trust.remove_agent("vega")

    assert agent_trust.mark_credential_issuance_delivered("other", issuance["issuance_id"]) is False
    assert agent_trust.mark_credential_issuance_delivered("vega", issuance["issuance_id"]) is True
    assert agent_trust.mark_credential_issuance_delivered("vega", issuance["issuance_id"]) is True
    assert agent_trust.credential_issuances("vega") == [{**issuance, "delivered": True}]
    assert agent_trust.remove_agent("vega") is True


def test_issuance_capacity_only_ages_out_delivered_records(monkeypatch):
    monkeypatch.setattr(agent_trust, "_MAX_CREDENTIAL_ISSUANCES", 2)
    first, second, third = map(_issuance, range(1, 4))
    agent_trust.put_agent(_with_key(_entry(), "first test token"), credential_issuance=first)
    agent_trust.put_agent(_with_key(_entry(), "second test token"), credential_issuance=second)
    assert agent_trust.mark_credential_issuance_delivered("vega", second["issuance_id"])
    agent_trust.put_agent(_with_key(_entry(), "third test token"), credential_issuance=third)
    assert agent_trust.credential_issuances("vega") == [first, third]
    with pytest.raises(agent_trust.CredentialIssuancePending):
        agent_trust.put_agent(_with_key(_entry(), "fourth test token"), credential_issuance=_issuance(4))
    assert agent_trust.agent_for_token("third test token", "rest").id == "vega"
    assert agent_trust.credential_issuances("vega") == [first, third]


@pytest.mark.parametrize("change", [
    {"surprise": "unrecognized private value"}, {"workspace": "wrong-workspace"},
    {"delivered": True}, {"approval_id": True}, {"surface": "incorrect"},
    {"require_signed": "yes"}, {"actor": "user:ss-grpc-" + "a" * 40},
])
def test_invalid_issuance_refuses_before_registry_write(change):
    agent_trust.put_agent(_with_key(_entry(), "prior test token"))
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent(_with_key(_entry(), "new test token"), credential_issuance={**_issuance(1), **change})
    assert agent_trust.agent_for_token("prior test token", "rest").id == "vega"
    assert agent_trust.agent_for_token("new test token", "rest") is None
    assert agent_trust.credential_issuances("vega") == []


def test_issuance_rejects_plaintext_and_failed_writes_save_neither_effect(monkeypatch):
    prior = _with_key(_entry(), "prior test token")
    agent_trust.put_agent(prior)
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent({**_entry(), "rest_token": "new test token"}, credential_issuance=_issuance(1))
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent(prior, credential_issuance=_issuance(1))

    def refuse(_entries):
        raise OSError("synthetic store failure")

    monkeypatch.setattr(agent_trust, "_save_managed", refuse)
    with pytest.raises(OSError):
        agent_trust.put_agent(_with_key(_entry(), "new test token"), credential_issuance=_issuance(1))
    assert agent_trust.agent_for_token("prior test token", "rest").id == "vega"
    assert agent_trust.agent_for_token("new test token", "rest") is None
    assert agent_trust.credential_issuances("vega") == []
