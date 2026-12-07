"""Timeboxed isolation must not repaint or clear a different incident."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from threading import Event

import pytest

from maverick import agent_control_plane as acp
from maverick import agent_trust, config, external_agents, revocation

_FIRST = "agent:fixture"
_SECOND = "agent:other-fixture"


@pytest.fixture(params=["sqlite", "postgres"])
def records(request, tmp_path, monkeypatch):
    if request.param == "postgres":
        request.getfixturevalue("records_in_postgres")
    else:
        monkeypatch.setenv("MAVERICK_WORLD_BACKEND", "sqlite")
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONTROL_PLANE", "1")
    monkeypatch.delenv("MAVERICK_CONFIG", raising=False)
    monkeypatch.setenv("MAVERICK_TENANT", "timebox-fixture")
    config.reset_config_cache()
    revocation.reset_shared()
    for principal in (_FIRST, _SECOND):
        agent_trust.put_agent({"id": principal.removeprefix("agent:"), "direction": "both"})
    with external_agents._sidecar_locked():
        external_agents._save_sidecar({
            principal.removeprefix("agent:"): {"contained": False, "denials": []}
            for principal in (_FIRST, _SECOND)
        })
    seen = []

    def audit(verb, principal, actor, ok, detail, **extra):
        seen.append((verb, principal, actor, ok, detail, extra))
        return True

    monkeypatch.setattr(acp, "_audit", audit)
    yield revocation.shared(), seen
    config.reset_config_cache()
    revocation.reset_shared()


def _arm(principal=_FIRST, *, key="fixture-timebox", seconds=30):
    return acp.contain_timeboxed(
        principal, reason="Temporary fixture investigation", actor="operator",
        idempotency_key=key, release_after_seconds=seconds,
    )


def _saved(principal=_FIRST):
    return next(row for row in acp.timeboxed_containments() if row["principal"] == principal)


def _expire_claim():
    acp._update_timebox(_saved()["idempotency_sha256"], lambda row: row.update(lease_until=0.0))


def _audit_count(seen, verb, principal=_FIRST, *, ok=True):
    return sum(row[:2] == (verb, principal) and row[3] is ok for row in seen)


def test_new_protected_isolation_between_arm_read_and_write_remains_untouched(records, monkeypatch):
    registry, seen = records
    initial = registry.revoke(_FIRST, reason="Ordinary pause")
    assert not initial.protected
    original_contain = acp.contain
    replacement = []

    def newer_incident(principal, **kwargs):
        registry.revoke_subtree(
            "agent:parent-fixture", {"agent:parent-fixture": [principal]},
            protected=True, reason="Independent protective incident",
        )
        replacement.append(registry.revoked()[principal])
        return original_contain(principal, **kwargs)

    monkeypatch.setattr(acp, "contain", newer_incident)
    result = _arm()
    assert result.status == "superseded" and result.result.code == "superseded"
    assert not result.result.ok and result.result.audit_written
    assert registry.revoked()[_FIRST] == replacement[0]
    assert agent_trust.lookup("fixture").revoked is False
    assert external_agents.containment_state("fixture") is False
    assert _saved()["status"] == "superseded"
    assert acp.sweep_timeboxed_releases(now=result.release_at + 1) == []
    assert _arm().result.code == "superseded"
    assert len(replacement) == 1
    assert _audit_count(seen, "contain") == 0
    assert _audit_count(seen, "timebox-contain", ok=False) == 1


def test_stale_due_release_preserves_new_generation_and_keeps_sweeping(records, monkeypatch):
    registry, seen = records
    first = _arm()
    second = _arm(_SECOND, key="second-fixture-timebox", seconds=60)
    assert first.status == second.status == "scheduled"
    assert acp.sweep_timeboxed_releases(now=first.release_at - 1) == []
    original_release = acp.release
    replacement = []

    def newer_incident(principal, **kwargs):
        if principal == _FIRST:
            registry.revoke_subtree(
                "agent:parent-fixture", {"agent:parent-fixture": [principal]},
                protected=True, reason="Independent later incident",
            )
            replacement.append(registry.revoked()[principal])
        return original_release(principal, **kwargs)

    monkeypatch.setattr(acp, "release", newer_incident)
    results = acp.sweep_timeboxed_releases(actor="sweeper", now=second.release_at + 1)
    assert [(row.principal, row.ok) for row in results] == [(_FIRST, False), (_SECOND, True)]
    assert results[0].code == "superseded" and results[0].audit_written
    assert results[1].audit_written
    revocation.reset_shared()  # Recover state from its persisted authority, not an in-memory cache.
    assert revocation.shared().revoked()[_FIRST] == replacement[0]
    assert agent_trust.lookup("fixture").revoked and external_agents.containment_state("fixture")
    assert _SECOND not in revocation.shared().revoked()
    assert not agent_trust.lookup("other-fixture").revoked
    assert external_agents.containment_state("other-fixture") is False
    assert (_saved()["status"], _saved(_SECOND)["status"]) == ("superseded", "released")
    assert acp.sweep_timeboxed_releases(now=second.release_at + 2) == []
    assert _audit_count(seen, "release") == _audit_count(seen, "timebox-release") == 0
    assert _audit_count(seen, "timebox-release", ok=False) == 1
    assert _audit_count(seen, "timebox-release", _SECOND) == 1
    assert "eligible for release" in first.result.detail


@pytest.mark.parametrize("replaced", [False, True])
def test_arming_recovery_recognizes_only_its_own_original_incident(records, monkeypatch, replaced):
    registry, seen = records

    def lost_schedule(*_args, **_kwargs):
        raise acp.ControlPlaneDependencyError("fixture schedule")

    with monkeypatch.context() as failure:
        failure.setattr(acp, "_finish_timebox", lost_schedule)
        lost = _arm()
    assert not lost.result.ok and lost.result.code == "schedule_unavailable"
    original = registry.revoked()[_FIRST]
    if replaced:
        # A separately recorded incident with the same display text is still
        # a different revocation. A retry must not take ownership of it.
        current = registry.revoke(_FIRST, reason=original.reason, protected=True, now=original.revoked_at + 1)
    else:
        current = original
    _expire_claim()
    found = _arm()
    assert found.operation_id == lost.operation_id and found.release_at == lost.release_at
    assert registry.revoked()[_FIRST] == current
    assert _audit_count(seen, "contain") == 1
    if replaced:
        assert not found.result.ok
        assert acp.sweep_timeboxed_releases(now=lost.release_at + 2) == []
        assert registry.revoked()[_FIRST] == current
    else:
        assert found.result.ok and found.result.code == "recovered"
        assert found.containment_generation == original.generation
        assert found.status == "scheduled"
        assert _arm().result.code == "idempotent_replay"


@pytest.mark.parametrize("ordinary_pause", [False, True])
def test_arming_retry_cannot_reisolate_after_original_was_ended(records, monkeypatch, ordinary_pause):
    registry, seen = records

    def lost_schedule(*_args, **_kwargs):
        raise acp.ControlPlaneDependencyError("fixture schedule")

    with monkeypatch.context() as failure:
        failure.setattr(acp, "_finish_timebox", lost_schedule)
        first = _arm()
    assert first.status == "arming" and registry.revoked()[_FIRST].protected
    assert acp.release(_FIRST, actor="another-admin").ok
    current = registry.revoke(_FIRST, reason="ordinary pause") if ordinary_pause else None
    _expire_claim()

    retried = _arm()
    assert retried.status == "superseded" and not retried.result.ok
    assert retried.operation_id == first.operation_id and retried.release_at == first.release_at
    assert registry.revoked().get(_FIRST) == current
    assert external_agents.containment_state("fixture") is False
    assert _audit_count(seen, "contain") == 1
    assert acp.sweep_timeboxed_releases(now=first.release_at + 1) == []


def test_arming_replay_cannot_replace_or_cancel_a_worker_still_applying(records, monkeypatch):
    registry, seen = records
    original_contain, original_reserve = acp.contain, acp._reserve_timebox
    reached_effect, resume_effect, retry_started, retry_reserved = Event(), Event(), Event(), Event()

    def contain(principal, **kwargs):
        reached_effect.set()
        assert resume_effect.wait(10)
        return original_contain(principal, **kwargs)

    def reserve(**kwargs):
        result = original_reserve(**kwargs)
        if retry_started.is_set():
            retry_reserved.set()
        return result

    def retry():
        retry_started.set()
        return _arm()

    monkeypatch.setattr(acp, "contain", contain)
    monkeypatch.setattr(acp, "_reserve_timebox", reserve)
    with ThreadPoolExecutor(max_workers=2) as pool:
        original = pool.submit(_arm)
        try:
            assert reached_effect.wait(10)
            _expire_claim()
            same_key = pool.submit(retry)
            assert retry_started.wait(10)
            assert not retry_reserved.wait(0.5)
        finally:
            resume_effect.set()
        first, replay = original.result(timeout=10), same_key.result(timeout=10)
    assert first.status == replay.status == "scheduled"
    assert replay.result.code == "idempotent_replay"
    assert first.operation_id == replay.operation_id
    assert registry.revoked()[_FIRST].generation == first.containment_generation
    assert _audit_count(seen, "contain") == 1


def test_expired_sweep_claim_cannot_overwrite_the_winning_terminal_record(records, monkeypatch):
    registry, seen = records
    staged = _arm()
    release = acp.release
    inside_replacement = False

    def replacement_claim(principal, **kwargs):
        nonlocal inside_replacement
        if not inside_replacement:
            inside_replacement = True
            winner = acp.sweep_timeboxed_releases(
                now=staged.release_at + acp._TIMEBOX_LEASE_SECONDS + 2, actor="winner",
            )
            assert winner[0].ok
        return release(principal, **kwargs)

    monkeypatch.setattr(acp, "release", replacement_claim)
    acp.sweep_timeboxed_releases(now=staged.release_at + 1, actor="older-worker")
    assert _FIRST not in registry.revoked()
    assert _saved()["status"] == "released"
    assert _audit_count(seen, "release") == _audit_count(seen, "timebox-release") == 1


@pytest.mark.parametrize("missing_audit", ["release", "timebox-release"])
def test_effectful_sweep_acknowledges_both_audit_events(records, monkeypatch, missing_audit):
    registry, _seen = records
    staged = _arm()
    audit = acp._audit

    def append(verb, *args, **kwargs):
        return verb != missing_audit and audit(verb, *args, **kwargs)

    monkeypatch.setattr(acp, "_audit", append)
    result, = acp.sweep_timeboxed_releases(now=staged.release_at + 1, actor="sweeper")
    assert result.ok and result.audit_written is False
    assert _FIRST not in registry.revoked() and _saved()["status"] == "released"
    assert acp.sweep_timeboxed_releases(now=staged.release_at + 2) == []
