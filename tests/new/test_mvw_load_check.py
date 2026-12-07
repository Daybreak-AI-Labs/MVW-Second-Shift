"""The benchmark reports all required performance failures to its caller."""
from __future__ import annotations

import asyncio
import io
import json
import socket
import sys
from contextlib import nullcontext
from itertools import cycle
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import httpx
import psycopg
import pytest
import uvicorn
from uvicorn import supervisors

from tools import load_check, mvw_benchmark
from tools.load_check import OP_NAMES
from tools.load_check import test_database as load_database
from tools.mvw_benchmark import Workload, _TrafficClient, target_failures


@pytest.mark.parametrize(("workers", "legacy_supervisor"), [(1, False), (4, False), (4, True)])
def test_benchmark_hands_uvicorn_the_bound_tcp_socket(monkeypatch, workers, legacy_supervisor):
    launches = []

    def launch(config, sockets):
        assert config.workers == workers and config.backlog == 4096
        assert config.fd is None and config.lifespan == "on" and config.factory
        assert sockets == [listener]
        assert listener.family == socket.AF_INET
        assert listener.proto == (socket.IPPROTO_TCP if workers == 1 else 0)
        host, port = listener.getsockname()
        assert host == "127.0.0.1" and port > 0
        assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 0
        launches.append(config.workers)

    def run(server, sockets):
        launch(server.config, sockets)
        server.started = True

    class Supervisor:
        def __init__(self, config, sockets):
            self.config = config
            self.sockets = sockets

        def run(self):
            launch(self.config, self.sockets)

    class LegacySupervisor(Supervisor):
        def __init__(self, config, target, sockets):
            assert target.__self__.config is config
            super().__init__(config, sockets)

    monkeypatch.setattr(uvicorn.Server, "run", run)
    monkeypatch.setattr(supervisors, "Multiprocess", LegacySupervisor if legacy_supervisor else Supervisor)
    with load_check._benchmark_listener(workers) as listener:
        load_check._serve_benchmark(listener, workers)

    assert launches == [workers]
    assert listener.fileno() == -1


@pytest.mark.parametrize("workload_fails", [False, True])
def test_cleanup_reconnects_after_losing_the_monitor(records_in_postgres, workload_fails):
    class WorkloadFailed(Exception):
        pass

    with psycopg.connect(records_in_postgres, autocommit=True) as admin:
        try:
            with load_database(records_in_postgres) as (monitor, name, _):
                assert admin.execute("SELECT pg_terminate_backend(%s)", (monitor.info.backend_pid,)).fetchone() == (True,)
                if workload_fails:
                    raise WorkloadFailed
        except WorkloadFailed:
            assert workload_fails
        else:
            assert not workload_fails

        assert admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone() is None
        assert admin.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (name,)).fetchone() is None


def _sample(count, under, maximum=1, errors=None):
    return {"count": count, "under_target": under, "max_ms": maximum, "errors": errors or {}}


def _report():
    steady_pages = {name: _sample(count, under) for name, count, under in zip(
        OP_NAMES[:3], (667, 667, 666), (634, 633, 633), strict=True,
    )}
    return {
        "serial": {name: _sample(4, 4, 199) for name in OP_NAMES},
        "burst": {name: _sample(count, under) for name, count, under in zip(
            OP_NAMES[:3], (34, 33, 33), (32, 32, 31), strict=True,
        )},
        "steady": {**steady_pages, "Screen": _sample(400, 400), "Report run": _sample(400, 400), "Teams card": _sample(10, 10)},
        "burst500": {name: _sample(count, count) for name, count in zip(OP_NAMES[:3], (167, 167, 166), strict=True)},
        "steady25": {**steady_pages, "Screen": _sample(100, 100), "Report run": _sample(100, 100), "Teams card": _sample(10, 10)},
        "overload": {"Screen": _sample(100, 95), "Report run": _sample(100, 95)},
    }


def test_exact_thresholds_and_transport_failures_are_failures():
    report = _report()
    assert target_failures(report) == []
    report["serial"]["Screen"]["max_ms"] = 200
    report["burst"]["Home"]["under_target"] -= 1
    report["steady"]["Teams card"]["errors"] = {"TransportError": 1}
    report["overload"]["Report run"]["errors"] = {"503 gateway busy": 1}
    assert len(target_failures(report)) == 4


def test_steady_agent_failures_and_missing_reports_fail_the_gate():
    report = _report()
    report["steady"]["Screen"]["errors"] = {"screen refused": 1}
    del report["steady"]["Report run"]
    assert target_failures(report) == [
        "The steady workload did not record every scheduled request.",
        "A request failed during the steady workload.",
    ]


