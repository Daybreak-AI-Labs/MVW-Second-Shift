"""Fleet Resume may lift only the exact reviewed ordinary pause."""
from __future__ import annotations

import pytest

from maverick import agent_control_plane as acp
from maverick import agent_trust, config, external_agents, revocation
from maverick.audit import AuditRefused
from tests.new import test_fleet_release_binding as fixture

records = fixture.records
_ACTOR, _AGENTS, _WORKSPACE = fixture._ACTOR, fixture._AGENTS, fixture._WORKSPACE


def _review(*, platform=None):
    return acp.select_bulk(tenant=_WORKSPACE, verb="resume", actor=_ACTOR, platform=platform)


def _resume(selection):
    return acp.bulk_action(selection, verb="resume", actor=_ACTOR)


def _pause(*principals):
    for principal in principals:
        assert acp.suspend(principal, actor=_ACTOR, reason="Review fixture pause").ok


def _resumed(audit):
    return [principal for verb, principal, actor, ok, *_tail in audit if verb == "resume" and actor == _ACTOR and ok]


def test_fleet_resume_only_reviews_actual_ordinary_pauses_and_is_not_interchangeable(records):
    registry, audit = records
    ordinary, protected, gateway = _AGENTS
    _pause(ordinary, gateway)
    assert acp.contain(protected, actor=_ACTOR, reason="Separate protected incident").ok
    assert external_agents.contain(gateway.removeprefix("agent:"))
    agent_trust.put_agent({"id": "trust-only-flag", "direction": "both", "revoked": True})
    before = audit[:]
    selected = _review()
    assert selected.principals == (ordinary,)
    assert selected.to_dict()["verb"] == "resume"
    assert set(selected.to_dict()) == {"schema", "tenant", "platform", "principals", "snapshot_sha256",
                                      "captured_at", "verb"}
    assert audit == before  # Reviewing, then declining, writes no action or success audit.

    legacy = acp.select_bulk(tenant=_WORKSPACE)
    assert "verb" not in legacy.to_dict()
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _resume(legacy)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(selected, verb="resume", actor="user:different-responder")
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(selected, verb="release", actor=_ACTOR)
    assert audit == before

    prior = registry.revoked()
    assert _resume(selected).ok
    assert _resumed(audit) == [ordinary]
    assert ordinary not in registry.revoked()
    assert registry.revoked()[protected] == prior[protected]
    assert registry.revoked()[gateway] == prior[gateway]
    assert external_agents.containment_state(gateway.removeprefix("agent:")) is True
    assert agent_trust.lookup("trust-only-flag").revoked
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _resume(selected)


def test_config_pinned_revocation_cannot_be_reviewed_or_restored(records, tmp_path, monkeypatch):
    registry, audit = records
    pinned, another, _unused = _AGENTS
    _pause(pinned, another)
    selected = _review()
    configuration = tmp_path / "fixture.toml"
    configuration.write_text('[[agent_trust.agents]]\nid = "desk-a"\ndirection = "both"\nrevoked = true\n')
    configuration.chmod(0o600)
    monkeypatch.setenv("MAVERICK_CONFIG", str(configuration))
    config.reset_config_cache()
    assert _review().principals == (another,)
    before, revoked_before = audit[:], registry.revoked()
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _resume(selected)
    assert audit == before and registry.revoked() == revoked_before


def test_fresh_review_cannot_adopt_an_independent_admin_block_as_a_pause(records):
    registry, audit = records
    first, blocked, third = _AGENTS
    _pause(*_AGENTS)
    earlier = _review()
    assert earlier.principals == _AGENTS

    # The independent Trust-page write invalidates ordinary control reviews.
    name = blocked.removeprefix("agent:")
    with registry.containment_authority(blocked):
        external_agents.advance_control_generation(name)
        assert agent_trust.set_revoked(name, True)
    before = audit[:]
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _resume(earlier)
    assert audit == before
    assert _review().principals == (first, third)
    _pause(blocked)  # A later restrictive request cannot take over that hold.
    assert _review().principals == (first, third)
    assert _resume(_review()).ok and _resumed(audit) == [first, third]
    assert agent_trust.lookup(name).revoked and blocked in registry.revoked()


