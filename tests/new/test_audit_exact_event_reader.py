"""An exact audit event is read and optionally verified within one bounded day."""
from __future__ import annotations

import json
import struct
from hashlib import sha256
from unittest.mock import Mock

import pytest

from maverick import crypto_at_rest
from maverick.audit import reader, segments, signing
from maverick.file_lock import atomic_write_bytes
from maverick.sealed_stream import FRAME_SIZE, STREAM_MAGIC


@pytest.fixture
def signed_day(tmp_path, monkeypatch):
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MAVERICK_AUDIT_SIGNING_KEY", bytes(range(32, 64)).hex())
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", bytes(range(32)).hex())
    monkeypatch.setenv("MAVERICK_ENCRYPT_PER_TENANT", "0")
    monkeypatch.setattr(signing, "KEY_DIR", tmp_path / "keys")
    path = tmp_path / "audit" / "2026-03-01.ndjson"
    signer = signing.AuditSigner(path)
    for name in ("First request", "Second request", "Third request"):
        assert signer.write({"kind": "approval_decision", "summary": name})
    return path, [json.loads(line) for line in path.read_text().splitlines()]


def _write_rows(path, rows):
    atomic_write_bytes(path, "".join(json.dumps(row) + "\n" for row in rows).encode("utf-8"))


def test_plain_lookup_rehashes_without_resolving_signing_authority(signed_day, monkeypatch):
    path, rows = signed_day
    verifier = Mock(side_effect=AssertionError("Plain lookup must not verify the day"))
    monkeypatch.setattr(signing, "verify_chain", verifier)
    assert reader.read_exact_event(path, rows[1]["hash"]) == (rows[1], "not_checked")
    assert reader.read_exact_event(path, "f" * 64) == (None, "missing")
    verifier.assert_not_called()


@pytest.mark.parametrize("verify", [False, True], ids=["lookup", "verification"])
@pytest.mark.parametrize("change", ["content", "duplicate"])
def test_original_permalink_never_returns_changed_or_duplicate_content(signed_day, verify, change):
    path, rows = signed_day
    wanted = rows[1]["hash"]
    if change == "content":
        rows[1]["summary"] = "A different request"
    else:
        rows.append(rows[1])
    _write_rows(path, rows)
    assert reader.read_exact_event(path, wanted, verify=verify) == (None, "broken")


def test_verified_lookup_uses_one_snapshot_and_the_ordinary_chain_verifier(signed_day, monkeypatch):
    path, rows = signed_day
    opened = Mock(wraps=segments.open_private_read)
    original = signing.verify_chain
    iterator = []

    def use_snapshot(selected_path, *, lines, max_breaks):
        assert selected_path == path and max_breaks > 0
        assert iter(lines) is lines
        iterator.append(lines)
        return original(selected_path, lines=lines, max_breaks=max_breaks)

    monkeypatch.setattr(segments, "open_private_read", opened)
    monkeypatch.setattr(signing, "verify_chain", use_snapshot)
    assert reader.read_exact_event(path, rows[1]["hash"], verify=True) == (rows[1], "intact")
    assert len(iterator) == 1
    opened.assert_called_once()


@pytest.mark.parametrize("verify", [False, True], ids=["lookup", "verification"])
def test_each_exact_read_reuses_one_strict_decoder_for_every_nonblank_row(signed_day, monkeypatch, verify):
    path, rows = signed_day
    physical = path.read_bytes().decode("utf-8").splitlines(keepends=True)
    physical.insert(1, " \t\n")
    atomic_write_bytes(path, "".join(physical).encode("utf-8"))
    decoders = []
    verified_lines = []
    original_verify = signing.verify_chain

    class TrackedDecoder(json.JSONDecoder):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.rows = None
            if self.object_pairs_hook is reader._unique_row_object:
                self.rows = []
                decoders.append(self.rows)

        def decode(self, line):
            if self.rows is not None:
                self.rows.append(line)
            return super().decode(line)

    def track_verify(selected_path, *, lines, max_breaks):
        def track_lines():
            for line in lines:
                verified_lines.append(line)
                yield line

        return original_verify(selected_path, lines=track_lines(), max_breaks=max_breaks)

    monkeypatch.setattr(reader.json, "JSONDecoder", TrackedDecoder)
    monkeypatch.setattr(signing, "verify_chain", track_verify)
    for row in rows[:2]:
        answer = reader.read_exact_event(path, row["hash"], verify=verify)
        assert answer == (row, "intact" if verify else "not_checked")

    expected = [line if verify else line.removesuffix("\n") for line in physical if line.strip()]
    assert [len(parsed) for parsed in decoders] == [len(expected)] * 2
    assert decoders == [expected, expected]
    assert verified_lines == (physical * 2 if verify else [])


