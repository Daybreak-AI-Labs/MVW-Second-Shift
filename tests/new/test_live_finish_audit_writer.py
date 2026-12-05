"""Append-once audit delivery for an exact live-run completion."""
from __future__ import annotations

import json
import os
from contextlib import contextmanager

import pytest

from maverick.audit import signing, writer
from maverick.audit.events import AuditEvent, EventKind
from maverick.audit.signing import verify_chain

_EVENT_ID = "a1" * 32


def _event(ts: float, **changes) -> AuditEvent:
    payload = {
        "live": True,
        "live_finish_event_id": _EVENT_ID,
        "occurred_at": 100.0,
        "outcome": "success",
        "cost_dollars": 1.25,
    }
    payload.update(changes)
    return AuditEvent(ts=ts, kind=EventKind.EXTERNAL_RUN_INGESTED,
                      agent="external_agents", goal_id=3, payload=payload)


def _sink(path, monkeypatch, *, signed):
    writer._prepare_private_audit_file(path)
    sink = writer.AuditLog(path.parent, sign=signed)
    monkeypatch.setattr(sink, "_rotate_if_needed", lambda: path)
    return sink.record_strict_signed if signed else sink.record


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


@pytest.mark.parametrize("signed", [False, True])
def test_prior_day_live_finish_is_acknowledged_once(tmp_path, monkeypatch, signed):
    first_day = tmp_path / "2026-08-29.ndjson"
    next_day = tmp_path / "2026-08-30.ndjson"
    assert _sink(first_day, monkeypatch, signed=signed)(_event(101.0)) is True

    retry = _sink(next_day, monkeypatch, signed=signed)
    assert retry(_event(102.0)) is True
    assert retry(_event(103.0, occurred_at=101.0)) is False
    assert retry(_event(104.0, cost_dollars=2.5)) is False
    saved, = _rows(first_day)
    assert saved["live_finish_event_id"] == _EVENT_ID
    assert saved["occurred_at"] == 100.0 and saved["ts"] == 101.0
    assert ("sig" in saved) is signed
    assert _rows(next_day) == []
    if signed:
        assert verify_chain(first_day) == []


def test_legacy_live_and_completed_report_events_still_append(tmp_path, monkeypatch):
    path = tmp_path / "2026-08-29.ndjson"
    record = _sink(path, monkeypatch, signed=False)
    for live in (False, True):
        for ts in (101.0, 102.0):
            event = AuditEvent(ts=ts, kind=EventKind.EXTERNAL_RUN_INGESTED,
                               goal_id=3, payload={"live": live} if live else {})
            assert record(event) is True
    assert len(_rows(path)) == 4
    assert all("live_finish_event_id" not in row for row in _rows(path))


@pytest.mark.parametrize("changes", [
    {"live": False}, {"live": 1}, {"live_finish_event_id": None},
    {"live_finish_event_id": "A1" * 32}, {"live_finish_event_id": "a1"},
    {"occurred_at": None}, {"occurred_at": True}, {"occurred_at": float("inf")},
])
def test_malformed_live_finish_identity_does_not_append(tmp_path, monkeypatch, changes):
    path = tmp_path / "2026-08-29.ndjson"
    assert _sink(path, monkeypatch, signed=False)(_event(101.0, **changes)) is False
    assert _rows(path) == []


@pytest.mark.parametrize("signed", [False, True])
def test_live_finish_requires_cross_process_identity_lock(tmp_path, monkeypatch, signed):
    path = tmp_path / "2026-08-29.ndjson"
    record = _sink(path, monkeypatch, signed=signed)
    lock = writer.cross_process_lock
    identity_attempts = []

    @contextmanager
    def unavailable(target, *, strict=False, **kwargs):
        if target.name == ".governed-audit-idempotency":
            identity_attempts.append(strict)
            if strict:
                raise OSError("strict lock unavailable")
        with lock(target, strict=strict, **kwargs):
            yield

    monkeypatch.setattr(writer, "cross_process_lock", unavailable)
    assert record(_event(101.0)) is False
    assert identity_attempts == [True]
    assert _rows(path) == []


