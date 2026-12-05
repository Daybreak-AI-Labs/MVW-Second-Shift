"""Actual bounded readers, framed history, and truthful evidence coverage."""
from __future__ import annotations

import json
import os
import struct
from hashlib import sha256

import pytest

from maverick import crypto_at_rest as crypto
from maverick import sealed_stream
from maverick.audit import segments, signing
from maverick.audit.reader import tail_events
from maverick.audit.segments import READ_CHUNK, ReadReport, SegmentReadError, SegmentSnapshot
from maverick.file_lock import atomic_write_bytes, atomic_write_bytes_chunks, open_private_read


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_PER_TENANT", "0")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", "11" * 32)
    monkeypatch.setattr(crypto, "_KEY_PATH", tmp_path / "fixture.key")
    monkeypatch.setattr(signing, "KEY_DIR", tmp_path / "signing-keys")


def test_large_live_tail_reads_only_suffix_and_exact_last_records(tmp_path):
    path = tmp_path / "audit" / "2020-01-01.ndjson"
    rows = 25000
    atomic_write_bytes_chunks(path, ((json.dumps({"i": i, "data": "x" * 700}) + "\n").encode() for i in range(rows)))
    report = ReadReport()
    result = tail_events(path, 20, report=report)
    assert [e["i"] for e in result] == list(range(rows - 20, rows))
    assert report.bytes_read <= READ_CHUNK + 8
    assert report.state == "readable_complete"
    assert report.scope == "requested_tail"
    assert report.verification == "not_requested"


def test_partial_live_tail_reports_truncated_final_record(tmp_path):
    path = tmp_path / "audit" / "2020-01-01.ndjson"
    atomic_write_bytes(path, b'{"i":1}\n{"i":2}\n{"i":')
    report = ReadReport()
    assert tail_events(path, 2, report=report) == [{"i": 1}, {"i": 2}]
    assert report.state == "partial"


_TAIL_ROWS = ["0123456789abc", "middle:😀", "last"]
_TAIL_PLAIN = ("\n".join(_TAIL_ROWS) + "\n").encode()


@pytest.mark.parametrize(("n", "spans", "complete"), [
    (1, [(24, 7)], False),
    (2, [(24, 7), (17, 7), (10, 7)], False),
    (3, [(24, 7), (17, 7), (10, 7), (3, 7), (0, 3)], True),
])
def test_live_tail_preserves_backward_reads_across_split_utf8_and_newlines(tmp_path, monkeypatch, n, spans, complete):
    monkeypatch.setattr(segments, "READ_CHUNK", 7)
    path = tmp_path / "2020-01-01.ndjson"
    atomic_write_bytes(path, _TAIL_PLAIN)
    reads = []
    report = ReadReport()

    with SegmentSnapshot(path, report) as snapshot:
        source = snapshot.source

        class TracedSource:
            def read(self, size):
                reads.append((source.tell(), size))
                return source.read(size)

            def __getattr__(self, name):
                return getattr(source, name)

        snapshot.source = TracedSource()
        assert snapshot.tail_lines(n) == _TAIL_ROWS[-n:]
        assert snapshot.tail_covers_segment is complete
    assert reads == spans
    assert report.bytes_read == 8 + sum(size for _, size in spans)
    assert report.failures == 0


@pytest.mark.parametrize("enough", [False, True])
def test_tail_byte_bound_is_checked_before_the_next_chunk(tmp_path, monkeypatch, enough):
    monkeypatch.setattr(segments, "READ_CHUNK", 7)
    monkeypatch.setattr(segments, "MAX_TAIL_BYTES", 10)
    path = tmp_path / "2020-01-01.ndjson"
    atomic_write_bytes(path, b"hidden newline\nolder\nlastxx\n" if enough else _TAIL_PLAIN)
    report = ReadReport()
    with SegmentSnapshot(path, report) as snapshot:
        if enough:
            assert snapshot.tail_lines(1) == ["lastxx"]
            assert not snapshot.tail_covers_segment
        else:
            with pytest.raises(SegmentReadError, match="suffix byte bound"):
                snapshot.tail_lines(2)
    assert report.bytes_read == 8 + 2 * 7


