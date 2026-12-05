"""Audit appends share one day→signer→handle lock order with strict writes."""
from __future__ import annotations

import json
from contextlib import contextmanager

import pytest

from maverick.audit import signing, writer
from maverick.file_lock import cross_process_lock


@pytest.fixture
def signer(tmp_path, monkeypatch):
    pytest.importorskip("cryptography")
    monkeypatch.setattr(signing, "KEY_DIR", tmp_path / "keys")
    monkeypatch.setattr(signing, "_INJECTED_KEYPAIR_CACHE", signing._INJECTED_KEYPAIR_UNREAD)
    monkeypatch.setenv("MAVERICK_AUDIT_SIGNING_KEY", bytes(range(32)).hex())
    return signing.AuditSigner(tmp_path / "audit" / "2035-10-20.ndjson")


def _rows(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


def test_signed_append_takes_day_before_mutex_and_keeps_final_check_in_day(signer, monkeypatch):
    held, checkpoints, syncs = [], [], []
    lock, day, append = signer._lock, signing.cross_process_lock, writer._file_append_lock
    check, fsync = signing.ensure_private_file, signing.os.fsync

    @contextmanager
    def trace(label, context):
        with context:
            held.append(label)
            try:
                yield
            finally:
                assert held.pop() == label

    def check_path(path, mode):
        if path == signer._path:
            checkpoints.append(tuple(held))
        return check(path, mode)

    def sync(fd):
        if held and held[-1] == "append":
            syncs.append(tuple(held))
            # The row has been flushed but the in-memory tip has not advanced.
            assert len(_rows(signer._path)) == 1
            assert signer._last_hash == ""
        return fsync(fd)

    monkeypatch.setattr(signer, "_lock", trace("signer", lock))
    monkeypatch.setattr(signing, "cross_process_lock", lambda *args, **kwargs: trace("day", day(*args, **kwargs)))
    monkeypatch.setattr(writer, "_file_append_lock", lambda handle: trace("append", append(handle)))
    monkeypatch.setattr(signing, "ensure_private_file", check_path)
    monkeypatch.setattr(signing.os, "fsync", sync)

    assert signer.write({"kind": "synthetic_first"}) is True
    assert syncs == [("day", "signer", "append")]
    assert checkpoints == [("day", "signer"), ("day", "signer")]
    assert not held
    assert signer._last_hash == _rows(signer._path)[0]["hash"]


def test_preheld_strict_day_reenters_and_chains_to_current_signed_row(signer):
    stale_signer = signing.AuditSigner(signer._path)
    assert stale_signer._last_hash == ""
    assert signer.write({"kind": "synthetic_first"}) is True

    with cross_process_lock(signer._path, strict=True):
        assert signing.verify_chain(signer._path, pubkey_hex=signer.public_key_hex) == []
        assert stale_signer.write({"kind": "synthetic_second"}, refuse_anchored_day=True) is True

    first, second = _rows(signer._path)
    assert (first["prev_hash"], second["prev_hash"]) == ("", first["hash"])
    assert stale_signer._last_hash == second["hash"]
    assert signing.verify_chain(signer._path, pubkey_hex=signer.public_key_hex) == []


def test_anchored_day_refuses_without_appending(signer, monkeypatch):
    assert signer.write({"kind": "synthetic_first"}) is True
    monkeypatch.setattr(signing, "_today_utc", lambda: "2035-10-21")
    assert signing.ensure_anchors(signer._path.parent) == 1
    before = signer._path.read_bytes()
    assert signer.write({"kind": "synthetic_second"}, refuse_anchored_day=True) is False
    assert signer._path.read_bytes() == before
    assert signing.verify_chain(signer._path, pubkey_hex=signer.public_key_hex) == []


@pytest.mark.parametrize("fault", ["day", "fsync", "final-check"])
def test_failed_lock_or_write_check_does_not_acknowledge_or_advance_memory(signer, monkeypatch, fault):
    assert signer.write({"kind": "synthetic_first"}) is True
    tip = signer._last_hash
    calls = 0
    check = signing.ensure_private_file

    def unavailable(*args, **kwargs):
        raise OSError("Synthetic audit test fault")

    def check_path(path, mode):
        nonlocal calls
        calls += 1
        if calls == 2:
            unavailable()
        return check(path, mode)

    with monkeypatch.context() as patch:
        if fault == "day":
            patch.setattr(signing, "cross_process_lock", unavailable)
        elif fault == "fsync":
            patch.setattr(signing.os, "fsync", unavailable)
        else:
            patch.setattr(signing, "ensure_private_file", check_path)
        assert signer.write({"kind": "synthetic_second"}) is False
        assert signer._last_hash == tip

    # A failed acknowledgement does not guarantee that flushed bytes are
    # absent. The following write must chain to whatever is really on disk.
    prior = _rows(signer._path)
    assert len(prior) == (1 if fault == "day" else 2)
    assert signer.write({"kind": "synthetic_third"}) is True
    assert _rows(signer._path)[-1]["prev_hash"] == prior[-1]["hash"]
    assert signing.verify_chain(signer._path, pubkey_hex=signer.public_key_hex) == []