def test_an_incomplete_run_cannot_pass_the_release_targets():
    report = _report()
    report["burst"]["Home"]["count"] -= 1

    assert target_failures(report) == ["The burst workload did not record every scheduled request."]


@pytest.mark.parametrize("listener", [None, "native-shared", "native-per-worker"])
def test_worker_container_keeps_legacy_run_app_signature(monkeypatch, listener):
    payload = ["local fixture", 500, 8, False, 4, 8 * 1024**3, 4, 20_000, 0]
    if listener:
        payload.append(listener)

    launched = []

    def legacy_run_app(pipe, directory, dsn, people, pool, workers, population, recorders):
        launched.append((dsn, people, pool, workers, population, recorders))

    def native_run_app(*args, listener_mode):
        assert listener_mode == listener
        legacy_run_app(*args)

    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    monkeypatch.setattr(
        Path, "read_text",
        lambda value: {"cpu.max": "400000 100000", "memory.max": str(8 * 1024**3)}[value.name],
    )
    monkeypatch.setattr(mvw_benchmark, "run_app", native_run_app if listener else legacy_run_app)
    mvw_benchmark.inside()
    assert launched == [("local fixture", 500, 8, 4, 20_000, 0)]


@pytest.mark.parametrize("listener", [None, "native-shared", "native-per-worker"])
def test_cli_sends_listener_only_for_native_mode(monkeypatch, tmp_path, listener):
    native_output = "native access output\n"
    stdout = io.StringIO(json.dumps(["http://127.0.0.1:7654", "", [], ""]) + "\n" + native_output)
    stdin = Mock()

    async def measure(payload, args, monitor, database):
        assert payload[0] == "http://127.0.0.1:7654"
        assert args.listener == (listener or "fixture")
        return _report()

    monkeypatch.setenv("SECOND_SHIFT_LOAD_DSN", "local fixture")
    monkeypatch.setattr(mvw_benchmark, "test_database", lambda dsn: nullcontext((None, "fixture", "private fixture")))
    monkeypatch.setattr(mvw_benchmark.subprocess, "Popen", lambda *args, **kwargs: nullcontext(
        SimpleNamespace(stdin=stdin, stdout=stdout),
    ))
    monkeypatch.setattr(mvw_benchmark.subprocess, "run", Mock())
    monkeypatch.setattr(mvw_benchmark, "measure_resources", measure)
    arguments = ["mvw_benchmark", "--cpus", "4", "--memory-gib", "8", "--workers", "4",
                 "--output", str(tmp_path / "result.json")]
    if listener:
        arguments.extend(["--listener", listener])
    monkeypatch.setattr(sys, "argv", arguments)
    assert mvw_benchmark.main() == 0
    payload = ["private fixture", 500, 8, False, 4, 8 * 1024**3, 4, 0, 0]
    assert json.loads(stdin.write.call_args.args[0]) == payload + ([listener] if listener else [])
    assert stdout.read() == ("" if listener else native_output)


