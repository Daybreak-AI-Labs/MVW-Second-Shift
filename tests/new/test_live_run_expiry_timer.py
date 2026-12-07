"""Live-run expiry follows the dashboard's existing single timer owner."""
from __future__ import annotations

import asyncio
import threading
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from maverick_dashboard import app as dashboard


@pytest.mark.parametrize(("enabled", "setting", "expected_window", "delay"), [
    (True, None, 60.0, 15.0),
    (True, "12", 12.0, 3.0),
    (True, "1", 1.0, 1.0),
    (True, "0.1", 0.1, 1.0),
    (True, "0", None, 15.0),
    (True, "nan", None, 15.0),
    (True, "rejected", None, 15.0),
    (False, "1", None, 15.0),
])
def test_expiry_checks_only_the_deployment_workspace_and_bounds_its_cadence(
    monkeypatch, enabled, setting, expected_window, delay,
):
    from maverick import config, external_agents, live_run_expiry, paths, world_model

    monkeypatch.setenv("MAVERICK_TENANT", "installation")
    monkeypatch.setattr(config, "load_config", dict)
    monkeypatch.setattr(config, "config_source_errors", dict)
    if setting is None:
        monkeypatch.delenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", raising=False)
    else:
        monkeypatch.setenv("MAVERICK_ORPHAN_RECLAIM_SECONDS", setting)
    checked = []
    worlds = []
    sweeps = []

    def feature():
        checked.append(paths.current_tenant_id_strict())
        return enabled

    class CachedWorld:
        def _expire_live_external_goals(self, *, window, limit, expiry_signing_required):
            sweeps.append((paths.current_tenant_id_strict(), window, limit, expiry_signing_required))
            return 0

        def close(self):
            pytest.fail("The timer must not close the dashboard's cached world")

    cached = CachedWorld()

    def cached_world():
        worlds.append(paths.current_tenant_id_strict())
        return cached

    def reopen_world():
        pytest.fail("The timer must reuse the dashboard's cached world")

    monkeypatch.setattr(external_agents, "enabled", feature)
    monkeypatch.setattr(dashboard, "_world", cached_world)
    monkeypatch.setattr(world_model, "open_world", reopen_world)
    monkeypatch.setattr(live_run_expiry, "live_expiry_signing_required", lambda: True)
    if not enabled:
        def unnecessary_check():
            pytest.fail("Expiry settings should not be read when the agent API is disabled")

        monkeypatch.setattr(live_run_expiry, "live_run_window_seconds", unnecessary_check)

    request = paths.set_tenant("selected-in-browser")
    try:
        assert dashboard._sweep_live_runs_once() == delay
        assert paths.current_tenant_id_strict() == "selected-in-browser"
    finally:
        paths.reset_tenant(request)

    assert checked == ["installation"]
    assert worlds == ([] if expected_window is None else ["installation"])
    assert sweeps == ([] if expected_window is None else [("installation", expected_window, 50, True)])


@pytest.mark.asyncio
@pytest.mark.parametrize("multiworker", [False, True])
async def test_live_run_expiry_is_registered_with_the_existing_timer_owner(
    tmp_path, monkeypatch, multiworker,
):
    import anyio.to_thread

    from maverick import control_plane_lease, ops_alert, postgres_transactions, proxy_auth
    from maverick_dashboard import worker_coordination

    root = tmp_path if multiworker else None
    called = asyncio.Event()
    entered = []

    async def in_thread(function, *args, **kwargs):
        return function(*args, **kwargs)

    @asynccontextmanager
    async def timers(factories):
        assert not multiworker
        entered.extend(factories)
        called.set()
        yield

    async def lead_timers(actual_root, factories):
        assert multiworker and actual_root == root
        entered.extend(factories)
        called.set()
        await asyncio.Future()

    monkeypatch.setattr(control_plane_lease, "current", object)
    monkeypatch.setattr(control_plane_lease, "acquire", lambda **_opts: None)
    monkeypatch.setattr(postgres_transactions, "open_postgres_pools", lambda: None)
    monkeypatch.setattr(postgres_transactions, "close_postgres_pools", lambda **_opts: None)
    monkeypatch.setattr(ops_alert, "warn_if_alerts_cannot_reach_anyone", lambda: None)
    monkeypatch.setattr(proxy_auth, "warn_if_untrusted_proxy_config", lambda: None)
    monkeypatch.setattr(worker_coordination, "active_root", lambda: root)
    monkeypatch.setattr(worker_coordination, "guard_supervisor", lambda: None)
    monkeypatch.setattr(worker_coordination, "close_rate_connections", lambda: None)
    monkeypatch.setattr(worker_coordination, "timers", timers)
    monkeypatch.setattr(worker_coordination, "lead_timers", lead_timers)
    monkeypatch.setattr(anyio.to_thread, "current_default_thread_limiter",
                        lambda: SimpleNamespace(total_tokens=40))
    monkeypatch.setattr(dashboard, "_assert_dashboard_auth_configured", lambda: None)
    monkeypatch.setattr(dashboard, "_warm_dashboard_worker", lambda: None)
    monkeypatch.setattr(dashboard, "run_in_threadpool", in_thread)

    async with dashboard._lifespan(dashboard.app):
        await asyncio.wait_for(called.wait(), timeout=1)
        assert entered.count(dashboard._live_run_expiry_loop) == 1
        assert entered.count(dashboard._live_run_expiry_audit_loop) == 1


@pytest.mark.asyncio
async def test_shutdown_drains_the_inflight_expiry_sweep(monkeypatch):
    event_loop = asyncio.get_running_loop()
    started = asyncio.Event()
    release = threading.Event()
    finished = []

    def sweep():
        event_loop.call_soon_threadsafe(started.set)
        assert release.wait(timeout=5)
        finished.append(True)
        return 15.0

    monkeypatch.setattr(dashboard, "_sweep_live_runs_once", sweep)
    task = asyncio.create_task(dashboard._live_run_expiry_loop())
    try:
        await asyncio.wait_for(started.wait(), timeout=1)
        task.cancel()
        await asyncio.sleep(0)
        assert not task.done() and not finished
    finally:
        release.set()
        with pytest.raises(asyncio.CancelledError):
            await asyncio.wait_for(task, timeout=1)
    assert finished == [True]


@pytest.mark.asyncio
async def test_failed_timer_pass_backs_off_then_resumes(monkeypatch, caplog):
    attempts = []
    delays = []

    def sweep():
        attempts.append(True)
        if len(attempts) == 1:
            raise RuntimeError("private storage internals")
        return 1.0

    async def sleep(delay):
        delays.append(delay)
        if len(delays) == 2:
            raise asyncio.CancelledError

    monkeypatch.setattr(dashboard, "_sweep_live_runs_once", sweep)
    monkeypatch.setattr(dashboard, "asyncio", SimpleNamespace(
        sleep=sleep, CancelledError=asyncio.CancelledError,
    ))

    with pytest.raises(asyncio.CancelledError):
        await dashboard._live_run_expiry_loop()

    assert attempts == [True, True]
    assert delays == [15.0, 1.0]
    assert "scheduled live-run expiry check failed" in caplog.text
    assert "private storage internals" not in caplog.text