@pytest.mark.parametrize(("break_kind", "verdict"), [
    ("damaged_signature", "broken"),
    ("key_unavailable", "unreadable"),
    ("unsigned_row", "unreadable"),
])
def test_a_readable_row_is_never_certified_after_an_earlier_unproved_row(signed_day, monkeypatch, break_kind, verdict):
    path, rows = signed_day
    wanted = rows[-1]
    if break_kind == "damaged_signature":
        rows[0]["sig"] = "a" * 128
    elif break_kind == "key_unavailable":
        monkeypatch.setattr(signing, "trusted_audit_public_keys", dict)
    else:
        rows.insert(0, {"kind": "old_unsigned_note"})
    _write_rows(path, rows)
    assert reader.read_exact_event(path, wanted["hash"], verify=True) == (wanted, verdict)


@pytest.mark.parametrize("verify", [False, True])
@pytest.mark.parametrize("tail", [
    b'{"broken":', b"[]\n", b'"not a row"\n', b'\xef\xbb\xbf{"kind":"fixture"}\n',
    b'{"kind":"fixture","summary":"\xff"}\n', b'{"kind":"fixture","details":{"state":1,"state":2}}\n',
], ids=["incomplete", "array", "scalar", "bom", "utf8", "nested_duplicate"])
def test_a_partial_or_malformed_snapshot_never_returns_a_row_or_a_definite_miss(signed_day, verify, tail):
    path, rows = signed_day
    atomic_write_bytes(path, path.read_bytes() + tail)
    assert reader.read_exact_event(path, rows[0]["hash"], verify=verify) == (None, "unreadable")
    assert reader.read_exact_event(path, "f" * 64, verify=verify) == (None, "unreadable")


def test_blank_rows_still_count_towards_the_physical_row_bound(signed_day, monkeypatch):
    path, rows = signed_day
    atomic_write_bytes(path, path.read_bytes() + b" \t\n")
    monkeypatch.setattr(reader, "_EXACT_EVENT_MAX_ROWS", 3)

    assert reader.read_exact_event(path, rows[-1]["hash"]) == (rows[-1], "not_checked")
    assert reader.read_exact_event(path, rows[0]["hash"]) == (None, "unreadable")
    assert reader.read_exact_event(path, rows[-1]["hash"], verify=True) == (None, "unreadable")


def test_large_day_can_open_the_visible_tail_and_distinguishes_an_unscanned_miss(signed_day, monkeypatch):
    path, rows = signed_day
    monkeypatch.setattr(reader, "_EXACT_EVENT_MAX_ROWS", 2, raising=False)
    assert reader.read_exact_event(path, rows[-1]["hash"]) == (rows[-1], "not_checked")
    assert reader.read_exact_event(path, rows[0]["hash"]) == (None, "unreadable")
    assert reader.read_exact_event(path, rows[-1]["hash"], verify=True) == (None, "unreadable")
    _write_rows(path, rows[:2])
    assert reader.read_exact_event(path, "f" * 64) == (None, "missing")


def test_large_plain_day_is_bounded_only_when_checking_the_whole_chain(signed_day, monkeypatch):
    path, rows = signed_day
    monkeypatch.setattr(reader, "_EXACT_EVENT_MAX_BYTES", path.stat().st_size - 1, raising=False)
    assert reader.read_exact_event(path, rows[-1]["hash"]) == (rows[-1], "not_checked")
    assert reader.read_exact_event(path, rows[-1]["hash"], verify=True) == (None, "unreadable")


