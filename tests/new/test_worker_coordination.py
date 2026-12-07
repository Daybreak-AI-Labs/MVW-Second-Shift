"""Several web workers still have one owner of timers and admission limits."""
from __future__ import annotations

import asyncio
import multiprocessing
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from queue import Empty
from types import ModuleType

import pytest


def _leader(root, notices):
    from maverick_dashboard.worker_coordination import lead_timers

    async def heartbeat():
        notices.put(os.getpid())
        await asyncio.Future()

    asyncio.run(lead_timers(Path(root), (heartbeat,), interval=0.03))


def _hold_slots(root, count, notices):
    from maverick_dashboard.worker_coordination import take_slot

    held = [take_slot(Path(root), "admitted-test", 4) for _ in range(count)]
    notices.put(sum(value is not None for value in held))
    time.sleep(15)
    for value in held:
        if value is not None:
            value.release()


@pytest.mark.parametrize("mode", ["shared", "single-worker", "other-platform", "unavailable-protocol",
                                  "per-worker", "startup-failure", "missing-credential"])
def test_listener_cli_keeps_the_supervisor_and_peer_policy(monkeypatch, mode):
    import uvicorn

    from maverick import logging_config, proxy_auth
    from maverick_dashboard import app as dashboard
    from maverick_dashboard import worker_coordination

    events = []

    @contextmanager
    def supervisor(workers):
        events.append(("enter", workers))
        try:
            yield
        finally:
            events.append(("exit", workers))

    def check_launch(target, *, host, port, proxy_headers, forwarded_allow_ips, log_level):
        assert target == (dashboard.app if mode == "single-worker" else "maverick_dashboard.app:app")
        assert (host, port) == ("127.0.0.1", 8123)
        assert proxy_headers is False and forwarded_allow_ips == "127.0.0.2" and log_level == "info"

    http_protocols = []

    def shared(target, *, workers, **options):
        http_protocols.append(options.pop("http", None))
        check_launch(target, **options)
        events.append(("shared", workers))

    class ListenerError(RuntimeError):
        pass

    def per_worker(target, *, count, **options):
        check_launch(target, **options)
        events.append(("per-worker", count))
        if mode == "startup-failure":
            raise ListenerError("A worker could not start its listener.")

    host = "0.0.0.0" if mode == "missing-credential" else "127.0.0.1"
    argv = ["second-shift", "--host", host, "--port", "8123"]
    shared_modes = ("shared", "single-worker", "other-platform", "unavailable-protocol")
    if mode not in shared_modes:
        argv.append("--per-worker-listeners")
    listener = ModuleType("maverick_dashboard.worker_listener")
    listener.WorkerListenerError = ListenerError
    listener.serve = per_worker
    monkeypatch.setitem(sys.modules, listener.__name__, listener)
    if mode == "unavailable-protocol":
        monkeypatch.setitem(sys.modules, "maverick_dashboard.shared_http", None)
    monkeypatch.setattr(sys, "argv", argv)
    monkeypatch.setattr(sys, "platform", "darwin" if mode == "other-platform" else "linux")
    monkeypatch.setattr(dashboard, "_dashboard_token", lambda: "")
    monkeypatch.setattr(logging_config, "configure_logging", lambda: None)
    monkeypatch.setattr(proxy_auth, "uvicorn_launch_kwargs",
                        lambda: {"proxy_headers": False, "forwarded_allow_ips": "127.0.0.2"})
    workers = 1 if mode == "single-worker" else 4
    monkeypatch.setattr(worker_coordination, "worker_count", lambda: workers)
    monkeypatch.setattr(worker_coordination, "supervisor", supervisor)
    monkeypatch.setattr(uvicorn, "run", shared)

    if mode == "missing-credential":
        with pytest.raises(SystemExit, match="Refusing to bind"):
            dashboard.main()
        assert events == []
        return
    if mode == "startup-failure":
        with pytest.raises(SystemExit, match="A worker could not start its listener"):
            dashboard.main()
    else:
        dashboard.main()
    assert events == [("enter", workers), ("shared" if mode in shared_modes else "per-worker", workers),
                      ("exit", workers)]
    if mode == "shared":
        from maverick_dashboard.shared_http import SharedTCPProtocol

        assert http_protocols == [SharedTCPProtocol]
    else:
        assert http_protocols == ([None] if mode in shared_modes else [])


