"""Immediate and scheduled Fleet Isolate must match one exact reviewed plan."""
from __future__ import annotations

import dataclasses

import pytest

from maverick import agent_control_plane as acp
from maverick import agent_trust, external_agents, revocation
from maverick.audit import AuditRefused
from tests.new import test_fleet_release_binding as fixture

records = fixture.records
_ACTOR, _AGENTS, _WORKSPACE = fixture._ACTOR, fixture._AGENTS, fixture._WORKSPACE
_REASON = "Isolate this active work for fixture review"
_KEY = "fleet-isolate-fixture-exact-key"


def _review(*, reason=_REASON, seconds=None, key=None):
    return acp.select_bulk(
        tenant=_WORKSPACE, platform="custom", verb="contain", actor=_ACTOR, reason=reason,
        release_after_seconds=seconds, idempotency_key=key,
    )


def _apply(selection, *, reason=_REASON, seconds=None, key=None, actor=_ACTOR):
    return acp.bulk_action(
        selection, verb="contain", actor=actor, reason=reason,
        release_after_seconds=seconds, idempotency_key=key,
    )


def _block(registry, principal):
    with registry.containment_authority(principal):
        agent_id = principal.removeprefix("agent:")
        external_agents.advance_control_generation(agent_id)
        assert agent_trust.set_revoked(agent_id, True)


def test_contain_review_binds_reason_actor_mode_duration_and_key_before_writes(records):
    registry, audit = records
    first, blocked, third = _AGENTS
    _block(registry, blocked)
    immediate = _review(reason=f" {_REASON} ")
    scheduled = _review(seconds=60, key=_KEY)
    assert immediate.principals == scheduled.principals == (first, third)
    assert scheduled.to_dict()["verb"] == "contain"
    assert immediate.snapshot_sha256 != scheduled.snapshot_sha256
    assert _KEY not in str(scheduled.to_dict()) and _REASON not in str(scheduled.to_dict())

    generic = acp.select_bulk(tenant=_WORKSPACE, platform="custom")
    for selection, options in (
        (generic, {}), (generic, {"seconds": 60, "key": _KEY}),
        (immediate, {"seconds": 60, "key": _KEY}), (immediate, {"reason": "An unrelated reason"}),
        (scheduled, {}), (scheduled, {"seconds": 61, "key": _KEY}),
        (scheduled, {"seconds": 60, "key": "other-root-key"}),
        (scheduled, {"seconds": 60, "key": _KEY, "actor": "user:unrelated-admin"}),
    ):
        with pytest.raises(acp.ControlPlaneStaleSelection):
            _apply(selection, **options)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        acp.bulk_action(immediate, verb="suspend", actor=_ACTOR, reason=_REASON)
    assert registry.revoked() == {} and acp.timeboxed_containments() == [] and audit == []

    result = _apply(immediate)
    assert result.ok and result.audit_written
    assert [(row.principal, row.release_scheduled) for row in result.results] == [(first, False), (third, False)]
    assert set(registry.revoked()) == {first, third} and all(row.protected for row in registry.revoked().values())
    assert agent_trust.lookup("desk-b").revoked and acp.timeboxed_containments() == []
    assert [row[4] for row in audit if row[0] == "contain" and row[3]] == [_REASON, _REASON]


@pytest.mark.parametrize("mode", [
    "immediate", "scheduled-before-reservation", "scheduled-after-reservation", "protected-after-reservation",
])
def test_changed_middle_target_is_retained_while_other_exact_targets_isolate(records, monkeypatch, mode):
    registry, audit = records
    first, changed, third = _AGENTS
    timed = mode != "immediate"
    options = {"seconds": 60, "key": _KEY} if timed else {}
    selected = _review(**options)
    preserved_sidecar = []

    def replace_target():
        assert registry.revoked()[first].protected
        if mode == "protected-after-reservation":
            registry.revoke(changed, reason="New independent protection", protected=True)
        else:
            _block(registry, changed)
        preserved_sidecar.append((registry.revoked().get(changed), external_agents.find_enrollment("desk-b")))

    if mode == "scheduled-before-reservation":
        append = acp._audit

        def after_first(verb, principal, actor, ok, detail, **extra):
            if verb == "timebox-contain" and principal == first and ok:
                replace_target()
            return append(verb, principal, actor, ok, detail, **extra)

        monkeypatch.setattr(acp, "_audit", after_first)
    else:
        revoke_subtree = registry.revoke_subtree

        def before_write(principal, edges, **kwargs):
            if principal == changed:
                replace_target()
            return revoke_subtree(principal, edges, **kwargs)

        monkeypatch.setattr(registry, "revoke_subtree", before_write)

    result = _apply(selected, **options)
    assert not result.ok and result.audit_written
    assert [(row.principal, row.ok, row.release_scheduled) for row in result.results] == [
        (first, True, timed), (changed, False, False), (third, True, timed),
    ]
    assert result.results[1].code == "stale_selection" and result.results[1].audit_written
    revocation.reset_shared()
    saved = revocation.shared().revoked()
    assert {first, third} <= set(saved)
    assert (saved.get(changed), external_agents.find_enrollment("desk-b")) == preserved_sidecar[0]
    assert agent_trust.lookup("desk-b").revoked is (mode != "protected-after-reservation")
    assert not external_agents.containment_state("desk-b")
    assert [row[1] for row in audit if row[0] == "contain" and row[3]] == [first, third]

    schedules = {row["principal"]: row for row in acp.timeboxed_containments()}
    if not timed:
        assert schedules == {}
    else:
        assert schedules[first]["status"] == schedules[third]["status"] == "scheduled"
        if mode == "scheduled-before-reservation":
            assert changed not in schedules
        else:
            assert schedules[changed]["status"] == "superseded" and not schedules[changed]["generation"]
        due = acp.sweep_timeboxed_releases(now=max(row["release_at"] for row in schedules.values()) + 1)
        assert {row.principal for row in due} == {first, third}
        assert revocation.shared().revoked().get(changed) == preserved_sidecar[0][0]
        assert agent_trust.lookup("desk-b").revoked is (mode != "protected-after-reservation")