@pytest.mark.parametrize("verify", [False, True])
def test_oversized_legacy_segment_refuses_before_decryption(signed_day, monkeypatch, verify):
    path, rows = signed_day
    atomic_write_bytes(path, crypto_at_rest.seal(path.read_bytes()))
    monkeypatch.setattr(reader, "_EXACT_EVENT_MAX_BYTES", path.stat().st_size - 1, raising=False)
    decrypt = Mock(side_effect=AssertionError("Oversized legacy segment reached decryption"))
    monkeypatch.setattr(segments.SegmentSnapshot, "_decrypt", decrypt)
    assert reader.read_exact_event(path, rows[-1]["hash"], verify=verify) == (None, "unreadable")
    decrypt.assert_not_called()


def test_small_legacy_sealed_day_can_prove_the_same_row(signed_day):
    path, rows = signed_day
    atomic_write_bytes(path, crypto_at_rest.seal(path.read_bytes()))
    assert reader.read_exact_event(path, rows[1]["hash"]) == (rows[1], "not_checked")
    assert reader.read_exact_event(path, rows[1]["hash"], verify=True) == (rows[1], "intact")


def test_framed_sealed_day_can_prove_the_same_row(signed_day):
    path, rows = signed_day
    plain = path.read_bytes()
    stream_id = b"x" * 16
    frame = crypto_at_rest.seal(b"ASF1" + stream_id + struct.pack(">Q", 0) + plain)
    manifest = crypto_at_rest.seal(json.dumps({
        "version": 1, "id": stream_id.hex(), "size": len(plain), "count": 1,
        "frame_size": FRAME_SIZE, "stride": 4 + len(frame), "sha256": sha256(plain).hexdigest(),
    }).encode())
    atomic_write_bytes(path, STREAM_MAGIC + struct.pack(">I", len(manifest)) + manifest
                       + struct.pack(">I", len(frame)) + frame)
    assert reader.read_exact_event(path, rows[0]["hash"]) == (rows[0], "not_checked")
    assert reader.read_exact_event(path, rows[0]["hash"], verify=True) == (rows[0], "intact")


def test_appending_to_an_immutable_legacy_segment_invalidates_its_tail(signed_day, monkeypatch):
    path, rows = signed_day
    atomic_write_bytes(path, crypto_at_rest.seal(path.read_bytes()))
    decrypt = segments.SegmentSnapshot._decrypt

    def grow_after_decryption(snapshot, raw):
        plain = decrypt(snapshot, raw)
        with path.open("ab") as output:
            output.write(b"unexpected bytes")
        return plain

    monkeypatch.setattr(segments.SegmentSnapshot, "_decrypt", grow_after_decryption)
    assert reader.read_exact_event(path, rows[0]["hash"]) == (None, "unreadable")


def test_file_replacement_during_verification_is_unreadable(signed_day, monkeypatch):
    path, rows = signed_day
    validate = segments.SegmentSnapshot.validate

    def replace(snapshot, *, allow_append=False):
        atomic_write_bytes(path, path.read_bytes())
        validate(snapshot, allow_append=allow_append)

    monkeypatch.setattr(segments.SegmentSnapshot, "validate", replace)
    assert reader.read_exact_event(path, rows[1]["hash"], verify=True) == (None, "unreadable")


def test_missing_day_and_unsafe_selectors_never_open_a_file(signed_day, monkeypatch):
    path, rows = signed_day
    opened = Mock(side_effect=AssertionError("Selection must not open a file"))
    monkeypatch.setattr(segments, "open_private_read", opened)
    assert reader.read_exact_event(path.with_name("2026-03-02.ndjson"), rows[1]["hash"]) == (None, "missing")
    assert reader.read_exact_event(path.with_name("anchors.ndjson"), rows[1]["hash"]) == (None, "unreadable")
    assert reader.read_exact_event(path, rows[1]["hash"].upper()) == (None, "unreadable")
    opened.assert_not_called()