def test_only_one_process_runs_the_timers_and_another_takes_over(tmp_path):
    ctx = multiprocessing.get_context("spawn")
    notices = ctx.Queue()
    first = ctx.Process(target=_leader, args=(str(tmp_path), notices))
    second = ctx.Process(target=_leader, args=(str(tmp_path), notices))
    try:
        first.start()
        assert notices.get(timeout=10) == first.pid
        second.start()
        with pytest.raises(Empty):
            notices.get(timeout=0.5)
        first.kill()
        first.join(5)
        assert notices.get(timeout=10) == second.pid
    finally:
        for process in (first, second):
            if process.is_alive():
                process.kill()
            if process.pid:
                process.join(5)
        notices.close()


def test_admission_limit_is_shared_and_worker_exit_frees_its_slots(tmp_path):
    from maverick_dashboard.worker_coordination import take_slot

    ctx = multiprocessing.get_context("spawn")
    notices = ctx.Queue()
    first = ctx.Process(target=_hold_slots, args=(str(tmp_path), 3, notices))
    second = ctx.Process(target=_hold_slots, args=(str(tmp_path), 3, notices))
    try:
        first.start()
        assert notices.get(timeout=10) == 3
        second.start()
        assert notices.get(timeout=10) == 1
        assert take_slot(tmp_path, "admitted-test", 4) is None
        first.kill()
        first.join(5)
        held = take_slot(tmp_path, "admitted-test", 4)
        assert held is not None
        held.release()
    finally:
        for process in (first, second):
            if process.is_alive():
                process.kill()
            if process.pid:
                process.join(5)
        notices.close()


def _finish_job(root, notices, done):
    from maverick_dashboard.ops_jobs import _Store
    from maverick_dashboard.worker_coordination import WORKER_ROOT

    os.environ[WORKER_ROOT] = root
    jobs = _Store()
    job_id = jobs.start(owner="person", tenant="workspace", kind="test", work=lambda: {"_private": "result"})
    notices.put(job_id)
    done.wait(10)


def test_one_worker_can_consume_another_workers_result_once(tmp_path, monkeypatch):
    from maverick_dashboard.ops_jobs import _Store
    from maverick_dashboard.worker_coordination import WORKER_ROOT

    monkeypatch.setenv(WORKER_ROOT, str(tmp_path))
    ctx = multiprocessing.get_context("spawn")
    notices = ctx.Queue()
    done = ctx.Event()
    process = ctx.Process(target=_finish_job, args=(str(tmp_path), notices, done))
    try:
        process.start()
        job_id = notices.get(timeout=10)
        jobs = _Store()
        owner = {"owner": "person", "tenant": "workspace", "kind": "test"}
        for _ in range(80):
            status = jobs.get(job_id, **owner)
            if status and status["state"] == "done":
                break
            time.sleep(0.02)
        assert status and status["result"] == {}
        assert jobs.consume(job_id, **{**owner, "tenant": "another workspace"}) is None
        assert jobs.consume(job_id, **owner) == {"_private": "result"}
        assert jobs.consume(job_id, **owner) is None
    finally:
        done.set()
        process.join(5)
        if process.is_alive():
            process.kill()
            process.join(5)
        notices.close()


def test_admin_operation_refuses_concurrent_worker(tmp_path, monkeypatch):
    import threading

    from maverick.control_plane_lease import try_dashboard_operation
    from maverick_dashboard.worker_coordination import WORKER_ROOT, take_slot

    monkeypatch.setenv(WORKER_ROOT, str(tmp_path))
    held = take_slot(tmp_path, "operation-platform-check", 1)
    assert held is not None
    try:
        with try_dashboard_operation(threading.Lock(), "platform-check") as acquired:
            assert not acquired
    finally:
        held.release()
    with try_dashboard_operation(threading.Lock(), "platform-check") as acquired:
        assert acquired


