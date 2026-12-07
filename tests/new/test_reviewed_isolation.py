"""Exact isolation decisions must win the shared revocation compare and write."""
from __future__ import annotations

import pytest

from maverick import agent_control_plane as acp
from maverick import agent_trust, audit, config, external_agents, revocation

_PRINCIPAL = "agent:fixture"


@pytest.fixture
def authority(request, tmp_path, monkeypatch):
    if request.param == "postgres":
        request.getfixturevalue("records_in_postgres")
    else:
        monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONTROL_PLANE", "1")
    monkeypatch.delenv("MAVERICK_CONFIG", raising=False)
    monkeypatch.delenv("MAVERICK_TENANT", raising=False)
    config.reset_config_cache()
    revocation.reset_shared()
    agent_trust.put_agent({"id": "fixture", "direction": "both"})
    with external_agents._sidecar_locked():
        external_agents._save_sidecar({"fixture": {"contained": False, "denials": []}})
    seen: list[str] = []

    def record(kind, **_fields):
        seen.append(str(kind))
        return True

    monkeypatch.setattr(audit, "record", record)
    monkeypatch.setattr(audit, "record_global", record)
    yield revocation.shared(), seen
    config.reset_config_cache()
    revocation.reset_shared()


@pytest.mark.parametrize("authority", ["sqlite", "postgres"], indirect=True)
@pytest.mark.parametrize("change", ["new-pause", "changed-pause", "ancestor-isolated"])
def test_reviewed_isolate_rechecks_exact_revocation_inside_subtree_write(
    monkeypatch, authority, change,
):
    registry, audited = authority
    expected = None
    if change != "new-pause":
        expected = registry.revoke(_PRINCIPAL, reason="initial pause", now=1)
    revoke_subtree = registry.revoke_subtree
    concurrent_row = []

    def concurrent_write(principal, edges, **kwargs):
        if change == "ancestor-isolated":
            revoke_subtree(
                "agent:ancestor", {"agent:ancestor": [_PRINCIPAL]},
                reason="separate tree containment", protected=True,
            )
        else:
            registry.revoke(_PRINCIPAL, reason="different pause", now=2)
        concurrent_row.append(registry.revoked()[_PRINCIPAL])
        return revoke_subtree(principal, edges, **kwargs)

    monkeypatch.setattr(registry, "revoke_subtree", concurrent_write)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.contain(
            _PRINCIPAL, actor="operator", reason="reviewed isolation",
            edges={_PRINCIPAL: ["agent:descendant"]}, expected_revocation=expected,
        )
    assert registry.revoked()[_PRINCIPAL] == concurrent_row[0]
    assert "agent:descendant" not in registry.revoked()
    assert agent_trust.lookup("fixture").revoked is False
    assert external_agents.containment_state("fixture") is False
    assert audited == []


@pytest.mark.parametrize("authority", ["sqlite", "postgres"], indirect=True)
@pytest.mark.parametrize("change", ["missing", "ordinary", "ancestor-isolated"])
def test_reviewed_release_rechecks_protected_generation_inside_clear(
    monkeypatch, authority, change,
):
    registry, audited = authority
    assert acp.contain(_PRINCIPAL, reason="original incident", actor="operator").ok
    original = registry.revoked()[_PRINCIPAL]
    audited.clear()
    unrevoke = registry.unrevoke
    concurrent_row = []

    def concurrent_write(principal, **kwargs):
        if change == "ancestor-isolated":
            registry.revoke_subtree(
                "agent:ancestor", {"agent:ancestor": [principal]},
                reason="separate tree containment", protected=True,
            )
        else:
            assert unrevoke(principal, allow_protected=True, expected_generation=original.generation)
            if change == "ordinary":
                registry.revoke(principal, reason="unrelated pause")
        concurrent_row.append(registry.revoked().get(principal))
        return unrevoke(principal, **kwargs)

    monkeypatch.setattr(registry, "unrevoke", concurrent_write)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.release(_PRINCIPAL, actor="operator", expected_generation=original.generation)
    assert registry.revoked().get(_PRINCIPAL) == concurrent_row[0]
    assert agent_trust.lookup("fixture").revoked is True
    assert external_agents.containment_state("fixture") is True
    assert audited == []


@pytest.mark.parametrize("authority", ["sqlite", "postgres"], indirect=True)
@pytest.mark.parametrize("initial_pause", [False, True])
def test_reviewed_isolate_and_release_apply_exact_state_and_audit(authority, initial_pause):
    registry, audited = authority
    observed = registry.revoke(_PRINCIPAL, reason="pause") if initial_pause else None
    isolated = acp.contain(
        _PRINCIPAL, reason="reviewed isolation", actor="operator", expected_revocation=observed,
    )
    assert isolated.ok and isolated.audit_written
    current = registry.revoked()[_PRINCIPAL]
    assert current.protected and len(current.generation) == 32
    assert agent_trust.lookup("fixture").revoked is True
    assert external_agents.containment_state("fixture") is True

    released = acp.release(_PRINCIPAL, actor="operator", expected_generation=current.generation)
    assert released.ok and released.audit_written
    assert _PRINCIPAL not in registry.revoked()
    assert agent_trust.lookup("fixture").revoked is False
    assert external_agents.containment_state("fixture") is False
    assert audited.count("agent_edr_containment") == 2
    assert audited.count("control_plane_action") == 2
