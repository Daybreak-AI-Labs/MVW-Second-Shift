"""A fleet release can clear only the exact principal and incident reviewed."""
from __future__ import annotations

import dataclasses

import pytest

from maverick import agent_control_plane as acp
from maverick import agent_trust, config, external_agents, revocation
from maverick.audit import AuditRefused

_WORKSPACE = "fleet-release-fixture"
_ACTOR = "user:fixture-admin"
_AGENTS = ("agent:desk-a", "agent:desk-b", "agent:desk-c")


@pytest.fixture(params=["sqlite", "postgres"])
def records(request, tmp_path, monkeypatch):
    if request.param == "postgres":
        request.getfixturevalue("records_in_postgres")
    else:
        monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONTROL_PLANE", "1")
    monkeypatch.setenv("MAVERICK_EXTERNAL_AGENTS", "1")
    monkeypatch.setenv("MAVERICK_TENANT", _WORKSPACE)
    monkeypatch.delenv("MAVERICK_CONFIG", raising=False)
    config.reset_config_cache()
    revocation.reset_shared()
    for principal in _AGENTS:
        external_agents.enroll(principal.removeprefix("agent:"), "custom", description="Same title")
    seen = []

    def audit(verb, principal, actor, ok, detail, **extra):
        seen.append((verb, principal, actor, ok, detail, extra))
        return True

    monkeypatch.setattr(acp, "_audit", audit)
    yield revocation.shared(), seen
    config.reset_config_cache()
    revocation.reset_shared()


def _review(*, platform=None):
    return acp.select_bulk(tenant=_WORKSPACE, platform=platform, verb="release", actor=_ACTOR)


def _apply(selection):
    return acp.bulk_action(selection, verb="release", actor=_ACTOR)


def _protect(*principals):
    for principal in principals:
        assert acp.contain(principal, actor=_ACTOR, reason="Investigate fixture incident").ok


def _end_audits(seen):
    return [(verb, principal, actor) for verb, principal, actor, ok, *_tail in seen if verb == "release" and ok]


def test_only_exact_protected_candidates_release_and_other_fleet_modes_stay_separate(records):
    registry, seen = records
    first, paused, gateway_only = _AGENTS
    _protect(first)
    assert acp.suspend(paused, reason="Ordinary pause").ok
    assert external_agents.contain(gateway_only.removeprefix("agent:"))
    paused_revocation = registry.revoked()[paused]
    before = seen[:]

    selected = _review(platform="custom")
    assert selected.principals == (first,)
    assert selected.verb == selected.to_dict()["verb"] == "release"
    assert set(selected.to_dict()) == {"schema", "tenant", "platform", "principals", "snapshot_sha256",
                                      "captured_at", "verb"}
    assert seen == before  # Canceling the read-only review need not submit anything.
    legacy = acp.select_bulk(tenant=_WORKSPACE, platform="custom")
    assert "verb" not in legacy.to_dict() and legacy.principals == _AGENTS
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(legacy)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(selected, verb="resume", actor=_ACTOR)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(selected, verb="release", actor="user:another-admin")
    assert seen == before and registry.revoked()[first].protected

    done = _apply(selected)
    assert done.ok and done.audit_written and len(done.results) == 1
    assert done.results[0].principal == first and done.results[0].audit_written
    assert first not in registry.revoked()
    assert registry.revoked()[paused] == paused_revocation
    assert external_agents.containment_state(gateway_only.removeprefix("agent:"))
    assert _end_audits(seen) == [("release", first, _ACTOR)]
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(selected)


@pytest.mark.parametrize("change", ["same-name-enrollment", "new-isolation"])
def test_same_visible_targets_can_be_stale_before_any_write(records, change):
    registry, seen = records
    first, later, _third = _AGENTS
    _protect(first, later)
    selected = _review(platform="custom")
    assert selected.principals == (first, later)
    if change == "same-name-enrollment":
        name = later.removeprefix("agent:")
        with external_agents._sidecar_locked():
            sidecar = external_agents._load_sidecar(strict=True)
            sidecar[name]["enrollment_generation"] = "a" * 32
            external_agents._save_sidecar(sidecar)
    else:
        # New incident generation, identical wording and protection badge.
        prior = registry.revoked()[later]
        registry.revoke(later, reason=prior.reason, protected=True)
    assert _review(platform="custom").principals == selected.principals
    before = seen[:]
    protected = registry.revoked()
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(selected)
    assert seen == before and registry.revoked() == protected


