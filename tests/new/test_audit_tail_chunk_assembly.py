"""Exact multiline Audit tail boundaries across plaintext and sealed storage."""
from __future__ import annotations

import json
import struct
from hashlib import sha256

import pytest

from maverick import crypto_at_rest as crypto
from maverick import sealed_stream
from maverick.audit import segments, signing
from maverick.audit.reader import tail_events
from maverick.audit.segments import ReadReport, SegmentReadError, SegmentSnapshot
from maverick.file_lock import atomic_write_bytes


@pytest.fixture(autouse=True)
def isolate(monkeypatch, tmp_path):
    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MAVERICK_ENCRYPT_AT_REST", "1")
    monkeypatch.setenv("MAVERICK_ENCRYPT_PER_TENANT", "0")
    monkeypatch.setenv("MAVERICK_ENCRYPTION_KEY", "11" * 32)
    monkeypatch.setattr(crypto, "_KEY_PATH", tmp_path / "fixture.key")
    monkeypatch.setattr(signing, "KEY_DIR", tmp_path / "signing-keys")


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


def _sealed_frames(plain, frame_size):
    stream_id = b"x" * 16
    chunks = [plain[start:start + frame_size] for start in range(0, len(plain), frame_size)]
    frames = [crypto.seal(b"ASF1" + stream_id + struct.pack(">Q", index) + chunk)
              for index, chunk in enumerate(chunks)]
    manifest = crypto.seal(json.dumps({
        "version": 1, "id": stream_id.hex(), "size": len(plain), "count": len(frames),
        "frame_size": frame_size, "stride": 4 + len(frames[0]), "sha256": sha256(plain).hexdigest(),
    }).encode())
    header = sealed_stream.STREAM_MAGIC + struct.pack(">I", len(manifest)) + manifest
    return header, [struct.pack(">I", len(frame)) + frame for frame in frames]


@pytest.mark.parametrize("framed", [False, True])
def test_sealed_tail_preserves_frame_order_and_reports_physical_bytes(tmp_path, monkeypatch, framed):
    monkeypatch.setattr(segments, "READ_CHUNK", 7)
    path = tmp_path / "2020-01-01.ndjson"
    if framed:
        monkeypatch.setattr(segments, "FRAME_SIZE", 7)
        monkeypatch.setattr(sealed_stream, "FRAME_SIZE", 7)
        header, frames = _sealed_frames(_TAIL_PLAIN, 7)
        blob = header + b"".join(frames)
        expected_bytes = 8 + len(header) + sum(len(frames[index]) for index in [4, 3, 2, 1])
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


@pytest.fixture(params=["plain", "legacy", "framed"])
def write_tail(request, tmp_path, monkeypatch):
    path = tmp_path / "2020-01-01.ndjson"
    frame_size = 32
    monkeypatch.setattr(segments, "READ_CHUNK", frame_size)
    monkeypatch.setattr(segments, "FRAME_SIZE", frame_size)
    monkeypatch.setattr(sealed_stream, "FRAME_SIZE", frame_size)

    def write(plain):
        if request.param == "framed":
            header, frames = _sealed_frames(plain, frame_size)
            blob = header + b"".join(frames)
        elif request.param == "legacy":
            blob = crypto.seal(plain)
        else:
            blob = plain
        atomic_write_bytes(path, blob)
        return path

    return write


def test_invalid_selected_utf8_publishes_no_rows(write_tail):
    path = write_tail(b'{"row":"before"}\n{"row":"\xff"}\n{"row":"after"}\n')
    report = ReadReport()

    assert tail_events(path, 3, report=report) == []
    assert report.state == "unreadable"
    assert report.events == report.completed_segments == 0
    assert [problem["reason"] for problem in report.diagnostics] == ["UnicodeDecodeError"]


def test_invalid_utf8_in_an_older_complete_row_does_not_poison_the_tail(write_tail):
    # All three rows fit one block, so the older row is read but not selected.
    path = write_tail(b'{"old":"\xff"}\n{"row":1}\n{"row":2}\n')
    report = ReadReport()

    assert tail_events(path, 2, report=report) == [{"row": 1}, {"row": 2}]
    assert report.state == "readable_complete"
    assert report.events == 2 and report.completed_segments == 1
    assert report.failures == 0


def test_line_bound_applies_only_to_selected_lines(write_tail, monkeypatch):
    at_bound = b'{"row":10}'
    one_over = b'{"row":100}'
    assert len(one_over) == len(at_bound) + 1
    monkeypatch.setattr(segments, "MAX_LINE", len(at_bound))
    path = write_tail(one_over + b"\n" + at_bound + b"\n")

    report = ReadReport()
    assert tail_events(path, 1, report=report) == [{"row": 10}]
    assert report.failures == 0

    report = ReadReport()
    assert tail_events(path, 2, report=report) == []
    assert report.state == "unreadable"
    assert report.events == report.completed_segments == 0
    assert [problem["reason"] for problem in report.diagnostics] == ["SegmentReadError"]
