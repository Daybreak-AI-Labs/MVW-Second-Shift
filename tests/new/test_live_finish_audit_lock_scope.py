"""Keep the live-finish identity gate separate from the ordinary audit sink."""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

from maverick.audit import signing, writer
from maverick.audit.events import AuditEvent, EventKind
from maverick.audit.signing import verify_chain
from tests.new import test_live_finish_audit_writer as audit_fixtures

_WAIT = 8


def _start():
    return AuditEvent(ts=99.0, kind=EventKind.EXTERNAL_RUN_STARTED,
                      agent="external_agents", goal_id=7)


def test_same_sink_start_appends_while_finish_waits_for_identity_gate(tmp_path, monkeypatch):
    path = tmp_path / "2026-08-29.ndjson"
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(tmp_path, sign=True)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    actual_gate = writer._governed_identity_lock
    parked, resume = threading.Event(), threading.Event()

    @contextmanager
    def delayed_gate(directory, identity):
        if identity is not None:
            parked.set()
            assert resume.wait(_WAIT)
        with actual_gate(directory, identity):
            yield

    monkeypatch.setattr(writer, "_governed_identity_lock", delayed_gate)
    with ThreadPoolExecutor(max_workers=2) as pool:
        finish = pool.submit(sink.record_strict_signed, audit_fixtures._event(101.0))
        try:
            assert parked.wait(_WAIT)
            # Checking the lock first makes the red baseline deterministic,
            # without treating an arbitrarily fast timeout as proof.
            assert not sink._lock.locked()
            assert pool.submit(sink.record, _start()).result(timeout=_WAIT) is True
            assert [row["kind"] for row in audit_fixtures._rows(path)] == [EventKind.EXTERNAL_RUN_STARTED]
        finally:
            resume.set()
        assert finish.result(timeout=_WAIT) is True

    assert [row["kind"] for row in audit_fixtures._rows(path)] == [
        EventKind.EXTERNAL_RUN_STARTED, EventKind.EXTERNAL_RUN_INGESTED,
    ]
    assert verify_chain(path) == []


def test_ordinary_start_waiting_on_finish_day_does_not_hold_shared_signer(tmp_path, monkeypatch):
    path = tmp_path / "2026-08-29.ndjson"
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(tmp_path, sign=True)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    with sink._lock:
        signer = sink._signer_for(path)
    assert signer is not None
    append = sink._strict_append
    writer_guard, signer_guard = writer.cross_process_lock, signing.cross_process_lock
    local = threading.local()
    day_held, start_trying_day, resume = threading.Event(), threading.Event(), threading.Event()

    def observe_strict(*args, **kwargs):
        local.strict_append = True
        try:
            return append(*args, **kwargs)
        finally:
            local.strict_append = False

    @contextmanager
    def park_inside_strict_day(target, *args, **kwargs):
        with writer_guard(target, *args, **kwargs):
            if target == path and getattr(local, "strict_append", False):
                day_held.set()
                assert resume.wait(_WAIT)
            yield

    @contextmanager
    def check_signer_before_ordinary_day(target, *args, **kwargs):
        if target == path and getattr(local, "ordinary", False):
            try:
                # Trip before waiting on the held day, so a lock inversion
                # reports an assertion and cannot hang this test.
                assert not signer._lock.locked(), "start waited for the day while holding its signer"
            finally:
                start_trying_day.set()
        with signer_guard(target, *args, **kwargs):
            yield

    monkeypatch.setattr(sink, "_strict_append", observe_strict)
    monkeypatch.setattr(writer, "cross_process_lock", park_inside_strict_day)
    monkeypatch.setattr(signing, "cross_process_lock", check_signer_before_ordinary_day)

    def ordinary():
        local.ordinary = True
        return sink.record(_start())

    with ThreadPoolExecutor(max_workers=2) as pool:
        finish = pool.submit(sink.record_strict_signed, audit_fixtures._event(101.0))
        try:
            assert day_held.wait(_WAIT)
            assert not sink._lock.locked()
            start = pool.submit(ordinary)
            assert start_trying_day.wait(_WAIT)
        finally:
            resume.set()
        assert finish.result(timeout=_WAIT) is True
        assert start.result(timeout=_WAIT) is True

    assert [row["kind"] for row in audit_fixtures._rows(path)] == [
        EventKind.EXTERNAL_RUN_INGESTED, EventKind.EXTERNAL_RUN_STARTED,
    ]
    assert verify_chain(path) == []