def test_exact_scheduled_retry_cannot_restart_an_ended_isolation_or_change_scope(records):
    registry, audit = records
    options = {"seconds": 60, "key": _KEY}
    selected = _review(**options)
    assert _apply(selected, **options).ok
    schedules = acp.timeboxed_containments()
    current = registry.revoked()
    successful_isolations = [row for row in audit if row[0] == "contain" and row[3]]
    repeated = _apply(selected, **options)
    assert repeated.ok and all(row.code == "idempotent_replay" and row.release_scheduled for row in repeated.results)
    assert registry.revoked() == current and acp.timeboxed_containments() == schedules
    assert [row for row in audit if row[0] == "contain" and row[3]] == successful_isolations
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(dataclasses.replace(selected, principals=selected.principals[:1]), **options)
    assert acp.release(_AGENTS[0], actor=_ACTOR).ok
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(selected, **options)
    assert _AGENTS[0] not in registry.revoked()
    assert [row for row in audit if row[0] == "contain" and row[3]] == successful_isolations


def test_existing_individual_timebox_still_sweeps_and_cannot_supply_fleet_proof(records):
    registry, _audit = records
    principal = _AGENTS[0]
    legacy = acp.contain_timeboxed(principal, reason=_REASON, release_after_seconds=60, idempotency_key=_KEY, actor=_ACTOR)
    assert legacy.result.ok and legacy.status == "scheduled"
    selection = _review(seconds=60, key=_KEY)
    assert principal not in selection.principals
    assert acp.sweep_timeboxed_releases(now=legacy.release_at - 1) == []
    result, = acp.sweep_timeboxed_releases(now=legacy.release_at + 1)
    assert result.ok and result.principal == principal and principal not in registry.revoked()


def test_timed_leaf_audit_failure_stops_before_next_reservation(records, monkeypatch):
    registry, _audit = records
    options = {"seconds": 60, "key": _KEY}
    selected = _review(**options)
    append = acp._audit

    def fail_first(verb, principal, *args, **kwargs):
        if verb == "timebox-contain" and principal == _AGENTS[0]:
            return False
        return append(verb, principal, *args, **kwargs)

    monkeypatch.setattr(acp, "_audit", fail_first)
    with pytest.raises(AuditRefused):
        _apply(selected, **options)
    assert set(registry.revoked()) == {_AGENTS[0]}
    wait, = acp.timeboxed_containments()
    assert (wait["principal"], wait["status"], wait["generation"]) == (_AGENTS[0], "arming", "")
    assert acp.sweep_timeboxed_releases(now=wait["release_at"] + 1) == []
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(selected, **options)
    assert set(registry.revoked()) == {_AGENTS[0]}


def test_due_fleet_release_rechecks_exact_owned_state_and_requires_external_proof(records):
    registry, audit = records
    first, held, missing_proof = _AGENTS
    options = {"seconds": 60, "key": _KEY}
    selected = _review(**options)
    assert _apply(selected, **options).ok
    original = registry.revoked()
    _block(registry, held)

    def remove_proof(state):
        for row in state["records"].values():
            if row["principal"] == missing_proof:
                row.pop("fleet_release_identity")

    acp._mutate_timebox_state(remove_proof)
    with pytest.raises(acp.ControlPlaneStaleSelection):
        _apply(selected, **options)
    due = max(row["release_at"] for row in acp.timeboxed_containments()) + 1
    results = {row.principal: row for row in acp.sweep_timeboxed_releases(now=due)}
    assert results[first].ok
    assert all(results[principal].code == "superseded" and not results[principal].ok
               for principal in (held, missing_proof))
    assert registry.revoked() == {principal: original[principal] for principal in (held, missing_proof)}
    assert [row[1] for row in audit if row[0] == "release" and row[3]] == [first]
    assert agent_trust.lookup("desk-b").revoked and agent_trust.lookup("desk-c").revoked