def test_worker_cannot_serve_after_supervisor_has_left(monkeypatch):
    from maverick_dashboard.worker_coordination import guard_supervisor

    monkeypatch.setenv("MAVERICK_DASHBOARD_WORKER_PARENT", str(os.getpid()))
    with pytest.raises(RuntimeError, match="supervisor"):
        guard_supervisor()


def test_rate_preflight_can_read_during_another_workers_write(monkeypatch):
    from maverick import control_plane_lease, world_model_backends
    from maverick_dashboard import worker_coordination as coordination

    monkeypatch.setattr(world_model_backends, "is_postgres_configured", lambda: True)
    monkeypatch.setattr(control_plane_lease, "acquire", lambda **_: object())
    monkeypatch.setattr(control_plane_lease, "release", lambda: None)
    bucket = ("refused", "address")
    with coordination.supervisor(4):
        root = coordination.active_root()
        assert coordination.rate_allowed(root, "ekko", bucket, 1, 10)
        with coordination._rate_connection(root) as writer:
            writer.execute("BEGIN IMMEDIATE")
            assert not coordination.rate_allowed(root, "ekko", bucket, 1, 10, count_hit=False)
            assert coordination.rate_allowed(root, "ekko", ("refused", "another"), 1, 10, count_hit=False)


def test_shared_rate_caps_count_active_buckets_and_only_recent_hits(monkeypatch):
    from maverick import control_plane_lease, world_model_backends
    from maverick_dashboard import worker_coordination as coordination

    monkeypatch.setattr(world_model_backends, "is_postgres_configured", lambda: True)
    monkeypatch.setattr(control_plane_lease, "acquire", lambda **_: object())
    monkeypatch.setattr(control_plane_lease, "release", lambda: None)
    clock = iter((0.0, 30.0, 35.0, 59.99, 60.0, 60.0, 60.0))
    monkeypatch.setattr(coordination.time, "monotonic", lambda: next(clock))
    first, second = ("instructions", "first"), ("instructions", "second")
    with coordination.supervisor(4):
        root = coordination.active_root()
        assert coordination.rate_allowed(root, "ekko", first, 2, 1)
        assert coordination.rate_allowed(root, "ekko", first, 2, 1)
        assert not coordination.rate_allowed(root, "ekko", second, 2, 1, count_hit=False)
        assert not coordination.rate_allowed(root, "ekko", first, 2, 1)
        assert coordination.rate_allowed(root, "ekko", first, 2, 1, count_hit=False)
        assert coordination.rate_allowed(root, "ekko", first, 2, 1)
        assert not coordination.rate_allowed(root, "ekko", first, 2, 1, count_hit=False)


def test_recorder_counter_reuses_a_connection_and_sees_other_connections(monkeypatch):
    from maverick import control_plane_lease, world_model_backends
    from maverick_dashboard import worker_coordination as coordination

    monkeypatch.setattr(world_model_backends, "is_postgres_configured", lambda: True)
    monkeypatch.setattr(control_plane_lease, "acquire", lambda **_: object())
    monkeypatch.setattr(control_plane_lease, "release", lambda: None)
    calls = []
    connect = coordination.sqlite3.connect

    def track(file, *args, **kwargs):
        calls.append(file)
        return connect(file, *args, **kwargs)

    bucket = ("instructions", "device")
    with coordination.supervisor(4):
        root = coordination.active_root()
        monkeypatch.setattr(coordination.sqlite3, "connect", track)
        assert coordination.rate_allowed(root, "ekko", bucket, 2, 10_000)
        assert coordination.rate_allowed(root, "ekko", bucket, 2, 10_000, count_hit=False)
        assert len(calls) == 1
        with connect(calls[0]) as other:
            other.execute("DELETE FROM rate_windows")
        assert coordination.rate_allowed(root, "ekko", bucket, 1, 10_000)
        assert not coordination.rate_allowed(root, "ekko", bucket, 1, 10_000)