@pytest.mark.parametrize("change", ["same-visible-enrollment", "same-clock-native-pause"])
def test_whole_group_becomes_stale_when_same_visible_target_is_replaced(records, change):
    registry, audit = records
    first, another, _third = _AGENTS
    native = "user:ordinary-fixture"
    _pause(first, another, native)
    selected = _review()
    if change == "same-visible-enrollment":
        with external_agents._sidecar_locked():
            sidecar = external_agents._load_sidecar(strict=True)
            sidecar["desk-b"]["enrollment_generation"] = "a" * 32
            external_agents._save_sidecar(sidecar)
    else:
        earlier = registry.revoked()[native]
        assert not earlier.protected and not earlier.generation
        assert registry.unrevoke(native)
        later = registry.revoke(native, reason=earlier.reason, now=earlier.revoked_at)
        assert not later.generation and later != earlier
    assert _review().principals == selected.principals
    before, saved = audit[:], registry.revoked()
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _resume(selected)
    assert audit == before and registry.revoked() == saved


@pytest.mark.parametrize("change", ["ordinary", "protected", "trust"])
def test_middle_target_changes_at_writer_and_exact_siblings_resume(records, monkeypatch, change):
    registry, audit = records
    first, changed, third = _AGENTS
    name = changed.removeprefix("agent:")
    _pause(*_AGENTS)
    selected = _review(platform="custom")
    pause = registry.revoked()[changed]
    control_before = external_agents.find_enrollment(name)["control_generation"]
    clear = registry.unrevoke
    changed_record = []

    def strict_write(principal, **kwargs):
        if principal == changed:
            assert first not in registry.revoked()
            if change == "ordinary":
                assert clear(changed)
                registry.revoke(changed, reason=pause.reason, now=pause.revoked_at)
            elif change == "protected":
                parent = "agent:independent-parent"
                registry.revoke_subtree(parent, {parent: [changed]}, reason="New incident", protected=True)
            else:
                agent_trust.put_agent({"id": name, "direction": "both", "max_risk": "low", "revoked": True})
            changed_record.append(registry.revoked()[changed])
        return clear(principal, **kwargs)

    monkeypatch.setattr(registry, "unrevoke", strict_write)
    result = _resume(selected)
    assert not result.ok and result.audit_written
    assert [(row.principal, row.ok) for row in result.results] == [(first, True), (changed, False), (third, True)]
    assert result.results[1].code == "stale_selection" and result.results[1].audit_written
    revocation.reset_shared()
    saved = revocation.shared().revoked()
    assert saved[changed] == changed_record[0] and first not in saved and third not in saved
    assert external_agents.find_enrollment(name)["control_generation"] == control_before
    assert agent_trust.lookup(name).revoked
    assert _resumed(audit) == [first, third]


def test_missing_leaf_audit_stops_before_a_second_resume(records, monkeypatch):
    registry, audit = records
    first, second, _third = _AGENTS
    _pause(first, second)
    selected = _review()
    original = acp._audit

    def fail_first(verb, principal, *args, **kwargs):
        if verb == "resume" and principal == first:
            return False
        return original(verb, principal, *args, **kwargs)

    monkeypatch.setattr(acp, "_audit", fail_first)
    with pytest.raises(AuditRefused):
        _resume(selected)
    assert first not in registry.revoked() and second in registry.revoked()
    assert agent_trust.lookup("desk-b").revoked
    assert _resumed(audit) == []


def test_uncertain_pause_write_restores_restrictive_trust_after_guarded_compare(records, monkeypatch):
    registry, audit = records
    first, second, _third = _AGENTS
    _pause(first, second)
    selected = _review()
    ordinary = registry.revoked()[first]
    write = registry._write
    observed_dependencies = []

    def fail_once(data):
        if first not in data and not observed_dependencies:
            observed_dependencies.append(agent_trust.lookup("desk-a").revoked)
            raise OSError("fixture write could not be confirmed")
        return write(data)

    monkeypatch.setattr(registry, "_write", fail_once)
    result = _resume(selected)
    assert not result.ok and result.results[0].code == "dependency_unavailable"
    assert [member.principal for member in result.results] == [first]
    assert observed_dependencies == [False]  # Restore ran before the ambiguous write.
    assert registry.revoked()[first] == ordinary
    assert agent_trust.lookup("desk-a").revoked
    assert second in registry.revoked() and agent_trust.lookup("desk-b").revoked
    assert _resumed(audit) == []


def test_legacy_blank_ordinary_revision_is_readable_and_individual_resume_remains_compatible(records):
    registry, _audit = records
    native, direct = "user:legacy-pause", _AGENTS[0]
    registry._write({native: revocation.Revocation(native, 1.0, "Old saved pause")})
    revocation.reset_shared()
    assert revocation.shared().revoked()[native].generation == ""
    assert _review().principals == (native,)
    assert _resume(_review()).ok
    _pause(direct)
    assert acp.resume(direct, actor=_ACTOR).ok
    assert not revocation.shared().revoked()
