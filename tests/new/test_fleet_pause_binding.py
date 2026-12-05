"""Fleet Pause applies only the exact active targets and reason reviewed."""
from __future__ import annotations

import pytest

from maverick import agent_control_plane as acp
from maverick import agent_trust, external_agents, revocation
from maverick.audit import AuditRefused
from tests.new import test_fleet_release_binding as fixture

records = fixture.records
_ACTOR, _AGENTS, _WORKSPACE = fixture._ACTOR, fixture._AGENTS, fixture._WORKSPACE
_REASON = "Pause the fixture to inspect its work"


def _review(*, platform="custom", reason=_REASON):
    return acp.select_bulk(tenant=_WORKSPACE, platform=platform, verb="suspend", actor=_ACTOR, reason=reason)


def _pause(selection, *, reason=_REASON):
    return acp.bulk_action(selection, verb="suspend", actor=_ACTOR, reason=reason)


def _name(principal):
    return principal.removeprefix("agent:")


def _paused(audit):
    return [principal for verb, principal, actor, ok, *_tail in audit if verb == "suspend" and actor == _ACTOR and ok]


def _mark_admin_block(registry, principal):
    with registry.containment_authority(principal):
        external_agents.advance_control_generation(_name(principal))
        assert agent_trust.set_revoked(_name(principal), True)


def test_review_exact_reason_actor_scope_and_eligible_targets(records):
    registry, audit = records
    first, blocked, third = _AGENTS
    _mark_admin_block(registry, blocked)
    before = audit[:]
    selection = _review(reason=f"  {_REASON}  ")
    assert selection.principals == (first, third)
    assert selection.verb == selection.to_dict()["verb"] == "suspend"
    assert _REASON not in str(selection.to_dict())
    assert audit == before and not registry.revoked()
    legacy = acp.select_bulk(tenant=_WORKSPACE, platform="custom")
    assert "verb" not in legacy.to_dict()
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _pause(legacy)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _pause(selection, reason="Different credible reason")
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(selection, verb="suspend", actor="user:other-responder", reason=_REASON)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(selection, verb="resume", actor=_ACTOR)
    with pytest.raises(ValueError):
        acp.bulk_action(selection, verb="suspend", actor=_ACTOR, reason=_REASON, release_after_seconds=30)
    assert audit == before and not registry.revoked() and acp.timeboxed_containments() == []

    result = _pause(selection)
    assert result.ok and result.audit_written and _paused(audit) == [first, third]
    assert agent_trust.lookup("desk-b").revoked and blocked not in registry.revoked()
    for principal in (first, third):
        pause = registry.revoked()[principal]
        assert not pause.protected and pause.pause_revision
        assert pause.pause_revision == external_agents.find_enrollment(_name(principal))["control_generation"]
        assert agent_trust.lookup(_name(principal)).revoked
    resumed = acp.select_bulk(tenant=_WORKSPACE, verb="resume", actor=_ACTOR)
    assert resumed.principals == (first, third)
    assert acp.bulk_action(resumed, verb="resume", actor=_ACTOR).ok
    assert blocked not in registry.revoked() and agent_trust.lookup("desk-b").revoked
    assert acp.timeboxed_containments() == []


def test_replacement_with_same_visible_enrollment_invalidates_group_before_writing(records):
    registry, audit = records
    selected = _review()
    assert selected.principals == _AGENTS
    with external_agents._sidecar_locked():
        sidecar = external_agents._load_sidecar(strict=True)
        sidecar["desk-b"]["enrollment_generation"] = "a" * 32
        external_agents._save_sidecar(sidecar)
    before = external_agents._load_sidecar(strict=True)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _pause(selected)
    assert registry.revoked() == {} and external_agents._load_sidecar(strict=True) == before
    assert _paused(audit) == []


