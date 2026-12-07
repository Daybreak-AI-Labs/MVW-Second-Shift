"""Signed browser admission with a pooled, row-scoped PostgreSQL authority."""
from __future__ import annotations

import json
import os
import time

import pytest
from fastapi.testclient import TestClient

from maverick import keyed_records, postgres_scoped_sql, record_documents
from maverick.web_session import sign_session
from maverick_dashboard import oidc_login, session_registry, session_revocation

ORIGIN = "http://127.0.0.1"
STATUS = "/auth/session/status"
SECRET = "test-only-browser-signature"  # pragma: allowlist secret


@pytest.fixture
def installation(tmp_path, monkeypatch):
    bootstrap = os.environ.get("MAVERICK_PG_DSN", "")
    if not bootstrap:
        pytest.skip("MAVERICK_PG_DSN not set (no Postgres test service)")
    psycopg = pytest.importorskip("psycopg")
    pytest.importorskip("psycopg_pool")
    from maverick import config, postgres_transactions, world_model
    from maverick_dashboard.app import app
    from tools.load_check import test_database as isolated_database

    monkeypatch.setenv("MAVERICK_HOME", str(tmp_path))
    monkeypatch.setenv("MAVERICK_CONFIG", str(tmp_path / "config.toml"))
    monkeypatch.setenv("MAVERICK_SECURE_DEFAULT", os.environ.get("MAVERICK_TEST_SECURE_DEFAULT", "0"))
    (tmp_path / "config.toml").write_text("", encoding="utf-8")
    monkeypatch.setattr(world_model, "DEFAULT_DB", tmp_path / "world.db")
    for name in ("MAVERICK_DASHBOARD_TOKEN", "MAVERICK_DASHBOARD_ADMINS", "MAVERICK_PROXY_AUTH",
                 "MAVERICK_TENANT_BY_USER", "MAVERICK_MFA_REQUIRE", "MAVERICK_CLIENT_ID"):
        monkeypatch.delenv(name, raising=False)
    for name, value in {
        "MAVERICK_WORLD_BACKEND": "postgres", "MAVERICK_PG_POOL_SIZE": "1",
        "MAVERICK_TENANT": "session-test-a", "MAVERICK_DASHBOARD_REQUIRE_AUTH": "1",
        "MAVERICK_OIDC_ENABLED": "1", "MAVERICK_OIDC_ISSUER": "https://login.example.test/t/v2.0",
        "MAVERICK_OIDC_AUDIENCE": "test", "MAVERICK_OIDC_CLIENT_ID": "test",
        "MAVERICK_OIDC_CLIENT_SECRET": "test-client-secret",  # pragma: allowlist secret
        "MAVERICK_OIDC_JWKS_URI": "https://login.example.test/t/keys",
        "MAVERICK_OIDC_REDIRECT_URI": f"{ORIGIN}/auth/callback",
        "MAVERICK_OIDC_SESSION_SECRET": SECRET,
        "MAVERICK_OIDC_AUTHORIZATION_ENDPOINT": "https://login.example.test/t/authorize",
        "MAVERICK_OIDC_TOKEN_ENDPOINT": "https://login.example.test/t/token",
    }.items():
        monkeypatch.setenv(name, value)

    with isolated_database(bootstrap) as (_, _, dsn):
        monkeypatch.setenv("MAVERICK_PG_DSN", dsn)
        pools = {}
        monkeypatch.setattr(postgres_transactions, "_POOLS", pools)
        # The test client skips startup. Another test's lifespan may have
        # closed pool admission in this process.
        monkeypatch.setattr(postgres_transactions, "_CLOSED", False)
        monkeypatch.setattr(postgres_transactions, "_CLOSER", None)
        monkeypatch.setattr(postgres_transactions, "_CLOSE_FAILED", False)
        config.reset_config_cache()
        try:
            with psycopg.connect(dsn) as database:
                assert database.execute(
                    "SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = current_user",
                ).fetchone() == (False, False)
            client = TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN}, follow_redirects=False)
            yield client, dsn
        finally:
            for entry in pools.values():
                entry.pool.close()
            config.reset_config_cache()


def _signed_payload(subject, at, *, sid=None):
    payload = {"sub": subject, "iat": at, "exp": at + 600}
    if sid is not None:
        payload["sid"] = sid
    return sign_session(payload, SECRET)


def _issue(subject="alice", *, at=None):
    issued_at = time.time() - 5 if at is None else at
    sid = session_registry.new_sid()
    session_registry.register(sid=sid, principal=f"user:{subject}", via="session", mfa=False, mfa_at=None,
                              issued_at=issued_at, expires_at=issued_at + 600, ip="127.0.0.1", user_agent="test")
    return sid, issued_at, _signed_payload(subject, issued_at, sid=sid)


