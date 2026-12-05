"""Outside-agent start admission records are exact, durable evidence."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager

import pytest

from maverick import compliance_profiles
from maverick.audit import signing, writer
from maverick.audit.events import AuditEvent, EventKind

_KIND = "external_run_start_admission_recorded"
_ID = "a3" * 32
_DAY = "2026-08-29"
_NEXT_DAY = "2026-08-30"


def _event(ts=101.0, *, goal=3, **overrides):
    payload = {"external_agent": "agent-one", "live_start_event_id": _ID, "occurred_at": 100.0}
    payload.update(overrides)
    return AuditEvent(ts=ts, kind=_KIND, agent="external_agents", goal_id=goal, payload=payload)


def _sink(path, monkeypatch, *, signed):
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(path.parent, sign=signed)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    monkeypatch.setattr(signing, "_today_utc", lambda: path.stem)
    return sink


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("signed", [False, True])
def test_admission_replays_the_exact_event_across_days(tmp_path, monkeypatch, signed):
    first = tmp_path / f"{_DAY}.ndjson"
    second = tmp_path / f"{_NEXT_DAY}.ndjson"
    assert _sink(first, monkeypatch, signed=signed).record(_event()) is True
    retry = _sink(second, monkeypatch, signed=signed)
    assert retry.record(_event(102.0)) is True
    assert retry.record(_event(103.0, goal=4)) is False
    assert retry.record(_event(104.0, occurred_at=100.1)) is False
    row, = _rows(first)
    assert row["kind"] == EventKind.EXTERNAL_RUN_START_ADMISSION_RECORDED
    assert row["kind"] != EventKind.EXTERNAL_RUN_STARTED
    assert row["goal_id"] == 3 and row["occurred_at"] == 100.0 and row["ts"] == 101.0
    assert row["live_start_event_id"] == _ID and row["external_agent"] == "agent-one"
    assert ("sig" in row) is signed
    assert _rows(second) == []
    if signed:
        assert signing.verify_chain(first) == []


@pytest.mark.parametrize("fields", [
    {"live_start_event_id": None}, {"live_start_event_id": "a" * 63},
    {"live_start_event_id": "AA" * 32}, {"external_agent": "wrong/agent"},
    {"external_agent": None}, {"occurred_at": float("nan")}, {"occurred_at": True},
    {"occurred_at": 0.0}, {"goal": False}, {"goal": 0}, {"request_body": "must not be logged"},
])
def test_bad_admission_fields_do_not_append(tmp_path, monkeypatch, fields):
    path = tmp_path / f"{_DAY}.ndjson"
    sink = _sink(path, monkeypatch, signed=False)
    assert sink.record(_event(**fields)) is False
    assert _rows(path) == []


def test_admission_without_identity_does_not_append(tmp_path, monkeypatch):
    path = tmp_path / f"{_DAY}.ndjson"
    event = _event()
    event.payload.pop("live_start_event_id")
    assert _sink(path, monkeypatch, signed=False).record(event) is False
    assert _rows(path) == []


@pytest.mark.parametrize("signed", [False, True])
def test_admission_guard_is_strict_and_separate_from_live_finish(tmp_path, monkeypatch, signed):
    path = tmp_path / f"{_DAY}.ndjson"
    sink = _sink(path, monkeypatch, signed=signed)
    attempts = []
    lock = writer.cross_process_lock

    @contextmanager
    def checked(target, *, strict=False, **kwargs):
        if target.name.startswith(".governed-"):
            attempts.append((target.name, strict))
            raise OSError("owned lock is unavailable")
        with lock(target, strict=strict, **kwargs):
            yield

    monkeypatch.setattr(writer, "cross_process_lock", checked)
    assert sink.record(_event()) is False
    assert len(attempts) == 1 and attempts[0][1] is True
    assert attempts[0][0] != ".governed-audit-idempotency"
    assert _rows(path) == []


def test_required_signing_does_not_accept_unsigned_start_evidence(tmp_path, monkeypatch):
    first = tmp_path / f"{_DAY}.ndjson"
    second = tmp_path / f"{_NEXT_DAY}.ndjson"
    assert _sink(first, monkeypatch, signed=False).record(_event()) is True
    strict = _sink(second, monkeypatch, signed=True)
    assert strict.record_strict_signed(_event(102.0)) is False
    assert _rows(second) == []


def test_local_unsigned_posture_cannot_acknowledge_a_tampered_signed_admission(tmp_path, monkeypatch):
    first = tmp_path / f"{_DAY}.ndjson"
    second = tmp_path / f"{_NEXT_DAY}.ndjson"
    assert _sink(first, monkeypatch, signed=True).record(_event()) is True
    row, = _rows(first)
    row["sig"] = "0" * 128
    first.write_text(json.dumps(row) + "\n", encoding="utf-8")
    assert _sink(second, monkeypatch, signed=False).record(_event(102.0)) is False
    assert _rows(second) == []


def test_current_compliance_floor_refuses_a_previously_unsigned_writer(tmp_path, monkeypatch):
    path = tmp_path / f"{_DAY}.ndjson"
    sink = _sink(path, monkeypatch, signed=False)
    monkeypatch.setattr(compliance_profiles, "requires_floor", lambda floor: floor == compliance_profiles.FLOOR_AUDIT_LOG)
    with pytest.raises(writer.AuditWriteRefused, match="signing is disabled"):
        sink.record(_event())
    assert _rows(path) == []


@pytest.mark.parametrize("signed", [False, True])
def test_admission_reflushes_retained_evidence_before_acknowledging(tmp_path, monkeypatch, signed):
    first = tmp_path / f"{_DAY}.ndjson"
    second = tmp_path / f"{_NEXT_DAY}.ndjson"
    original = _sink(first, monkeypatch, signed=signed)
    assert original.record(_event()) is True
    retry = _sink(second, monkeypatch, signed=signed)
    target = first.stat()
    fsync = os.fsync
    attempts = []

    def unavailable(fd):
        if os.path.samestat(os.fstat(fd), target):
            attempts.append(True)
            raise OSError("fixture flush not confirmed")
        fsync(fd)

    with monkeypatch.context() as fault:
        fault.setattr(os, "fsync", unavailable)
        assert retry.record(_event(102.0)) is False
        assert attempts == [True]
    assert retry.record(_event(103.0)) is True
    assert len(_rows(first)) == 1 and _rows(second) == []


def test_signed_rollover_rechecks_evidence_after_releasing_the_identity_guard(tmp_path, monkeypatch):
    old_day = tmp_path / f"{_DAY}.ndjson"
    new_day = tmp_path / f"{_NEXT_DAY}.ndjson"
    first = _sink(old_day, monkeypatch, signed=True)
    other = _sink(new_day, monkeypatch, signed=True)
    gate = writer._governed_identity_lock
    in_gap = False
    looked_up = []

    def rotate():
        assert first._lock.locked()
        chosen = new_day if in_gap else old_day
        looked_up.append(chosen)
        return chosen

    def anchored(path, signer, payload, **kwargs):
        assert path == old_day, "Fresh retry must acknowledge the other exact retained event"
        return False

    @contextmanager
    def competitor(directory, identity):
        nonlocal in_gap
        with gate(directory, identity):
            assert not first._lock.locked()
            yield
        if not in_gap:
            in_gap = True
            assert other.record(_event(102.0)) is True

    monkeypatch.setattr(first, "_rotate_if_needed", rotate)
    monkeypatch.setattr(first, "_strict_append", anchored)
    monkeypatch.setattr(writer, "_governed_identity_lock", competitor)
    assert first.record(_event()) is True
    assert looked_up == [old_day, new_day]
    assert _rows(old_day) == []
    row, = _rows(new_day)
    assert row["ts"] == 102.0 and signing.verify_chain(new_day) == []


@pytest.mark.parametrize("signed", [False, True])
def test_torn_segment_cannot_acknowledge_retained_admission(tmp_path, monkeypatch, signed):
    path = tmp_path / f"{_DAY}.ndjson"
    sink = _sink(path, monkeypatch, signed=signed)
    assert sink.record(_event()) is True
    torn = path.read_bytes().removesuffix(b"\n")
    path.write_bytes(torn)
    assert sink.record(_event(102.0)) is False
    assert sink.record(_event(103.0, live_start_event_id="c1" * 32)) is False
    assert path.read_bytes() == torn
