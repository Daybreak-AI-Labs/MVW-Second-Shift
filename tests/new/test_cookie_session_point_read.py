"""A signed cookie consults the saved session and revocation floor together."""
from __future__ import annotations

import hashlib
import time
from collections import deque
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from maverick import keyed_records, record_documents
from maverick_dashboard import session_registry, session_revocation

SID = "exact-session"
SUBJECT = "signed-employee"
ADDRESS = "session-revocations.json"
KEY_ID = hashlib.sha256(SUBJECT.encode()).digest()


def snapshot(*, ready=True, epoch=None, sid=SID, expired=False, revoked=False):
    now = time.time()
    session = (sid, f"user:{SUBJECT}", "session", 0, None, now - 300,
               now - 1 if expired else now + 300, now, "", "Test browser", now if revoked else None, "")
    return (*(session if sid is not None else (None,) * 12), ready, epoch)


@pytest.fixture
def postgres(monkeypatch):
    pending = deque()
    calls = []
    leasing = False
    monkeypatch.setattr(record_documents, "using_postgres", lambda: True)
    monkeypatch.setattr(record_documents, "_key", lambda path: path.name)
    monkeypatch.setattr(keyed_records.KeyedRecords, "_ensure_schema", lambda self: None)

    class Queries:
        def execute(self, sql, args):
            if sql.startswith("UPDATE sessions"):
                calls.append(("expiry", args))
                return None
            assert "LEFT JOIN second_shift_keyed_sets" in sql
            assert "LEFT JOIN second_shift_keyed_records" in sql
            assert "LEFT JOIN sessions" in sql
            assert "epoch_ready" in sql
            assert args == (ADDRESS, KEY_ID, SID, f"user:{SUBJECT}")
            calls.append("read")
            result = pending.popleft()
            if isinstance(result, Exception):
                raise result
            return SimpleNamespace(fetchone=lambda: result)

    @contextmanager
    def connect(*, pipeline=False):
        nonlocal leasing
        assert pipeline is True and not leasing
        leasing = True
        calls.append("lease")
        try:
            yield Queries()
        finally:
            leasing = False
            calls.append("released")

    def migrate(subject):
        assert subject == SUBJECT and not leasing
        calls.append("migrate")
        return 0.0

    monkeypatch.setattr(session_registry, "_connect", connect)
    monkeypatch.setattr(session_revocation, "revocation_epoch", migrate)
    return pending, calls


def read(issued_at):
    return session_registry.current_for_cookie(SID, subject=SUBJECT, issued_at=issued_at)


@pytest.mark.parametrize(("epoch", "issued_at", "accepted"), [
    (None, None, True), ("500", 500, True), ("500", "500", True), ("500", 499, False),
    ("500", None, False), ("500", "invalid", False), ("500", float("nan"), False),
])
def test_warm_cookie_uses_one_scoped_snapshot_and_exact_epoch(postgres, epoch, issued_at, accepted):
    rows, calls = postgres
    rows.append(snapshot(epoch=epoch))
    record = read(issued_at)
    assert (record is not None) is accepted
    if record is not None:
        assert (record.sid, record.principal) == (SID, f"user:{SUBJECT}")
    assert calls == ["lease", "read", "released"]


@pytest.mark.parametrize("after_migration", [snapshot(epoch="501"), snapshot(sid=None)])
def test_cold_marker_releases_pool_then_rereads_both_records(postgres, after_migration):
    rows, calls = postgres
    rows.extend((snapshot(ready=False), after_migration))
    assert read(500) is None
    assert calls == ["lease", "read", "released", "migrate", "lease", "read", "released"]


def test_marker_still_unavailable_after_migration_refuses(postgres):
    rows, calls = postgres
    rows.extend((snapshot(ready=False), snapshot(ready=False)))
    with pytest.raises(session_registry.SessionStoreError):
        read(500)
    assert calls.count("read") == 2 and calls.count("migrate") == 1


@pytest.mark.parametrize("bad", [snapshot(epoch="bad"), snapshot(epoch="true"), snapshot(epoch="NaN"), None,
                                 snapshot(ready=1), OSError("unavailable")])
def test_failed_or_malformed_snapshot_refuses(postgres, bad):
    rows, calls = postgres
    rows.append(bad)
    with pytest.raises(session_registry.SessionStoreError):
        read(500)
    assert calls == ["lease", "read", "released"]


def test_expiry_marks_session_only_after_epoch_and_sid_acceptance(postgres):
    rows, calls = postgres
    rows.extend((snapshot(epoch="501", expired=True), snapshot(sid=None), snapshot(revoked=True), snapshot(expired=True)))
    for _ in range(4):
        assert read(500) is None
    expiry, = [call for call in calls if isinstance(call, tuple)]
    assert expiry[1][-1] == SID


def test_sqlite_uses_existing_epoch_then_exact_session_lookup(monkeypatch):
    calls = []
    monkeypatch.setattr(record_documents, "using_postgres", lambda: False)
    monkeypatch.setattr(session_revocation, "is_revoked", lambda sub, iat: calls.append((sub, iat)) or iat == 499)
    expected = object()
    monkeypatch.setattr(session_registry, "current", lambda sid, principal: calls.append((sid, principal)) or expected)
    assert read(499) is None
    assert read(500) is expected
    assert calls == [(SUBJECT, 499), (SUBJECT, 500), (SID, f"user:{SUBJECT}")]