@pytest.mark.parametrize("hold", ["independent-admin", "protected", "new-enrollment"])
def test_middle_target_changes_at_writer_and_exact_siblings_pause(records, monkeypatch, hold):
    registry, audit = records
    first, changed, third = _AGENTS
    selected = _review()
    assert selected.principals == _AGENTS
    revoke = registry.revoke
    observed_replacement = []

    def writer(principal, **kwargs):
        if principal == changed:
            assert registry.revoked()[first].pause_revision
            if hold == "independent-admin":
                _mark_admin_block(registry, changed)
            elif hold == "protected":
                parent = "agent:independent-parent"
                registry.revoke_subtree(parent, {parent: [changed]}, reason="Separate incident", protected=True)
            else:
                with external_agents._sidecar_locked():
                    sidecar = external_agents._load_sidecar(strict=True)
                    sidecar["desk-b"]["enrollment_generation"] = "f" * 32
                    external_agents._save_sidecar(sidecar)
            observed_replacement.append((registry.revoked().get(changed), external_agents.find_enrollment("desk-b")))
        return revoke(principal, **kwargs)

    monkeypatch.setattr(registry, "revoke", writer)
    result = _pause(selected)
    assert not result.ok and result.audit_written
    assert [(row.principal, row.ok) for row in result.results] == [(first, True), (changed, False), (third, True)]
    assert result.results[1].code == "stale_selection" and result.results[1].audit_written
    revocation.reset_shared()
    saved = revocation.shared().revoked()
    assert (saved.get(changed), external_agents.find_enrollment("desk-b")) == observed_replacement[0]
    assert agent_trust.lookup("desk-b").revoked is (hold == "independent-admin")
    assert saved[first].pause_revision and saved[third].pause_revision
    assert _paused(audit) == [first, third]
    assert acp.timeboxed_containments() == []


def test_workspace_pause_reviews_native_active_principals_and_leaves_existing_holds(records):
    from maverick.world_model import open_world

    registry, _audit = records
    active_native, blocked_native = "user:active-fixture", "user:blocked-fixture"
    world = open_world()
    for principal in (active_native, blocked_native, "agent:desk-b"):
        goal = world.create_goal("Fixture active work", owner="user:other-owner", execution_principal=principal)
        world.set_goal_status(goal, "active")
    world.create_goal("Fixture queued work", execution_principal="user:pending-fixture")
    registry.revoke(blocked_native, reason="Existing ordinary pause")
    agent_trust.put_agent({"id": "trust-only", "direction": "both"})
    assert external_agents.contain("desk-b")
    assert acp.contain("agent:desk-c", reason="Existing protected issue").ok

    selected = _review(platform=None)
    assert selected.principals == ("agent:desk-a", active_native)
    assert _pause(selected).ok
    assert set(registry.revoked()) == {"agent:desk-a", "agent:desk-c", active_native, blocked_native}
    assert acp.resume(active_native, actor=_ACTOR).ok  # Non-Fleet control remains available.


@pytest.mark.parametrize("failure", ["audit", "write"])
def test_uncertain_pause_stops_next_target_and_creates_no_timebox(records, monkeypatch, failure):
    registry, audit = records
    first, second, _third = _AGENTS
    selected = _review()
    before_second = external_agents.find_enrollment(_name(second))
    if failure == "audit":
        append = acp._audit

        def audit_fault(verb, principal, *args, **kwargs):
            if verb == "suspend" and principal == first:
                return False
            return append(verb, principal, *args, **kwargs)

        monkeypatch.setattr(acp, "_audit", audit_fault)
        with pytest.raises(AuditRefused):
            _pause(selected)
    else:
        def write_fault(_data):
            raise OSError("fixture writer could not confirm pause")

        monkeypatch.setattr(registry, "_write", write_fault)
        partial = _pause(selected)
        assert not partial.ok and [row.principal for row in partial.results] == [first]
        assert partial.results[0].code == "dependency_unavailable"
        assert first not in registry.revoked() and agent_trust.lookup(_name(first)).revoked
        with pytest.raises(LookupError):
            acp.select_bulk(tenant=_WORKSPACE, verb="resume", actor=_ACTOR)
    assert second not in registry.revoked() and external_agents.find_enrollment(_name(second)) == before_second
    assert not agent_trust.lookup(_name(second)).revoked
    assert _paused(audit) == [] and acp.timeboxed_containments() == []