def test_tail_drops_a_torn_final_row_but_checks_utf8_in_complete_rows(tmp_path, monkeypatch):
    monkeypatch.setattr(segments, "READ_CHUNK", 7)
    path = tmp_path / "2020-01-01.ndjson"
    atomic_write_bytes(path, _TAIL_PLAIN + b"torn\xe2")
    report = ReadReport()
    with SegmentSnapshot(path, report) as snapshot:
        assert snapshot.tail_lines(2) == _TAIL_ROWS[-2:]
        assert not snapshot.tail_covers_segment
    assert [problem["reason"] for problem in report.diagnostics] == ["incomplete_final_row"]
    atomic_write_bytes(path, _TAIL_PLAIN + b"invalid\xff\n")
    with SegmentSnapshot(path, ReadReport()) as snapshot, pytest.raises(UnicodeDecodeError):
        snapshot.tail_lines(1)


@pytest.mark.parametrize("framed", [False, True])
def test_sealed_tail_preserves_frame_order_and_reports_physical_bytes(tmp_path, monkeypatch, framed):
    monkeypatch.setattr(segments, "READ_CHUNK", 7)
    path = tmp_path / "2020-01-01.ndjson"
    if framed:
        monkeypatch.setattr(segments, "FRAME_SIZE", 7)
        monkeypatch.setattr(sealed_stream, "FRAME_SIZE", 7)
        stream_id = b"x" * 16
        chunks = [_TAIL_PLAIN[start:start + 7] for start in range(0, len(_TAIL_PLAIN), 7)]
        frames = [crypto.seal(b"ASF1" + stream_id + struct.pack(">Q", index) + chunk)
                  for index, chunk in enumerate(chunks)]
        manifest = crypto.seal(json.dumps({
            "version": 1, "id": stream_id.hex(), "size": len(_TAIL_PLAIN), "count": len(frames),
            "frame_size": 7, "stride": 4 + len(frames[0]), "sha256": sha256(_TAIL_PLAIN).hexdigest(),
        }).encode())
        header = sealed_stream.STREAM_MAGIC + struct.pack(">I", len(manifest)) + manifest
        blob = header + b"".join(struct.pack(">I", len(frame)) + frame for frame in frames)
        expected_bytes = 8 + len(header) + sum(4 + len(frames[index]) for index in [4, 3, 2, 1])
    else:
        blob = crypto.seal(_TAIL_PLAIN)
        expected_bytes = 8 + len(blob)
    atomic_write_bytes(path, blob)
    report = ReadReport()
    seen = []
    with SegmentSnapshot(path, report) as snapshot:
        if framed:
            real = snapshot.frames.read_frame

            def track(index):
                seen.append(index)
                return real(index)

            monkeypatch.setattr(snapshot.frames, "read_frame", track)
        assert snapshot.tail_lines(2) == _TAIL_ROWS[-2:]
        assert not snapshot.tail_covers_segment
    assert seen == ([4, 3, 2, 1] if framed else [])
    assert report.bytes_read == expected_bytes and report.legacy_whole_blob is not framed


def test_source_replacement_or_append_is_reported_after_snapshot(tmp_path):
    path = tmp_path / "audit" / "2020-01-01.ndjson"
    atomic_write_bytes(path, b'{"i":1}\n')
    with SegmentSnapshot(path, ReadReport()) as snapshot:
        with path.open("ab") as output:
            output.write(b'{"i":2}\n')
        with pytest.raises(SegmentReadError, match="changed"):
            list(snapshot.lines())


def test_same_size_same_timestamp_change_between_proof_and_export_is_detected(tmp_path):
    path = tmp_path / "audit" / "2020-01-01.ndjson"
    atomic_write_bytes(path, b'{"i":1}\n')
    with SegmentSnapshot(path, ReadReport()) as snapshot:
        assert list(snapshot.lines()) == ['{"i":1}\n']
        before = path.stat()
        path.write_bytes(b'{"i":2}\n')
        os.utime(path, ns=(before.st_atime_ns, before.st_mtime_ns))
        with pytest.raises(SegmentReadError, match="between verification"):
            list(snapshot.lines())


def test_private_stream_reader_refuses_hardlink_without_reading(tmp_path):
    original = tmp_path / "original"
    original.write_bytes(b"sensitive")
    target = tmp_path / "audit" / "2020-01-01.ndjson"
    target.parent.mkdir()
    os.link(original, target)
    with pytest.raises(PermissionError):
        open_private_read(target)