def test_rollover_rechecks_identity_after_an_exact_retry_in_the_gap(tmp_path, monkeypatch):
    old_day = tmp_path / "2026-08-29.ndjson"
    new_day = tmp_path / "2026-08-30.ndjson"
    for day in (old_day, new_day):
        writer._prepare_private_audit_file(day)
    first, retry = writer.AuditLog(tmp_path, sign=True), writer.AuditLog(tmp_path, sign=True)
    first_rotate = iter((old_day, new_day))
    first_append = first._strict_append
    attempted = []
    gate = writer._governed_identity_lock
    local = threading.local()
    at_gap, gap_or_done, resume = threading.Event(), threading.Event(), threading.Event()

    def rotate_first():
        assert not getattr(local, "held_identity", False), "rotation reacquired the sink under the identity gate"
        assert first._lock.locked()
        return next(first_rotate)

    def refuse_old_day(path, signer, payload, **kwargs):
        attempted.append(path)
        if path == old_day:
            # The selected day became anchored before the actual append.
            return False
        return first_append(path, signer, payload, **kwargs)

    @contextmanager
    def watch_gate(directory, identity):
        primary = getattr(local, "is_first", False)
        selected = first if primary else retry
        with gate(directory, identity):
            local.held_identity = True
            try:
                assert not selected._lock.locked()
                yield
            finally:
                local.held_identity = False
        if primary and not at_gap.is_set():
            # Wait only after the real cross-worker lock has been released.
            at_gap.set()
            gap_or_done.set()
            assert resume.wait(_WAIT)

    monkeypatch.setattr(first, "_rotate_if_needed", rotate_first)
    monkeypatch.setattr(first, "_strict_append", refuse_old_day)
    monkeypatch.setattr(retry, "_rotate_if_needed", lambda: new_day)
    monkeypatch.setattr(writer, "_governed_identity_lock", watch_gate)

    def finish_first():
        local.is_first = True
        try:
            return first.record_strict_signed(audit_fixtures._event(101.0))
        finally:
            gap_or_done.set()

    with ThreadPoolExecutor(max_workers=2) as pool:
        pending = pool.submit(finish_first)
        try:
            assert gap_or_done.wait(_WAIT)
            if not at_gap.is_set():
                pending.result(timeout=_WAIT)  # Surface an early assertion, not a timeout.
            assert at_gap.is_set()
            assert pool.submit(retry.record_strict_signed, audit_fixtures._event(102.0)).result(timeout=_WAIT) is True
            saved, = audit_fixtures._rows(new_day)
            assert saved["ts"] == 102.0
        finally:
            resume.set()
        assert pending.result(timeout=_WAIT) is True

    assert attempted == [old_day]
    assert audit_fixtures._rows(old_day) == []
    assert audit_fixtures._rows(new_day) == [saved]
    assert saved["live_finish_event_id"] == audit_fixtures._EVENT_ID
    assert verify_chain(new_day) == []


def test_rollover_does_not_repeat_an_append_whose_ack_was_lost(tmp_path, monkeypatch):
    old_day = tmp_path / "2026-08-29.ndjson"
    new_day = tmp_path / "2026-08-30.ndjson"
    for day in (old_day, new_day):
        writer._prepare_private_audit_file(day)
    sink = writer.AuditLog(tmp_path, sign=True)
    selected = iter((old_day, new_day, new_day))
    original = old_day.stat()
    actual_fsync = os.fsync
    append = sink._strict_append
    attempts, old_day_flushes = [], []

    def count_append(path, signer, payload, **kwargs):
        attempts.append(path)
        return append(path, signer, payload, **kwargs)

    def fail_once(fd):
        handle = os.fstat(fd)
        if (handle.st_dev, handle.st_ino) == (original.st_dev, original.st_ino):
            old_day_flushes.append(True)
            if len(old_day_flushes) == 1:
                raise OSError("fixture loses the first flush acknowledgment")
        return actual_fsync(fd)

    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: next(selected))
    monkeypatch.setattr(sink, "_strict_append", count_append)
    monkeypatch.setattr(os, "fsync", fail_once)
    assert sink.record_strict_signed(audit_fixtures._event(101.0)) is True
    assert attempts == [old_day] and old_day_flushes == [True, True]
    assert not sink.record_strict_signed(audit_fixtures._event(102.0, cost_dollars=7.0))
    saved, = audit_fixtures._rows(old_day)
    assert saved["ts"] == 101.0 and saved["cost_dollars"] == 1.25
    assert audit_fixtures._rows(new_day) == []
    assert verify_chain(old_day) == []


@pytest.mark.parametrize("written", [False, True], ids=["not-appended", "ack-lost"])
def test_unconfirmed_append_on_same_day_is_not_automatically_acknowledged(tmp_path, monkeypatch, written):
    path = tmp_path / "2026-08-29.ndjson"
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(tmp_path, sign=True)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    append = sink._strict_append
    attempts = []

    def unconfirmed(target, signer, payload, **kwargs):
        attempts.append(target)
        if written:
            assert append(target, signer, payload, **kwargs) is True
        return False

    with monkeypatch.context() as fault:
        fault.setattr(sink, "_strict_append", unconfirmed)
        assert sink.record_strict_signed(audit_fixtures._event(101.0)) is False
    assert attempts == [path]
    assert len(audit_fixtures._rows(path)) == int(written)

    assert sink.record_strict_signed(audit_fixtures._event(102.0)) is True
    saved, = audit_fixtures._rows(path)
    assert saved["ts"] == (101.0 if written else 102.0)
    assert verify_chain(path) == []