@pytest.mark.parametrize("change", ["generation", "trust"])
def test_mid_apply_replacement_is_retained_while_first_and_third_release(records, monkeypatch, change):
    registry, seen = records
    first, changed, third = _AGENTS
    _protect(first, changed, third)
    selected = _review(platform="custom")
    replacement = []

    if change == "generation":
        release = acp.release

        def guarded_release(principal, **kwargs):
            if principal == changed:
                assert first not in registry.revoked()
                registry.revoke_subtree(
                    "agent:fixture-parent", {"agent:fixture-parent": [principal]},
                    reason="Independent new incident", protected=True,
                )
                replacement.append(registry.revoked()[principal])
            return release(principal, **kwargs)

        monkeypatch.setattr(acp, "release", guarded_release)
    else:
        unrevoke = registry.unrevoke

        def guarded_clear(principal, **kwargs):
            if principal == changed:
                assert first not in registry.revoked()
                name = principal.removeprefix("agent:")
                agent_trust.put_agent({"id": name, "direction": "both", "max_risk": "low", "revoked": True})
                replacement.append(registry.revoked()[principal])
            return unrevoke(principal, **kwargs)

        monkeypatch.setattr(registry, "unrevoke", guarded_clear)

    outcome = _apply(selected)
    assert not outcome.ok and outcome.audit_written
    assert [(row.principal, row.ok) for row in outcome.results] == [(first, True), (changed, False), (third, True)]
    assert outcome.results[1].code == "stale_selection" and outcome.results[1].audit_written
    revocation.reset_shared()
    current = revocation.shared().revoked()
    assert current[changed] == replacement[0] and first not in current and third not in current
    assert external_agents.containment_state(changed.removeprefix("agent:"))
    assert agent_trust.lookup(changed.removeprefix("agent:")).revoked
    assert _end_audits(seen) == [("release", first, _ACTOR), ("release", third, _ACTOR)]


def test_workspace_review_can_end_exact_native_trust_only_and_genuine_orphan_incidents(records):
    registry, _seen = records
    native, trust_only, orphan, ambiguous = "user:fixture", "agent:trust-only", "agent:orphan", "agent:ambiguous"
    agent_trust.put_agent({"id": "trust-only", "direction": "both"})
    with external_agents._sidecar_locked():
        sidecar = external_agents._load_sidecar(strict=True)
        sidecar["ambiguous"] = {"platform": "custom", "enrolled_at": 1.0}
        external_agents._save_sidecar(sidecar)
    _protect(native, trust_only, orphan)
    registry.revoke(ambiguous, reason="Can’t confirm the enrollment", protected=True)

    selected = _review()
    assert selected.principals == tuple(sorted((native, trust_only, orphan)))
    with pytest.raises(LookupError):
        _review(platform="custom")
    assert _apply(selected).ok
    assert set(registry.revoked()) == {ambiguous}
    assert not agent_trust.lookup("trust-only").revoked


def test_unknown_explicit_platform_is_not_reviewed_as_custom(records):
    _protect(*_AGENTS)
    with external_agents._sidecar_locked():
        sidecar = external_agents._load_sidecar(strict=True)
        sidecar["desk-b"]["platform"] = "unsupported-platform"
        sidecar["desk-c"].pop("platform")  # Older otherwise valid Custom enrollment.
        external_agents._save_sidecar(sidecar)
    assert _review(platform="custom").principals == (_AGENTS[0], _AGENTS[2])
    assert _review(platform=external_agents.PLATFORMS["custom"]).principals == (_AGENTS[0], _AGENTS[2])


def test_fleet_release_stops_before_second_target_when_first_audit_fails(records, monkeypatch):
    registry, seen = records
    first, next_agent, _third = _AGENTS
    _protect(first, next_agent)
    selected = _review()
    audit = acp._audit

    def fail_first(verb, principal, *args, **kwargs):
        if verb == "release" and principal == first:
            return False
        return audit(verb, principal, *args, **kwargs)

    monkeypatch.setattr(acp, "_audit", fail_first)
    with pytest.raises(AuditRefused):
        _apply(selected)
    assert first not in registry.revoked()
    assert registry.revoked()[next_agent].protected
    assert external_agents.containment_state(next_agent.removeprefix("agent:"))
    assert _end_audits(seen) == []
    assert all(verb != "bulk-release" for verb, *_tail in seen)


def test_release_review_still_requires_exact_scope_canonical_set_and_bound(records, monkeypatch):
    registry, seen = records
    _protect(*_AGENTS)
    with pytest.raises(ValueError):
        acp.select_bulk(verb="release", actor=_ACTOR)
    with pytest.raises(ValueError):
        acp.select_bulk(tenant="different-workspace", verb="release", actor=_ACTOR)
    with pytest.raises(ValueError):
        acp.select_bulk(tenant=_WORKSPACE, verb="unsupported", actor=_ACTOR)
    selected = _review()
    before = seen[:]
    for changed in (dataclasses.replace(selected, tenant="different-workspace"),
                    dataclasses.replace(selected, principals=tuple(reversed(_AGENTS)))):
        with pytest.raises(acp.ControlPlaneStaleSelection):
            _apply(changed)
    assert seen == before and all(registry.revoked()[item].protected for item in _AGENTS)
    monkeypatch.setattr(acp, "_MAX_BULK_TARGETS", 2)
    with pytest.raises(acp.ControlPlaneError, match="safety bound"):
        _review()