@pytest.mark.parametrize("first_signed", [False, True], ids=["unsigned", "invalid-signature"])
def test_required_signing_refuses_unverified_prior_finish(tmp_path, monkeypatch, first_signed):
    first_day = tmp_path / "2026-08-29.ndjson"
    next_day = tmp_path / "2026-08-30.ndjson"
    assert _sink(first_day, monkeypatch, signed=first_signed)(_event(101.0)) is True
    if first_signed:
        row, = _rows(first_day)
        row["sig"] = "0" * 128
        first_day.write_text(json.dumps(row) + "\n", encoding="utf-8")
        assert verify_chain(first_day)[0].reason == "bad_signature"

    assert _sink(next_day, monkeypatch, signed=True)(_event(102.0)) is False
    selected = writer.AuditLog(tmp_path, sign=True)
    monkeypatch.setattr(selected, "_rotate_if_needed", lambda: next_day)
    assert selected.record(_event(103.0)) is False
    assert len(_rows(first_day)) == 1
    assert _rows(next_day) == []


@pytest.mark.parametrize("signed", [False, True])
@pytest.mark.parametrize("cross_day", [False, True])
def test_live_finish_reflushes_a_matching_row_after_an_uncertain_flush(
    tmp_path, monkeypatch, signed, cross_day,
):
    first_day = tmp_path / "2026-08-29.ndjson"
    second = tmp_path / "2026-08-30.ndjson" if cross_day else first_day
    append = _sink(first_day, monkeypatch, signed=signed)
    retry = _sink(second, monkeypatch, signed=signed)
    target = first_day.stat()
    fsync = os.fsync
    attempts = 0

    def fail_for_first_day(fd):
        nonlocal attempts
        if os.path.samestat(os.fstat(fd), target):
            attempts += 1
            raise OSError("fixture flush was not confirmed")
        fsync(fd)

    with monkeypatch.context() as failure:
        failure.setattr(os, "fsync", fail_for_first_day)
        assert append(_event(101.0)) is False
        assert len(_rows(first_day)) == 1
        assert retry(_event(102.0)) is False
        assert attempts == 2

    assert retry(_event(103.0)) is True
    assert len(_rows(first_day)) == 1
    if cross_day:
        assert _rows(second) == []
    if signed:
        assert verify_chain(first_day) == []


@pytest.fixture
def signature_cache():
    cache = signing._verify_live_finish_signature
    cache.cache_clear()
    try:
        yield cache
    finally:
        cache.cache_clear()


def test_strict_writer_only_verifies_new_rows_on_append_and_receipt_check(
    tmp_path, monkeypatch, signature_cache,
):
    path = tmp_path / "2026-08-29.ndjson"
    record = _sink(path, monkeypatch, signed=True)
    assert record(_event(101.0)) is True
    assert record(_event(102.0, live_finish_event_id="a2" * 32)) is True
    assert record(_event(103.0, live_finish_event_id="a3" * 32)) is True
    assert signature_cache.cache_info().hits == 0
    assert signature_cache.cache_info().misses == 2

    assert record(_event(104.0)) is True
    assert signature_cache.cache_info().hits == 0
    assert signature_cache.cache_info().misses == 3
    assert len(_rows(path)) == 3
    assert verify_chain(path) == []
    assert signature_cache.cache_info().hits == 0  # Normal forensic reads are untouched.


def test_reused_signature_cannot_bypass_fresh_hash_chain_or_key_checks(
    tmp_path, monkeypatch, signature_cache,
):
    path = tmp_path / "2026-08-29.ndjson"
    record = _sink(path, monkeypatch, signed=True)
    assert record(_event(101.0)) is True
    assert record(_event(102.0, live_finish_event_id="a2" * 32)) is True
    assert verify_chain(path, _reuse_live_finish_signatures=True) == []
    assert signature_cache.cache_info().currsize == 2
    first, second = _rows(path)

    def check(rows):
        snapshot = "\n".join(json.dumps(row) for row in rows)
        return {b.reason for b in verify_chain(
            path, segment=snapshot, _reuse_live_finish_signatures=True,
        )}

    assert check([{**first, "outcome": "failure"}, second]) == {"bad_hash"}
    assert check([second]) == {"chain_mismatch"}

    corrupt = [{**first, "sig": "0" * 128}, second]
    misses = signature_cache.cache_info().misses
    assert check(corrupt) == {"bad_signature"}
    assert check(corrupt) == {"bad_signature"}
    assert signature_cache.cache_info().misses == misses + 2
    assert signature_cache.cache_info().currsize == 2  # Failed checks are not cached.

    monkeypatch.setattr(signing, "trusted_audit_public_keys", lambda: {})
    assert check([first, second]) == {"no_pubkey"}
    wrong_public = "f1" * 32
    monkeypatch.setattr(signing, "trusted_audit_public_keys", lambda: {first["key_id"]: wrong_public})
    assert check([first, second]) == {"bad_signature"}
    assert signature_cache.cache_info().currsize == 2