def _status(client, cookie):
    client.cookies.set(oidc_login.SESSION_COOKIE, cookie)
    return client.get(STATUS)


def _assert_active(client, cookie):
    response = _status(client, cookie)
    assert response.status_code == 200, response.text
    assert response.json()["signed_in"] is True


def test_warm_signed_admission_reads_both_authorities_and_observes_each_revocation(installation, monkeypatch):
    client, _ = installation
    session_revocation.revoke_principal("unrelated", at=time.time())  # a ready marker and no Alice epoch
    sid, _, cookie = _issue()
    observed = []
    fallback = []
    execute = postgres_scoped_sql._Queries.execute
    revocation_epoch = session_revocation.revocation_epoch

    def track(queries, statement, params=()):
        if "epoch_ready" in statement.lower():
            observed.append(statement)
        return execute(queries, statement, params)

    def read_epoch(subject):
        fallback.append(subject)
        return revocation_epoch(subject)

    monkeypatch.setattr(postgres_scoped_sql._Queries, "execute", track)
    monkeypatch.setattr(session_revocation, "revocation_epoch", read_epoch)
    _assert_active(client, cookie)
    assert len(observed) == 1
    assert fallback == []
    assert keyed_records.TABLE in observed[0] and "JOIN sessions" in observed[0]
    assert session_registry.revoke(sid, by="user:alice") is not None
    assert _status(client, cookie).status_code == 401

    _, issued, second = _issue()
    _assert_active(client, second)
    cutoff = issued + 1
    session_revocation.revoke_principal("alice", at=cutoff)
    assert _status(client, second).status_code == 401
    _, _, current = _issue(at=cutoff)
    _assert_active(client, current)
    _assert_active(client, _signed_payload("alice", cutoff))
    assert _status(client, _signed_payload("alice", issued)).status_code == 401


def test_signed_session_uses_exact_subject_sid_and_deployment_scope(installation, monkeypatch):
    import psycopg

    from maverick import postgres_transactions

    client, dsn = installation
    sid, issued, cookie = _issue()
    _assert_active(client, cookie)
    assert len(postgres_transactions._POOLS) == 1
    assert next(iter(postgres_transactions._POOLS.values())).pool.max_size == 1
    with psycopg.connect(dsn) as database:
        assert database.execute("SELECT relforcerowsecurity FROM pg_class WHERE oid = 'sessions'::regclass").fetchone() == (True,)
        assert database.execute("SELECT count(*) FROM sessions").fetchone() == (0,)

    assert _status(client, _signed_payload("other", issued, sid=sid)).status_code == 401
    assert _status(client, _signed_payload("alice", issued, sid=session_registry.new_sid())).status_code == 401
    monkeypatch.setenv("MAVERICK_TENANT", "session-test-b")
    _, _, other_scope = _issue()
    _assert_active(client, other_scope)
    assert _status(client, cookie).status_code == 401
    monkeypatch.setenv("MAVERICK_TENANT", "session-test-a")
    assert _status(client, other_scope).status_code == 401
    _assert_active(client, cookie)


def test_cold_marker_imports_a_revocation_before_admitting_a_session(installation):
    client, _ = installation
    _, issued, old = _issue()
    cutoff = issued + 1
    record_documents.at(session_revocation._path()).write_text(json.dumps({"alice": cutoff}))
    assert _status(client, old).status_code == 401
    assert record_documents.at(session_revocation._path()).read_text() is None
    assert session_revocation.revocation_epoch("alice") == cutoff
    _, _, fresh = _issue(at=cutoff)
    _assert_active(client, fresh)


def test_cold_import_does_not_keep_an_older_session_row(installation, monkeypatch):
    client, _ = installation
    sid, _, cookie = _issue()
    epoch = session_revocation.revocation_epoch
    reads = []

    def revoke_after_import(subject):
        floor = epoch(subject)
        reads.append(subject)
        assert session_registry.revoke(sid, by="user:alice") is not None
        return floor

    monkeypatch.setattr(session_revocation, "revocation_epoch", revoke_after_import)
    assert _status(client, cookie).status_code == 401
    assert reads == ["alice"]


def test_corrupt_epoch_refuses_the_session_with_ready_and_cold_markers(installation):
    client, _ = installation
    _, _, cookie = _issue()
    old_store = record_documents.at(session_revocation._path())
    old_store.write_text("{bad legacy data")
    assert _status(client, cookie).status_code == 401
    assert old_store.read_text() == "{bad legacy data"

    old_store.write_text("{}")
    _assert_active(client, cookie)
    with session_revocation._keyed().transaction(session_revocation._migrate, write=True) as collection:
        collection.rows("people").put("alice", "true")
    assert _status(client, cookie).status_code == 401
    _, _, other = _issue("other")
    _assert_active(client, other)
