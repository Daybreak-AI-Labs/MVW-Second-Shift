"""The local benchmark keeps the dashboard's native listener choices."""
from __future__ import annotations

import os
import sys
from contextlib import contextmanager
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
import uvicorn

from maverick_dashboard import app as dashboard
from maverick_dashboard import worker_coordination, worker_listener
from tools import load_check


@pytest.mark.parametrize("mode", ["native-shared", "native-per-worker"])
def test_native_benchmark_keeps_dashboard_launch_options(monkeypatch, mode):
    events = []

    @contextmanager
    def supervisor(count):
        assert count == 4
        events.append("supervisor entered")
        try:
            yield
        finally:
            events.append("supervisor exited")

    def shared(target, **options):
        assert mode == "native-shared"
        assert options.pop("workers") == 4
        if sys.platform == "linux":
            from maverick_dashboard.shared_http import SharedTCPProtocol

            assert options.pop("http") is SharedTCPProtocol
        launched(target, options)

    def per_worker(target, **options):
        assert mode == "native-per-worker"
        assert options.pop("count") == 4
        launched(target, options)

    def launched(target, options):
        assert target == "tools.load_check_native:app"
        assert options == {"host": "127.0.0.1", "port": 12345, "log_level": "warning",
                           "proxy_headers": False}
        assert sys.argv[1:5] == ["--host", "127.0.0.1", "--port", "12345"]
        assert ("--per-worker-listeners" in sys.argv) == (mode == "native-per-worker")
        events.append("launched")

    monkeypatch.setattr(uvicorn, "run", shared)
    monkeypatch.setattr(worker_listener, "serve", per_worker)
    monkeypatch.setattr(worker_coordination, "supervisor", supervisor)
    monkeypatch.setenv(worker_coordination.WORKER_COUNT, "2")
    argv = sys.argv

    load_check._serve_native_benchmark(12345, 4, mode)

    assert events == ["supervisor entered", "launched", "supervisor exited"]
    assert uvicorn.run is shared and worker_listener.serve is per_worker
    assert sys.argv is argv and os.environ[worker_coordination.WORKER_COUNT] == "2"


def test_native_benchmark_restores_launch_overrides_after_failure(monkeypatch):
    monkeypatch.delenv(worker_coordination.WORKER_COUNT, raising=False)
    argv, run, serve = sys.argv, uvicorn.run, worker_listener.serve

    def fail():
        assert sys.argv is not argv
        assert uvicorn.run is not run and worker_listener.serve is not serve
        assert os.environ[worker_coordination.WORKER_COUNT] == "4"
        raise RuntimeError("Synthetic launcher failure")

    monkeypatch.setattr(dashboard, "main", fail)
    with pytest.raises(RuntimeError, match="Synthetic launcher failure"):
        load_check._serve_native_benchmark(12345, 4, "native-shared")
    assert uvicorn.run is run and worker_listener.serve is serve
    assert sys.argv is argv and worker_coordination.WORKER_COUNT not in os.environ


@pytest.mark.parametrize("mode", ["fixture", "native-shared", "native-per-worker"])
def test_run_app_keeps_the_startup_payload_and_releases_native_reservation(monkeypatch, mode):
    from maverick import record_documents, teams_identity
    from maverick_dashboard import _shared, oidc_login, rbac, sign_in_roles

    reserved = False

    @contextmanager
    def reservation(workers):
        nonlocal reserved
        assert workers == 4
        reserved = True
        try:
            yield listener
        finally:
            reserved = False

    @contextmanager
    def supervisor(workers):
        assert mode == "fixture" and workers == 4
        yield

    def fixture_launch(passed, workers):
        assert mode == "fixture" and reserved and passed is listener and workers == 4
        calls.append(mode)

    def native_launch(port, workers, native_mode):
        assert not reserved and port == 12345 and workers == 4 and native_mode == mode
        calls.append(native_mode)

    listener = SimpleNamespace(getsockname=lambda: ("127.0.0.1", 12345))
    calls = []
    pipe = Mock()
    monkeypatch.setenv("MAVERICK_AUDIT_SIGNING_KEY", "synthetic-signing-fixture")
    monkeypatch.setattr(load_check, "_benchmark_listener", reservation)
    monkeypatch.setattr(load_check, "_serve_benchmark", fixture_launch)
    monkeypatch.setattr(load_check, "_serve_native_benchmark", native_launch, raising=False)
    monkeypatch.setattr(load_check, "configure_app", Mock(return_value="session-signing-fixture"))
    monkeypatch.setattr(load_check, "teams_test_token", lambda: "teams-fixture")
    monkeypatch.setattr(_shared, "_world", lambda: SimpleNamespace(ping=lambda: True))
    monkeypatch.setattr(rbac, "store_path", lambda: "unused")
    monkeypatch.setattr(record_documents, "at", Mock())
    monkeypatch.setattr(teams_identity, "link", Mock())
    monkeypatch.setattr(oidc_login, "mint_browser_session", lambda _request, *, sub, **_kw: f"session:{sub}")
    monkeypatch.setattr(sign_in_roles, "session_extra", lambda _claims: {})
    monkeypatch.setattr(worker_coordination, "supervisor", supervisor)

    args = (pipe, "directory", "disposable-dsn", 2, 8, 4)
    if mode == "fixture":
        load_check.run_app(*args)
    else:
        load_check.run_app(*args, listener_mode=mode)

    load_check.configure_app.assert_called_once_with("directory", "http://127.0.0.1:12345", "disposable-dsn", 8, 0)
    pipe.send.assert_called_once_with(("http://127.0.0.1:12345", "session:load-admin",
                                       ["session:load-person-0", "session:load-person-1"], "teams-fixture"))
    pipe.close.assert_called_once()
    assert calls == [mode] and not reserved


def test_bad_listener_mode_fails_before_fixture_setup(monkeypatch):
    setup = Mock()
    monkeypatch.setattr(load_check, "_benchmark_listener", setup)
    with pytest.raises(ValueError, match="listener mode"):
        load_check.run_app(None, "directory", "disposable-dsn", 1, 8, listener_mode="unknown")
    setup.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(("method", "path", "status", "marked"), [
    ("GET", "/readyz", 200, True),
    ("GET", "/readyz", 503, False),
    ("HEAD", "/readyz", 200, False),
    ("GET", "/livez", 200, False),
    ("GET", "/approvals", 200, False),
])
async def test_only_successful_native_readiness_has_a_worker_id(method, path, status, marked):
    messages = []

    async def child(_scope, _receive, send):
        await send({"type": "http.response.start", "status": status, "headers": [(b"cache-control", b"no-store")]})
        await send({"type": "http.response.body", "body": b"unchanged"})

    async def capture(message):
        messages.append(message)

    app = load_check._with_worker_readiness(child)
    await app({"type": "http", "method": method, "path": path}, None, capture)
    headers = [(b"cache-control", b"no-store")]
    if marked:
        headers.append((b"x-second-shift-benchmark-worker", str(os.getpid()).encode("ascii")))
    assert messages == [
        {"type": "http.response.start", "status": status, "headers": headers},
        {"type": "http.response.body", "body": b"unchanged"},
    ]
