"""Expiry audit acknowledgments are exact and durable across attempts."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager

import pytest

from maverick import audit, compliance_profiles
from maverick.audit import signing, writer
from maverick.audit.events import AuditEvent

_KIND = "external_run_expiry_recorded"
_EVENT_ID = "a9" * 32


def _event(ts=101.0, *, agent="external_agents", goal=3, **overrides):
    payload = {"external_agent": "agent-one", "live_expiry_event_id": _EVENT_ID, "occurred_at": 100.0}
    return AuditEvent(ts=ts, kind=_KIND, agent=agent, goal_id=goal, payload={**payload, **overrides})


def _sink(path, monkeypatch, *, signed):
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(path.parent, sign=signed)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    monkeypatch.setattr(signing, "_today_utc", lambda: path.stem)
    return sink


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("signed", [False, True])
def test_public_expiry_event_has_one_exact_retained_row_across_days(tmp_path, monkeypatch, signed):
    before = tmp_path / "2026-08-29.ndjson"
    after = tmp_path / "2026-08-30.ndjson"
    original = _sink(before, monkeypatch, signed=signed)
    monkeypatch.setattr(writer, "default_audit_log", lambda: original)
    kind = audit.EventKind.EXTERNAL_RUN_EXPIRY_RECORDED
    assert kind == _KIND
    assert audit.audit_event(kind, agent="external_agents", goal_id=3, external_agent="agent-one",
                             live_expiry_event_id=_EVENT_ID, occurred_at=100.0) is True
    retry = _sink(after, monkeypatch, signed=signed)
    assert retry.record(_event(102.0)) is True
    assert retry.record(_event(103.0, goal=4)) is False
    assert retry.record(_event(104.0, external_agent="agent-two")) is False
    assert retry.record(_event(105.0, occurred_at=100.1)) is False
    row, = _rows(before)
    exact = _event(row["ts"]).to_dict()
    assert {key: row[key] for key in exact} == exact
    assert row.keys() - exact.keys() == ({"hash", "prev_hash", "sig", "key_id"} if signed else set())
    assert _rows(after) == []
    if signed:
        assert signing.verify_chain(before) == []


@pytest.mark.parametrize("fields", [
    {"agent": "system"}, {"goal": True}, {"goal": 0}, {"goal": 1.0},
    {"external_agent": "wrong/agent"}, {"live_expiry_event_id": None},
    {"live_expiry_event_id": "A9" * 32}, {"live_expiry_event_id": "a" * 63},
    {"occurred_at": 0.0}, {"occurred_at": float("inf")}, {"occurred_at": float("nan")},
    {"occurred_at": True}, {"request_body": "do not retain"},
])
def test_invalid_expiry_event_never_appends(tmp_path, monkeypatch, fields):
    path = tmp_path / "2026-08-29.ndjson"
    assert _sink(path, monkeypatch, signed=False).record(_event(**fields)) is False
    assert _rows(path) == []


def test_public_expiry_cannot_inherit_an_unrelated_current_goal(tmp_path, monkeypatch):
    path = tmp_path / "2026-08-29.ndjson"
    sink = _sink(path, monkeypatch, signed=False)
    monkeypatch.setattr(writer, "default_audit_log", lambda: sink)
    token = writer._current_goal.set(3)
    try:
        assert audit.audit_event(_KIND, agent="external_agents", external_agent="agent-one",
                                 live_expiry_event_id=_EVENT_ID, occurred_at=100.0) is False
    finally:
        writer._current_goal.reset(token)
    assert _rows(path) == []


@pytest.mark.parametrize("signed", [False, True])
def test_expiry_guard_is_strict_and_disjoint_from_admission_and_finish(tmp_path, monkeypatch, signed):
    path = tmp_path / "2026-08-29.ndjson"
    sink = _sink(path, monkeypatch, signed=signed)
    original = writer.cross_process_lock
    calls = []

    @contextmanager
    def observe(target, *, strict=False, **kwargs):
        if target.name.startswith(".governed-"):
            calls.append((target.name, strict))
            raise OSError("fixture identity gate is unavailable")
        with original(target, strict=strict, **kwargs):
            yield

    monkeypatch.setattr(writer, "cross_process_lock", observe)
    assert sink.record(_event()) is False
    assert calls == [(".governed-live-run-expiry", True)]
    assert _rows(path) == []


def test_current_and_saved_signing_requirements_cannot_downgrade(tmp_path, monkeypatch):
    before = tmp_path / "2026-08-29.ndjson"
    after = tmp_path / "2026-08-30.ndjson"
    local = _sink(before, monkeypatch, signed=False)
    assert local.record(_event()) is True
    monkeypatch.setattr(writer, "default_audit_log", lambda: local)
    with pytest.raises(audit.AuditRefused, match="signing is disabled"):
        audit.audit_event(_KIND, agent="external_agents", goal_id=3, external_agent="agent-one",
                          live_expiry_event_id=_EVENT_ID, occurred_at=100.0, _require_signed=True)

    monkeypatch.setattr(compliance_profiles, "requires_floor", lambda key: key == compliance_profiles.FLOOR_AUDIT_LOG)
    with pytest.raises(audit.AuditRefused, match="signing is disabled"):
        local.record(_event(102.0))
    assert _sink(after, monkeypatch, signed=True).record(_event(103.0)) is False
    assert len(_rows(before)) == 1 and _rows(after) == []


@pytest.mark.parametrize("ordinary_fallback_first", [False, True])
def test_configured_signing_survives_optional_dependency_failure(tmp_path, monkeypatch, ordinary_fallback_first):
    path = tmp_path / "2026-08-29.ndjson"
    sink = _sink(path, monkeypatch, signed=True)

    def unavailable(_path):
        raise ImportError("fixture crypto support missing")

    monkeypatch.setattr(signing, "AuditSigner", unavailable)
    if ordinary_fallback_first:
        ordinary = AuditEvent(ts=99.0, kind=audit.EventKind.EXTERNAL_RUN_STARTED, goal_id=3)
        assert sink.record(ordinary) is True
        assert sink.signing_enabled is False
    with pytest.raises(audit.AuditRefused):
        sink.record(_event())
    assert sink.live_expiry_signing_required is True
    assert sink.signing_enabled is not ordinary_fallback_first
    with pytest.raises(audit.AuditRefused):
        sink.record(_event(102.0))
    assert all(row["kind"] != _KIND for row in _rows(path))


@pytest.mark.parametrize("signed", [False, True])
def test_unconfirmed_flush_recovers_only_after_retained_evidence_is_reflushed(tmp_path, monkeypatch, signed):
    before = tmp_path / "2026-08-29.ndjson"
    after = tmp_path / "2026-08-30.ndjson"
    original = _sink(before, monkeypatch, signed=signed)
    target = before.stat()
    real_fsync = os.fsync
    attempts = []

    def refused(fd):
        if os.path.samestat(os.fstat(fd), target):
            attempts.append(True)
            raise OSError("fixture flush unavailable")
        real_fsync(fd)

    with monkeypatch.context() as fault:
        fault.setattr(os, "fsync", refused)
        assert original.record(_event()) is False
        retry = _sink(after, monkeypatch, signed=signed)
        assert retry.record(_event(102.0)) is False
        assert len(attempts) == 2
    assert retry.record(_event(103.0)) is True
    assert len(_rows(before)) == 1 and _rows(after) == []


@pytest.mark.parametrize("damage", ["signature", "torn", "extra field"])
def test_retained_expiry_must_be_exact_and_signed_evidence_must_still_verify(tmp_path, monkeypatch, damage):
    before = tmp_path / "2026-08-29.ndjson"
    after = tmp_path / "2026-08-30.ndjson"
    assert _sink(before, monkeypatch, signed=damage == "signature").record(_event()) is True
    record, = _rows(before)
    if damage == "signature":
        record["sig"] = "00" * 64
    elif damage == "extra field":
        record["unexpected"] = True
    changed = json.dumps(record) + ("" if damage == "torn" else "\n")
    before.write_text(changed, encoding="utf-8")
    assert _sink(after, monkeypatch, signed=False).record(_event(102.0)) is False
    assert before.read_text(encoding="utf-8") == changed and _rows(after) == []


def test_signed_rollover_reproves_receipt_after_releasing_the_identity_guard(tmp_path, monkeypatch):
    before = tmp_path / "2026-08-29.ndjson"
    after = tmp_path / "2026-08-30.ndjson"
    original = _sink(before, monkeypatch, signed=True)
    retry = _sink(after, monkeypatch, signed=True)
    identity_gate = writer._governed_identity_lock
    in_gap = False

    def rotate():
        assert original._lock.locked()
        return after if in_gap else before

    def anchored(path, *_args, **_kwargs):
        assert path == before, "The rolled attempt must prove the retained receipt before appending"
        return False

    @contextmanager
    def competitor(directory, identity):
        nonlocal in_gap
        with identity_gate(directory, identity):
            assert not original._lock.locked()
            yield
        if not in_gap:
            in_gap = True
            assert retry.record(_event(102.0)) is True

    monkeypatch.setattr(original, "_rotate_if_needed", rotate)
    monkeypatch.setattr(original, "_strict_append", anchored)
    monkeypatch.setattr(writer, "_governed_identity_lock", competitor)
    assert original.record(_event()) is True
    assert _rows(before) == []
    row, = _rows(after)
    assert row["ts"] == 102.0 and signing.verify_chain(after) == []