def test_prefix_requires_exact_bytes_and_rechecks_current_trust_and_source(tmp_path, monkeypatch):
    path = tmp_path / "2026-08-29.ndjson"
    record = _sink(path, monkeypatch, signed=True)
    assert record(_event(101.0, description="Caf\u00e9")) is True
    assert record(_event(102.0, live_finish_event_id="a2" * 32)) is True
    rows = _rows(path)
    # Valid JSON with multibyte UTF-8 and a blank line before the second row.
    first, second = [json.dumps(row, ensure_ascii=False).encode() + b"\n" for row in rows]
    exact = first + b"\n" + second
    path.write_bytes(exact)

    rehashed = []
    reads = []
    trust_reads = []
    canonical_hash = signing.canonical_row_hash
    segment_text = signing._segment_text
    trusted_keys = signing.trusted_audit_public_keys()

    def observe_hash(row):
        rehashed.append(row["ts"])
        return canonical_hash(row)

    def observe_read(target):
        reads.append(target)
        return segment_text(target)

    def observe_trust():
        trust_reads.append(True)
        return trusted_keys.copy()

    monkeypatch.setattr(signing, "canonical_row_hash", observe_hash)
    monkeypatch.setattr(signing, "_segment_text", observe_read)
    monkeypatch.setattr(signing, "trusted_audit_public_keys", observe_trust)

    def verify():
        return verify_chain(path, _reuse_live_finish_prefix=True)

    assert verify() == []
    assert rehashed == [101.0, 102.0]
    assert verify() == []
    assert rehashed == [101.0, 102.0]
    assert reads == [path, path] and len(trust_reads) == 2

    original_stat = path.stat()
    rewritten = exact.replace(b"success", b"failure", 1)
    assert len(rewritten) == len(exact)
    path.write_bytes(rewritten)
    os.utime(path, ns=(original_stat.st_atime_ns, original_stat.st_mtime_ns))
    assert [(b.line_no, b.reason) for b in verify()] == [(1, "bad_hash")]
    assert rehashed[-2:] == [101.0, 102.0]

    path.write_bytes(exact)
    trusted_keys["0" * 16] = "f1" * 32  # Even an unused key changes the trust snapshot.
    rehashed.clear()
    assert verify() == []
    assert rehashed == [101.0, 102.0]
    trusted_keys.pop(rows[0]["key_id"])
    assert {b.reason for b in verify()} == {"no_pubkey"}


def test_prefix_checks_suffix_from_tip_and_never_attests_a_partial_line(tmp_path, monkeypatch):
    original = tmp_path / "2026-08-29.ndjson"
    record = _sink(original, monkeypatch, signed=True)
    assert record(_event(101.0)) is True
    assert record(_event(102.0, live_finish_event_id="a2" * 32)) is True
    first, suffix = original.read_bytes().splitlines(keepends=True)
    path = tmp_path / "2026-08-30.ndjson"
    path.write_bytes(first)

    rehashed = []
    canonical_hash = signing.canonical_row_hash

    def observe_hash(row):
        rehashed.append(row["ts"])
        return canonical_hash(row)

    monkeypatch.setattr(signing, "canonical_row_hash", observe_hash)

    def verify():
        return verify_chain(path, _reuse_live_finish_prefix=True)

    assert verify() == []
    assert rehashed == [101.0]
    path.write_bytes(first + b"\n" + suffix)
    assert verify() == []  # Exact prefix plus a valid next row.
    assert rehashed == [101.0, 102.0]

    path.write_bytes(first + b"\n" + suffix + b"{\"partial\"")
    assert [(b.line_no, b.reason) for b in verify()] == [(4, "malformed")]
    assert rehashed[-2:] == [101.0, 102.0]

    path.write_bytes(first)
    rehashed.clear()
    assert verify() == []  # Truncation requires a fresh full scan.
    assert rehashed == [101.0]
