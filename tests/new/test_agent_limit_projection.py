"""Limit previews and persisted changes share the same narrowing rules."""
from __future__ import annotations

from contextlib import nullcontext
from unittest.mock import Mock

import pytest

from maverick import agent_trust


@pytest.fixture
def agent():
    return agent_trust.TrustedAgent(
        "helpdesk", allow_tools=frozenset({"send_email", "lookup"}), deny_tools=frozenset({"shell"}),
        max_risk="medium", max_dollars=50.0, max_wall_seconds=600.0, rest_token="synthetic-fixture",
    )


@pytest.mark.parametrize("tools", [" send_email ", [" send_email ", "send_email", "shell"]])
def test_projection_unions_names_and_keeps_unspecified_ceilings_without_any_storage(agent, tools, monkeypatch):
    storage = Mock(side_effect=AssertionError("Projection accessed storage"))
    monkeypatch.setattr(agent_trust, "_managed_locked", storage)
    monkeypatch.setattr(agent_trust, "load_registry", storage)
    monkeypatch.setattr(agent_trust, "_save_managed", storage)

    projected = agent_trust.project_attenuation(agent, deny_tools=tools, max_dollars=25)

    assert projected == {
        "deny_tools": ["send_email", "shell"],
        "max_risk": "medium", "max_dollars": 25.0, "max_wall_seconds": 600.0,
    }
    assert agent.deny_tools == frozenset({"shell"}) and agent.max_dollars == 50.0
    storage.assert_not_called()


@pytest.mark.parametrize(("changes", "message"), [
    ({}, "attenuation requires at least one tighter constraint"),
    ({"deny_tools": {"send_email": True}}, "deny_tools must be a collection of names"),
    ({"deny_tools": ["shell", " "]}, "deny_tools contains an invalid name"),
    ({"deny_tools": ["shell"], "max_risk": "medium"}, "attenuation request does not tighten the current ceiling"),
    ({"max_risk": "HIGH"}, "max_risk must be one of low, medium, high"),
    ({"deny_tools": ["send_email"], "max_risk": "high"}, "max_risk high would widen medium"),
    ({"max_dollars": "51"}, "max_dollars 51.0 would widen the current ceiling 50.0"),
    ({"max_wall_seconds": 601}, "max_wall_seconds 601.0 would widen the current ceiling 600.0"),
    ({"max_dollars": True}, "max_dollars must be finite and positive"),
    ({"max_dollars": float("nan")}, "max_dollars must be finite and positive"),
    ({"max_wall_seconds": float("inf")}, "max_wall_seconds must be finite and positive"),
    ({"max_wall_seconds": 0}, "max_wall_seconds must be finite and positive"),
])
def test_preview_and_native_refuse_the_same_changes_with_no_partial_write(agent, monkeypatch, changes, message):
    monkeypatch.setattr(agent_trust, "_managed_locked", nullcontext)
    monkeypatch.setattr(agent_trust, "load_registry", lambda **_: {agent.id: agent})
    monkeypatch.setattr(agent_trust, "_load_managed", lambda: [agent_trust._entry_from_agent(agent)])
    save = Mock()
    monkeypatch.setattr(agent_trust, "_save_managed", save)

    with pytest.raises(agent_trust.AgentTrustError) as preview:
        agent_trust.project_attenuation(agent, **changes)
    with pytest.raises(agent_trust.AgentTrustError) as native:
        agent_trust.attenuate_agent(agent.id, **changes)
    assert str(preview.value) == str(native.value) == message
    save.assert_not_called()


def test_projected_limits_match_the_verified_native_write_and_leave_identity_fields_intact(agent, monkeypatch):
    monkeypatch.setattr(agent_trust, "_managed_locked", nullcontext)
    monkeypatch.setattr(agent_trust, "load_registry", lambda **_: {agent.id: agent})
    managed = [agent_trust._entry_from_agent(agent)]
    monkeypatch.setattr(agent_trust, "_load_managed", lambda: managed)
    writes = []

    def save(entries):
        writes.append(entries)
        managed[:] = entries

    monkeypatch.setattr(agent_trust, "_save_managed", save)
    proposal = {"deny_tools": "send_email", "max_risk": "low", "max_wall_seconds": "300"}
    projected = agent_trust.project_attenuation(agent, **proposal)
    assert writes == []
    after, created = agent_trust.attenuate_agent(agent.id, **proposal)
    assert len(writes) == 1 and not created
    assert projected == {
        "deny_tools": sorted(after.deny_tools), "max_risk": after.max_risk,
        "max_dollars": after.max_dollars, "max_wall_seconds": after.max_wall_seconds,
    }
    assert after.allow_tools == agent.allow_tools and after.rest_token == managed[0]["rest_token"]


def test_native_validation_before_storage_keeps_existing_error_order(monkeypatch):
    storage = Mock(side_effect=AssertionError("Invalid shape accessed storage"))
    monkeypatch.setattr(agent_trust, "_managed_locked", storage)
    with pytest.raises(agent_trust.AgentTrustError, match="invalid agent id"):
        agent_trust.attenuate_agent("not an ID", deny_tools={"invalid": True})
    with pytest.raises(agent_trust.AgentTrustError, match="deny_tools must be a collection"):
        agent_trust.attenuate_agent("helpdesk", deny_tools={"invalid": True})
    with pytest.raises(agent_trust.AgentTrustError, match="at least one tighter constraint"):
        agent_trust.attenuate_agent("helpdesk")
    with pytest.raises(agent_trust.AgentTrustError, match="max_risk must be one of"):
        agent_trust.attenuate_agent("helpdesk", max_risk="HIGH")
    storage.assert_not_called()

    monkeypatch.setattr(agent_trust, "_managed_locked", nullcontext)
    monkeypatch.setattr(agent_trust, "load_registry", lambda **_: {})
    with pytest.raises(agent_trust.AgentTrustError, match="is not in the trust registry"):
        agent_trust.attenuate_agent("helpdesk", max_dollars=float("nan"))
