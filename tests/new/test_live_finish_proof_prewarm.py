"""A speculative proof reduces shared lock work without authorizing a write."""
from __future__ import annotations

import os
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

import pytest

from maverick.audit import signing, writer
from maverick.audit.events import AuditEvent, EventKind
from tests.new import test_live_finish_audit_writer as audit_fixtures


def _seeded_sink(tmp_path, monkeypatch):
    path = tmp_path / "2026-08-29.ndjson"
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(tmp_path, sign=True)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    path = path.absolute()
    for ts in (90.0, 91.0):
        assert sink.record(_start(ts)) is True
    return path, sink


def _start(ts):
    return AuditEvent(ts=ts, kind=EventKind.EXTERNAL_RUN_STARTED, agent="external_agents",
                      goal_id=3, payload={"outcome": "success"})


@pytest.mark.parametrize("interleaving", ["suffix", "rewrite", "trust", "exact-receipt"])
def test_live_finish_warms_before_lock_then_rechecks_current_evidence(tmp_path, monkeypatch, interleaving):
    path, sink = _seeded_sink(tmp_path, monkeypatch)
    lock = writer._governed_identity_lock
    canonical_hash = signing.canonical_row_hash
    read_segment = signing._segment_text
    trusted = signing.trusted_audit_public_keys
    inside_gate = False
    hashes, reads, key_checks, reflushes = [], [], [], []

    def observe_hash(row):
        hashes.append((row['ts'], inside_gate))
        return canonical_hash(row)

    def observe_read(target):
        reads.append((target, inside_gate))
        return read_segment(target)

    def current_keys():
        key_checks.append(inside_gate)
        return {} if inside_gate and interleaving == "trust" else trusted()

    def reflush(target):
        reflushes.append((target, inside_gate))
        return actual_reflush(target)

    @contextmanager
    def interleave(directory, identity):
        nonlocal inside_gate
        if identity is not None:
            assert hashes == [(90.0, False), (91.0, False)]
            assert not sink._lock.locked()
            if interleaving == "suffix":
                assert sink.record(_start(92.0)) is True
            if interleaving == "rewrite":
                original = path.stat()
                path.write_bytes(path.read_bytes().replace(b"success", b"failure", 1))
                os.utime(path, ns=(original.st_atime_ns, original.st_mtime_ns))
            if interleaving == "exact-receipt":
                with sink._lock:
                    signer = sink._signer_for(path)
                assert signer.write(audit_fixtures._event(100.0).to_dict()) is True
        with lock(directory, identity):
            inside_gate = identity is not None
            try:
                yield
            finally:
                inside_gate = False

    actual_reflush = writer._sync_retained_finish
    monkeypatch.setattr(signing, "canonical_row_hash", observe_hash)
    monkeypatch.setattr(signing, "_segment_text", observe_read)
    monkeypatch.setattr(signing, "trusted_audit_public_keys", current_keys)
    monkeypatch.setattr(writer, "_sync_retained_finish", reflush)
    monkeypatch.setattr(writer, "_governed_identity_lock", interleave)
    assert sink.record_strict_signed(audit_fixtures._event(101.0)) is (interleaving in {"suffix", "exact-receipt"})

    assert key_checks == [False, True]
    if interleaving == "suffix":
        assert reads == [(path, True)]
        assert [ts for ts, locked in hashes if locked and ts < 100] == [92.0]
        assert len(audit_fixtures._rows(path)) == 4
    elif interleaving == "exact-receipt":
        assert reflushes == [(path, True)]
        assert [row['ts'] for row in audit_fixtures._rows(path)] == [90.0, 91.0, 100.0]
    else:
        assert reads == [(path, True)]
        assert hashes[-2:] == [(90.0, True), (91.0, True)]
        assert len(audit_fixtures._rows(path)) == 2
    assert (len(reflushes) == 1) is (interleaving == "exact-receipt")


def test_speculation_is_bounded_to_whole_rows_and_normal_proof_checks_remaining_suffix(tmp_path, monkeypatch):
    path, sink = _seeded_sink(tmp_path, monkeypatch)
    first, _ = path.read_bytes().splitlines(keepends=True)
    monkeypatch.setattr(signing, "_LIVE_FINISH_WARM_BYTES", len(first) + 1)
    verify = signing.verify_chain
    scans = []

    def observe(target, **kwargs):
        scans.append(kwargs.get("segment"))
        return verify(target, **kwargs)

    monkeypatch.setattr(signing, "verify_chain", observe)
    assert sink.record_strict_signed(audit_fixtures._event(101.0)) is True
    assert scans == [first.decode(), None]
    assert verify(path) == []


def test_speculative_read_failure_does_not_change_authoritative_result(tmp_path, monkeypatch):
    path, sink = _seeded_sink(tmp_path, monkeypatch)
    attempts = []

    def unavailable(target):
        attempts.append(target)
        raise OSError("fixture speculative snapshot unavailable")

    monkeypatch.setattr(signing, "open_private_read", unavailable)
    assert sink.record_strict_signed(audit_fixtures._event(101.0)) is True
    assert sink.record_strict_signed(audit_fixtures._event(102.0, live_finish_event_id="a2" * 32)) is True
    assert attempts == [path]
    assert signing.verify_chain(path) == []


def test_speculation_adds_no_wrapped_key_lookup(tmp_path, monkeypatch):
    path, sink = _seeded_sink(tmp_path, monkeypatch)
    reads = []
    actual_open = signing.open_private_read

    def observe(target):
        reads.append(target)
        return actual_open(target)

    monkeypatch.setattr(signing, "open_private_read", observe)
    monkeypatch.setenv(signing._KMS_WRAPPED_KEY_ENV, "wrapped-key-fixture")
    sink._warm_first_live_finish(path)
    assert reads == []
    assert path not in signing._live_finish_prefixes


def test_delayed_speculation_keeps_the_newer_locked_proof(tmp_path, monkeypatch):
    path, sink = _seeded_sink(tmp_path, monkeypatch)
    canonical_hash = signing.canonical_row_hash
    appended = False

    def publish_newer_proof(row):
        nonlocal appended
        if not appended:
            appended = True
            assert sink.record(_start(92.0)) is True
            with writer.cross_process_lock(path, strict=True):
                assert signing.verify_chain(path, _reuse_live_finish_prefix=True) == []
        return canonical_hash(row)

    monkeypatch.setattr(signing, "canonical_row_hash", publish_newer_proof)
    sink._warm_first_live_finish(path)
    assert appended
    assert signing._live_finish_prefixes[path].line_no == 3


def test_same_sink_coalesces_cold_proof_without_blocking_an_ordinary_start(tmp_path, monkeypatch):
    path, sink = _seeded_sink(tmp_path, monkeypatch)
    verify = signing.verify_chain
    first_proof, resume = threading.Event(), threading.Event()
    speculative = []

    def pause_first(target, **kwargs):
        if kwargs.get("_speculative_live_finish_prefix"):
            speculative.append(target)
            first_proof.set()
            assert resume.wait(8)
        return verify(target, **kwargs)

    monkeypatch.setattr(signing, "verify_chain", pause_first)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(sink.record_strict_signed, audit_fixtures._event(101.0))
        try:
            assert first_proof.wait(8)
            assert not sink._lock.locked()
            second = pool.submit(sink.record_strict_signed, audit_fixtures._event(102.0, live_finish_event_id="a2" * 32))
            assert pool.submit(sink.record, _start(92.0)).result(timeout=8) is True
        finally:
            resume.set()
        assert first.result(timeout=8) and second.result(timeout=8)
    assert speculative == [path]
    assert verify(path) == []
