"""Trust stays closed while a reviewed discovery enrollment is incomplete."""
from __future__ import annotations

import json

import pytest

from maverick import agent_trust, config, paths, record_documents


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "0")
    config.reset_config_cache()
    yield
    config.reset_config_cache()


def _entry():
    return {"id": "helpdesk", "direction": "inbound", "max_risk": "low"}


def _intent(**changes):
    return {"enrollment_id": "a" * 32, "request_digest": "b" * 64, "actor": "user:admin", "metadata": {
        "platform": "foundry", "external_ref": "foundry:project/helpdesk", "enrollment_generation": "c" * 32,
        "description": "Help desk agent", "tool_risks": {"lookup": "low"},
    }, **changes}


def _config(tmp_path, body):
    (tmp_path / "config.toml").write_text(body, encoding="utf-8")
    config.reset_config_cache()


@pytest.mark.parametrize("backend", ["sqlite", "postgres"])
def test_stage_is_private_and_completion_is_exact_durable_and_idempotent(tmp_path, request, backend):
    if backend == "postgres":
        request.getfixturevalue("records_in_postgres")
    intent = _intent()
    staged = agent_trust.put_agent(_entry(), enrollment_intent=intent)
    assert staged.id == "helpdesk"
    assert agent_trust.lookup("helpdesk") is None
    assert "helpdesk" not in agent_trust.load_registry_strict()
    current = agent_trust.discovery_enrollment_intents()
    assert current == {"helpdesk": {**intent, "state": "pending"}}
    current["helpdesk"]["metadata"]["description"] = "changed copy"
    assert agent_trust.discovery_enrollment_intents() == {"helpdesk": {**intent, "state": "pending"}}

    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.complete_discovery_enrollment("other", intent["enrollment_id"])
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.complete_discovery_enrollment("helpdesk", "d" * 32)

    _config(tmp_path, '[agent_trust]\nagents = [{ id = "helpdesk", rest_token = "synthetic fallback" }]\n')
    assert "helpdesk" not in agent_trust.load_registry()
    assert "helpdesk" not in agent_trust.load_registry_strict()
    assert agent_trust.agent_for_token("synthetic fallback", "rest") is None
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.complete_discovery_enrollment("helpdesk", intent["enrollment_id"])
    assert agent_trust.discovery_enrollment_intents()["helpdesk"]["state"] == "pending"

    _config(tmp_path, "")
    assert agent_trust.complete_discovery_enrollment("helpdesk", intent["enrollment_id"]) is True
    assert agent_trust.complete_discovery_enrollment("helpdesk", intent["enrollment_id"]) is True
    assert agent_trust.lookup("helpdesk").id == "helpdesk"
    agent_trust.put_agent({**_entry(), "deny_tools": ["send"]}, preserve_existing_identity=True)
    agent_trust.attenuate_agent("helpdesk", deny_tools=["write"])
    assert agent_trust.discovery_enrollment_intents() == {"helpdesk": {**intent, "state": "complete"}}


def test_pending_entry_blocks_replacement_removal_and_restoration_but_allows_revocation():
    agent_trust.put_agent(_entry(), enrollment_intent=_intent())
    with pytest.raises(agent_trust.DiscoveryEnrollmentPending):
        agent_trust.put_agent(_entry())
    with pytest.raises(agent_trust.DiscoveryEnrollmentPending):
        agent_trust.put_agent({**_entry(), "rest_token": agent_trust.hash_token("staged test token")})
    with pytest.raises(agent_trust.DiscoveryEnrollmentPending):
        agent_trust.remove_agent("helpdesk")
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.attenuate_agent("helpdesk", deny_tools=["write"])
    assert agent_trust.set_revoked("helpdesk", True) is True
    with pytest.raises(agent_trust.DiscoveryEnrollmentPending):
        agent_trust.set_revoked("helpdesk", False)
    assert agent_trust.lookup("helpdesk") is None
    assert agent_trust.discovery_enrollment_intents()["helpdesk"]["state"] == "pending"
    assert agent_trust.complete_discovery_enrollment("helpdesk", "a" * 32) is True
    assert agent_trust.lookup("helpdesk").revoked


def test_existing_config_or_managed_id_cannot_be_staged(tmp_path):
    _config(tmp_path, '[agent_trust]\nagents = [{ origin = " helpdesk " }]\n')
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent(_entry(), enrollment_intent=_intent())
    assert agent_trust.discovery_enrollment_intents() == {}
    _config(tmp_path, "")
    agent_trust.put_agent(_entry())
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent(_entry(), enrollment_intent=_intent())
    assert agent_trust.lookup("helpdesk").id == "helpdesk"
    assert agent_trust.discovery_enrollment_intents() == {}


@pytest.mark.parametrize("change", [
    {"state": "complete"}, {"enrollment_id": "unknown"}, {"request_digest": "A" * 64},
    {"actor": ""}, {"metadata": {"platform": "foundry"}},
])
def test_invalid_intent_does_not_register_trust(change):
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.put_agent(_entry(), enrollment_intent=_intent(**change))
    assert agent_trust.load_registry() == {} and agent_trust.discovery_enrollment_intents() == {}


def test_corrupt_intent_cannot_enable_config_or_managed_trust():
    agent_trust.put_agent(_entry(), enrollment_intent=_intent())
    store = record_documents.at(agent_trust.managed_path())
    raw = json.loads(store.read_text())
    raw[0][agent_trust._DISCOVERY_ENROLLMENT]["state"] = "invalid"
    store.write_text(json.dumps(raw))
    fallback = {"agent_trust": {"agents": [_entry()]}}
    assert "helpdesk" not in agent_trust.load_registry(fallback)
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.load_registry_strict(fallback)
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.discovery_enrollment_intents()


def test_pending_only_lookup_skips_completed_metadata_but_checks_its_header():
    agent_trust.put_agent(_entry(), enrollment_intent=_intent())
    agent_trust.complete_discovery_enrollment("helpdesk", "a" * 32)
    pending = _intent(enrollment_id="d" * 32)
    agent_trust.put_agent({**_entry(), "id": "pending"}, enrollment_intent=pending)
    store = record_documents.at(agent_trust.managed_path())
    raw = json.loads(store.read_text())
    completed = next(entry for entry in raw if entry["id"] == "helpdesk")[agent_trust._DISCOVERY_ENROLLMENT]
    completed["metadata"]["description"] = "ss-grpc-" + "a" * 40
    store.write_text(json.dumps(raw))
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.discovery_enrollment_intents()
    assert agent_trust.discovery_enrollment_intents(include_completed=False) == {"pending": {**pending, "state": "pending"}}
    completed["state"] = "invalid"
    store.write_text(json.dumps(raw))
    with pytest.raises(agent_trust.AgentTrustError):
        agent_trust.discovery_enrollment_intents(include_completed=False)


def test_discovery_intents_are_scoped_to_the_current_tenant():
    first = paths.set_tenant("first-workspace")
    try:
        agent_trust.put_agent(_entry(), enrollment_intent=_intent())
        assert "helpdesk" in agent_trust.discovery_enrollment_intents()
    finally:
        paths.reset_tenant(first)
    second = paths.set_tenant("second-workspace")
    try:
        assert agent_trust.discovery_enrollment_intents() == {}
        with pytest.raises(agent_trust.AgentTrustError):
            agent_trust.complete_discovery_enrollment("helpdesk", "a" * 32)
    finally:
        paths.reset_tenant(second)