def test_recorder_counters_can_write_while_the_agent_counter_is_busy(monkeypatch):
    from maverick import control_plane_lease, world_model_backends
    from maverick_dashboard import worker_coordination as coordination

    monkeypatch.setattr(world_model_backends, "is_postgres_configured", lambda: True)
    monkeypatch.setattr(control_plane_lease, "acquire", lambda **_: object())
    monkeypatch.setattr(control_plane_lease, "release", lambda: None)
    with coordination.supervisor(4):
        root = coordination.active_root()
        with coordination._rate_connection(root) as writer:
            writer.execute("BEGIN IMMEDIATE")
            assert coordination.rate_allowed(root, "ekko", ("instructions", "device"), 1, 10_000)
            assert not coordination.rate_allowed(root, "ekko", ("instructions", "device"), 1, 10_000)


def test_agent_rates_distribute_buckets_while_preserving_per_agent_quota(monkeypatch, tmp_path):
    from contextlib import closing

    from maverick_dashboard import worker_coordination as coordination

    coordination._initialize_rates(tmp_path)
    filenames = []
    connect = coordination.sqlite3.connect

    def track(file, *args, **kwargs):
        filenames.append(file)
        return connect(file, *args, **kwargs)

    monkeypatch.setattr(coordination.sqlite3, "connect", track)
    try:
        first = ("screen", "first")
        second = ("screen", "second")
        assert coordination.rate_allowed(tmp_path, "external", first, 1, 10_000)
        with closing(connect(filenames[0])) as writer, writer:
            writer.execute("BEGIN IMMEDIATE")
            assert coordination.rate_allowed(tmp_path, "external", second, 1, 10_000)
        assert not coordination.rate_allowed(tmp_path, "external", first, 1, 10_000)
        assert len(filenames) == 2
        assert filenames[0] != filenames[1]
    finally:
        coordination.close_rate_connections()


def test_busy_agent_rate_store_tells_client_to_retry_before_action(monkeypatch, tmp_path):
    import sqlite3

    from fastapi import HTTPException

    from maverick_dashboard import external_gateway, worker_coordination

    error = sqlite3.OperationalError("database is locked")
    error.sqlite_errorcode = sqlite3.SQLITE_BUSY

    def busy(*args):
        raise error

    monkeypatch.setattr(worker_coordination, "active_root", lambda: tmp_path)
    monkeypatch.setattr(worker_coordination, "rate_allowed", busy)
    with pytest.raises(HTTPException) as refusal:
        external_gateway._rate_limit("test-agent", "screen")
    assert refusal.value.status_code == 503
    assert refusal.value.headers == {"Retry-After": "1", "X-Second-Shift-Admission": "busy"}


def test_agent_rates_do_not_wait_indefinitely_for_a_local_connection(monkeypatch, tmp_path):
    from concurrent.futures import ThreadPoolExecutor

    from fastapi import HTTPException

    from maverick_dashboard import external_gateway
    from maverick_dashboard import worker_coordination as coordination

    coordination._initialize_rates(tmp_path)
    monkeypatch.setattr(coordination, "active_root", lambda: tmp_path)
    monkeypatch.setattr(coordination, "_AGENT_RATE_LOCK_TIMEOUT", 0.01, raising=False)
    try:
        external_gateway._rate_limit("test-agent", "screen")
        lock, _ = next(entry for key, entry in coordination._RATE_CONNECTIONS.items() if key[1] == tmp_path)
        with ThreadPoolExecutor(max_workers=1) as pool, lock:
            waiting = pool.submit(external_gateway._rate_limit, "test-agent", "screen")
            with pytest.raises(HTTPException) as refusal:
                waiting.result(timeout=2)
        assert refusal.value.status_code == 503
        assert refusal.value.headers == {"Retry-After": "1", "X-Second-Shift-Admission": "busy"}
        external_gateway._rate_limit("test-agent", "screen")
    finally:
        coordination.close_rate_connections()