def test_native_per_worker_cli_rejects_one_worker(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(sys, "argv", ["mvw_benchmark", "--cpus", "4", "--memory-gib", "8",
                                     "--output", str(tmp_path / "result.json"), "--listener", "native-per-worker"])
    with pytest.raises(SystemExit, match="2"):
        mvw_benchmark.main()
    assert "at least two workers" in capsys.readouterr().err


@pytest.mark.asyncio
@pytest.mark.parametrize(("headers", "expected"), [
    (["101", "101", "102", "103"], {101, 102, 103}),
    (["101"], "only 1 of 3"),
    ([""], "valid worker PID"),
    (["-10"], "valid worker PID"),
    (["101", "102", "103", "104"], "more than 3"),
])
async def test_native_readiness_requires_distinct_healthy_workers(monkeypatch, headers, expected):
    original_client = httpx.AsyncClient
    statuses = cycle([503, 200, 200, 200, 200])
    reported = cycle(headers)
    probes = []

    def respond(request):
        assert request.url.path == "/readyz" and request.headers["Connection"] == "close"
        probes.append(request)
        return httpx.Response(next(statuses), headers={"X-Second-Shift-Benchmark-Worker": next(reported)})

    def client(**kwargs):
        assert kwargs["trust_env"] is False
        assert kwargs["limits"].max_keepalive_connections == 0
        return original_client(transport=httpx.MockTransport(respond), **kwargs)

    monkeypatch.setattr(httpx, "AsyncClient", client)
    monkeypatch.setattr(mvw_benchmark, "_NATIVE_READY_WAVES", 2)
    if isinstance(expected, set):
        assert await mvw_benchmark.wait_for_native_workers("http://127.0.0.1:7654", 3) == expected
    else:
        with pytest.raises(RuntimeError, match=expected):
            await mvw_benchmark.wait_for_native_workers("http://127.0.0.1:7654", 3)
    assert len(probes) <= 32


@pytest.mark.asyncio
@pytest.mark.parametrize("listener", ["fixture", "native-shared"])
async def test_native_readiness_precedes_measured_requests_and_records_topology(monkeypatch, listener):
    calls = []

    async def ready(origin, workers):
        assert (origin, workers) == ("http://127.0.0.1:7654", 4)
        calls.append("ready")
        return {101, 102, 103, 104}

    async def measure(startup, args):
        calls.append("measure")
        await asyncio.sleep(0)  # let the monitor start its first sample
        return _report()

    monkeypatch.setattr(mvw_benchmark, "wait_for_native_workers", ready)
    monkeypatch.setattr(mvw_benchmark, "measure", measure)
    monitor = Mock()
    monitor.execute.return_value.fetchone.return_value = (1, 0, 0)
    report = await mvw_benchmark.measure_resources(
        ["http://127.0.0.1:7654", "", [], ""], SimpleNamespace(listener=listener, workers=4), monitor, "fixture",
    )
    if listener == "fixture":
        assert calls == ["measure"] and "benchmark" not in report
    else:
        assert calls == ["ready", "measure"]
        assert report["benchmark"] == {"listener": listener, "configured_workers": 4, "ready_workers_observed": 4}
    assert target_failures(report) == []


@pytest.mark.asyncio
@pytest.mark.parametrize("decision", [{"allowed": False}, {"allowed": True, "requires_approval": True}, []])
async def test_load_driver_stops_when_screening_refuses_an_action(decision):
    paths = []

    def respond(request):
        paths.append(request.url.path)
        if request.url.path.endswith("/screen"):
            return httpx.Response(200, json=decision)
        return httpx.Response(201, json={"ok": True, "goal_id": 1})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond), base_url="http://127.0.0.1") as client:
        workload = Workload(client, "")
        await workload.agent({}, "only-report-if-allowed")
    assert paths == ["/api/v1/external/screen"]
    assert workload.report(200)["Screen"]["errors"] == {"screen refused": 1}


@pytest.mark.asyncio
async def test_successful_status_without_a_run_receipt_fails_the_load_check():
    replies = iter([{"allowed": True}, {"ok": True}])
    statuses = iter([200, 201])
    transport = httpx.MockTransport(lambda request: httpx.Response(next(statuses), json=next(replies)))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        workload = Workload(client, "")
        await workload.agent({}, "require-a-receipt")
    assert workload.report(200)["Report run"]["errors"] == {"unexpected reply": 1}


@pytest.mark.asyncio
async def test_quick_error_does_not_count_as_a_page_under_target():
    replies = iter([httpx.Response(200, text="<title>Home · Second Shift</title>"), httpx.Response(503)])
    transport = httpx.MockTransport(lambda request: next(replies))
    async with httpx.AsyncClient(transport=transport, base_url="http://127.0.0.1") as client:
        workload = Workload(client, "")
        await workload.page("test-session", 0)
        await workload.page("test-session", 0)
    result = workload.report(1_000_000)["Home"]
    assert result["count"] == 2
    assert result["errors"] == {"503": 1}
    assert result["under_target"] == 1


@pytest.mark.asyncio
async def test_a_browser_error_page_with_status_200_is_not_a_success():
    def error_page(_request):
        return httpx.Response(200, text="<title>Sign in · Second Shift</title>")

    async with httpx.AsyncClient(transport=httpx.MockTransport(error_page), base_url="http://127.0.0.1") as client:
        work = Workload(client, "")
        await work.page("synthetic-session", 0)

    result = work.report(2000)["Home"]
    assert result["count"] == 1
    assert result["under_target"] == 0
    assert result["errors"] == {"wrong page": 1}


@pytest.mark.asyncio
async def test_load_driver_distinguishes_a_truncated_response_from_other_errors():
    pytest.importorskip("aiohttp")

    async def reply(reader, writer):
        try:
            await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 12\r\nConnection: close\r\n\r\nshort")
            await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()

    server = await asyncio.start_server(reply, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    async with server, _TrafficClient(f"http://127.0.0.1:{port}", connections=1) as client:
        workload = Workload(client, "")
        assert not await workload.request("Home", "GET", "/", {})
    result = workload.report(1_000_000)["Home"]
    assert result["errors"] == {"ReadError": 1}
    assert result["under_target"] == 0