def test_workers_can_install_postgres_row_policies_together(records_in_postgres, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier

    from maverick.world_model_backends.postgres import PostgresWorldModel

    monkeypatch.setenv("MAVERICK_PG_RLS", "1")
    opening = Barrier(4, timeout=10)
    fill = PostgresWorldModel._fill_stamped_tenants

    def synchronized_fill(world):
        opening.wait()
        fill(world)

    monkeypatch.setattr(PostgresWorldModel, "_fill_stamped_tenants", synchronized_fill)

    def boot(_):
        PostgresWorldModel(dsn=records_in_postgres).close()

    with ThreadPoolExecutor(max_workers=4) as workers:
        list(workers.map(boot, range(4)))


@pytest.mark.asyncio
async def test_only_exhausted_gateway_admission_returns_retry_hint(monkeypatch):
    from fastapi import HTTPException

    from maverick_dashboard import app as dashboard

    monkeypatch.setattr(dashboard, "_EXTERNAL_BODY_SLOTS", 1)
    slot = await dashboard._take_external_body_slot(False)
    try:
        with pytest.raises(HTTPException) as failure:
            await dashboard._take_external_body_slot(False)
        assert failure.value.status_code == 503
        assert failure.value.headers == {"Retry-After": "1", "X-Second-Shift-Admission": "busy"}
    finally:
        slot.release()
    (await dashboard._take_external_body_slot(False)).release()


@pytest.mark.asyncio
async def test_recorder_traffic_has_bounded_slots_separate_from_agent_requests(tmp_path, monkeypatch):
    from fastapi import HTTPException

    from maverick_dashboard import app as dashboard
    from maverick_dashboard import worker_coordination as coordination

    monkeypatch.setenv(coordination.WORKER_ROOT, str(tmp_path))
    monkeypatch.setattr(dashboard, "_EXTERNAL_BODY_SLOTS", 1)
    monkeypatch.setattr(dashboard, "_RECORDER_BODY_SLOTS", 1, raising=False)
    agent = await dashboard._take_external_body_slot(False)
    try:
        def no_kernel_slot(*_args):
            pytest.fail("Recorder admission polled process locks.")

        monkeypatch.setattr(coordination, "take_slot", no_kernel_slot)
        recorder = await dashboard._take_external_body_slot(False, recorder=True)
        try:
            with pytest.raises(HTTPException) as failure:
                await dashboard._take_external_body_slot(False, recorder=True)
            assert failure.value.status_code == 503
        finally:
            recorder.release()
    finally:
        agent.release()


@pytest.mark.asyncio
async def test_poll_admission_leaves_room_for_recorder_handovers(monkeypatch):
    from maverick_dashboard import app as dashboard

    monkeypatch.setattr(dashboard, "_RECORDER_POLL_SLOTS", 1, raising=False)
    monkeypatch.setattr(dashboard, "_RECORDER_BODY_SLOTS", 1)
    poll = await dashboard._take_external_body_slot(False, recorder=True, poll=True)
    try:
        handover = await dashboard._take_external_body_slot(False, recorder=True)
        handover.release()
    finally:
        poll.release()


def test_worker_warms_imported_page_templates_and_the_session_store(monkeypatch):
    from maverick import record_documents
    from maverick_dashboard import app as dashboard
    from maverick_dashboard import session_registry

    compiled = []
    prepared = []
    get_template = dashboard.templates.env.get_template
    monkeypatch.setattr(dashboard, "_world", lambda: None)
    monkeypatch.setattr(record_documents, "read_texts", lambda *_: ())
    monkeypatch.setattr(session_registry, "prepare_storage", lambda: prepared.append(True), raising=False)

    def track(name):
        compiled.append(name)
        return get_template(name)

    monkeypatch.setattr(dashboard.templates.env, "get_template", track)
    dashboard._warm_dashboard_worker()
    assert prepared == [True]
    assert {"external_agents.html", "_connect_guide.html", "_external_agent_actions.html"} <= set(compiled)
