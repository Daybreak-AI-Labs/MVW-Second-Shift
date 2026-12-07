"""Validate opt-in listener startup without changing stock worker supervision."""
from __future__ import annotations

import asyncio
import json
import os
import socket
from types import SimpleNamespace

import pytest
import uvicorn
from uvicorn.config import STARTUP_FAILURE

from maverick_dashboard import worker_listener

requires_linux = pytest.mark.skipif(not worker_listener._socket_supported(), reason="Linux TCP listeners only")


@pytest.mark.parametrize("host", ["localhost", "::1", "", "1234", "127.1", "127.0.0.1 "])
def test_opt_in_requires_a_literal_ipv4_address(host):
    with pytest.raises(worker_listener.WorkerListenerError, match="IPv4"):
        worker_listener.serve("example:app", host=host, port=0, count=2)


@pytest.mark.parametrize("count", [1, 0, 9, True])
def test_opt_in_requires_multiple_dashboard_workers(count):
    with pytest.raises(worker_listener.WorkerListenerError, match="2 to 8"):
        worker_listener.serve("example:app", host="127.0.0.1", port=0, count=count)


@pytest.mark.parametrize("port", [-1, 65536, "80", True])
def test_opt_in_refuses_invalid_ports(port):
    with pytest.raises(worker_listener.WorkerListenerError, match="port"):
        worker_listener.serve("example:app", host="127.0.0.1", port=port, count=2)


@requires_linux
def test_opt_in_refuses_unverified_uvicorn(monkeypatch):
    monkeypatch.setattr(uvicorn, "__version__", "0.30.0")
    with pytest.raises(worker_listener.WorkerListenerError, match="Uvicorn 0.54"):
        worker_listener.serve("example:app", host="127.0.0.1", port=0, count=2)


@requires_linux
def test_opt_in_refuses_proxy_rewrites_and_listener_overrides(monkeypatch):
    # Pass the version check whatever Uvicorn is installed, so this tests the option checks.
    monkeypatch.setattr(uvicorn, "__version__", "0.54.0")
    with pytest.raises(worker_listener.WorkerListenerError, match="proxy"):
        worker_listener.serve("example:app", host="127.0.0.1", port=0, count=2, proxy_headers=True)
    with pytest.raises(worker_listener.WorkerListenerError, match="options"):
        worker_listener.serve("example:app", host="127.0.0.1", port=0, count=2, lifespan="off")


@requires_linux
@pytest.mark.parametrize("version", ["0.53.9", "0.54.0", "0.54.17", "0.55.0", "1.0.0"])
def test_the_declared_uvicorn_range_matches_the_versions_the_listener_accepts(monkeypatch, version):
    """The dependency range in pyproject.toml must install only versions the listener accepts.
    A wider range let CI install Uvicorn 0.55.0, which the listener then refused."""
    from pathlib import Path

    from packaging.requirements import Requirement

    try:
        import tomllib
    except ModuleNotFoundError:  # pragma: no cover -- Python 3.11+ has tomllib
        import tomli as tomllib

    project = tomllib.loads((Path(__file__).resolve().parents[2] / "pyproject.toml").read_text(encoding="utf-8"))
    declared = next(Requirement(item) for item in project["project"]["dependencies"]
                    if Requirement(item).name == "uvicorn")
    monkeypatch.setattr(uvicorn, "__version__", version)
    with pytest.raises(worker_listener.WorkerListenerError) as refused:
        # proxy_headers=True fails just after the version check, so the message says which check refused.
        worker_listener.serve("example:app", host="127.0.0.1", port=0, count=2, proxy_headers=True)
    accepted_by_listener = "Uvicorn 0.54" not in str(refused.value)
    assert (version in declared.specifier) == accepted_by_listener


@pytest.mark.parametrize(
    "state",
    [
        None,
        "{}",
        "[1,0,1]",
        "[true,0,1,\"127.0.0.1\",119]",
        "[1,0,1,\"0.0.0.0\",0]",
        "[1,0,1,\"::1\",119]",
        "[1,0,1,\"127.1\",119]",
        "[1,0,1,\"127.0.0.1\",\"119\"]",
        "x" * 300,
        json.dumps([os.getppid() + 1, 0, 1, "127.0.0.1", 119]),
    ],
)
def test_worker_factory_refuses_missing_malformed_or_stale_launch_state(monkeypatch, state):
    if state is None:
        monkeypatch.delenv(worker_listener._LISTENER_SOURCE, raising=False)
    else:
        monkeypatch.setenv(worker_listener._LISTENER_SOURCE, state)
    with pytest.raises(SystemExit) as failed:
        worker_listener.create_loop()
    assert failed.value.code == STARTUP_FAILURE


def test_worker_factory_reports_event_loop_allocation_failure(monkeypatch):
    def unavailable(_anchor):
        raise OSError("synthetic event loop allocation failure")

    monkeypatch.setattr(worker_listener, "_socket_supported", lambda: True)
    monkeypatch.setattr(worker_listener, "_read_anchor", lambda: object())
    monkeypatch.setattr(worker_listener, "_ListenerLoop", unavailable)
    with pytest.raises(SystemExit) as failed:
        worker_listener.create_loop()
    assert failed.value.code == STARTUP_FAILURE


@pytest.fixture
def configured_loop(monkeypatch):
    with worker_listener._bind("127.0.0.1", 0) as anchor:
        info = os.fstat(anchor.fileno())
        host, port = anchor.getsockname()
        monkeypatch.setenv(worker_listener._LISTENER_SOURCE, json.dumps([os.getppid(), info.st_dev, info.st_ino, host, port]))
        loop = worker_listener.create_loop()
        try:
            yield loop, anchor
        finally:
            loop.close()


@requires_linux
def test_worker_uses_one_independent_socket_and_never_starts_the_anchor(configured_loop):
    loop, anchor = configured_loop
    assert not anchor.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
    with socket.socket() as probe:
        probe.settimeout(1)
        assert probe.connect_ex(anchor.getsockname()) != 0

    server = loop.run_until_complete(loop.create_server(asyncio.Protocol, sock=anchor))
    try:
        listener, = server.sockets
        assert listener.getsockname() == anchor.getsockname()
        assert anchor.proto == 0
        assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_PROTOCOL) == socket.IPPROTO_TCP
        assert os.fstat(listener.fileno()).st_ino != os.fstat(anchor.fileno()).st_ino
        assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT) == 1
        assert listener.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 1
        assert not anchor.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
        with pytest.raises(SystemExit) as failed:
            loop.run_until_complete(loop.create_server(asyncio.Protocol, sock=anchor))
        assert failed.value.code == STARTUP_FAILURE
    finally:
        server.close()
        loop.run_until_complete(server.wait_closed())
    assert anchor.fileno() >= 0


@requires_linux
def test_worker_accepted_tcp_connection_disables_nagle(configured_loop):
    loop, anchor = configured_loop
    accepted = loop.create_future()

    class ObserveSocket(asyncio.Protocol):
        def connection_made(self, transport):
            connection = transport.get_extra_info("socket")
            try:
                accepted.set_result((connection.proto, connection.getsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY)))
            finally:
                transport.close()

    server = loop.run_until_complete(loop.create_server(ObserveSocket, sock=anchor))
    try:
        with socket.create_connection(anchor.getsockname(), timeout=2):
            assert loop.run_until_complete(asyncio.wait_for(accepted, timeout=2)) == (socket.IPPROTO_TCP, 1)
        assert not anchor.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
    finally:
        server.close()
        loop.run_until_complete(server.wait_closed())


@requires_linux
@pytest.mark.parametrize("same_endpoint", [True, False])
def test_worker_refuses_foreign_file_descriptor(configured_loop, same_endpoint):
    loop, anchor = configured_loop
    with worker_listener._bind("127.0.0.1", anchor.getsockname()[1] if same_endpoint else 0) as foreign:
        with pytest.raises(SystemExit) as failed:
            loop.run_until_complete(loop.create_server(asyncio.Protocol, sock=foreign))
        assert failed.value.code == STARTUP_FAILURE
        assert not foreign.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)
    assert not anchor.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)


@requires_linux
def test_worker_refuses_anchor_already_listening(configured_loop):
    loop, anchor = configured_loop
    anchor.listen()
    with pytest.raises(SystemExit) as failed:
        loop.run_until_complete(loop.create_server(asyncio.Protocol, sock=anchor))
    assert failed.value.code == STARTUP_FAILURE


@requires_linux
def test_listen_failure_closes_only_the_worker_socket(configured_loop, monkeypatch):
    loop, anchor = configured_loop
    attempted = []

    async def refuse(*args, sock, **kwargs):
        attempted.append(sock)
        raise OSError("Synthetic worker socket install failure")

    monkeypatch.setattr(asyncio.SelectorEventLoop, "create_server", refuse)
    with pytest.raises(SystemExit) as failed:
        loop.run_until_complete(loop.create_server(asyncio.Protocol, sock=anchor))
    assert failed.value.code == STARTUP_FAILURE
    assert len(attempted) == 1 and attempted[0].fileno() == -1
    assert anchor.fileno() >= 0
    assert not anchor.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)


@requires_linux
def test_failed_worker_bind_is_fatal_and_reports_no_bound_endpoint(configured_loop, monkeypatch, caplog):
    def refuse(*args):
        raise OSError("Synthetic private diagnostic")

    monkeypatch.setattr(worker_listener, "_bind", refuse)
    with pytest.raises(SystemExit) as failed:
        worker_listener.create_loop()
    assert failed.value.code == STARTUP_FAILURE
    assert "Synthetic private diagnostic" not in caplog.text


@requires_linux
@pytest.mark.parametrize("status", [0, -15, STARTUP_FAILURE])
def test_launcher_uses_native_supervisor_and_preserves_worker_startup_failure(monkeypatch, status):
    from uvicorn import supervisors

    monkeypatch.setattr(uvicorn, "__version__", "0.54.0")
    original_factory = getattr(uvicorn.Config, "get_loop_factory", None)
    if original_factory is None:
        pytest.skip("Installed Uvicorn cannot resolve the custom factory")
    observed = {}

    class Native:
        def __init__(self, config, sockets):
            anchor, = sockets
            observed["anchor"] = anchor
            observed["config"] = config
            self.processes = [SimpleNamespace(exitcode=status)]
            assert not anchor.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN)

        def run(self):
            assert worker_listener._LISTENER_SOURCE in os.environ

    monkeypatch.setattr(supervisors, "Multiprocess", Native)
    kwargs = {"host": "0.0.0.0", "port": 0, "count": 2, "proxy_headers": False}
    if status == STARTUP_FAILURE:
        with pytest.raises(worker_listener.WorkerListenerError, match="failed to start"):
            worker_listener.serve("example:app", **kwargs)
    else:
        worker_listener.serve("example:app", **kwargs)
    assert observed["anchor"].fileno() == -1
    assert observed["config"].lifespan == "on"
    assert observed["config"].host == "0.0.0.0"
    assert observed["config"].port > 0
    assert not observed["config"].proxy_headers
    assert observed["config"].workers == 2
    assert worker_listener._LISTENER_SOURCE not in os.environ


@requires_linux
def test_partial_spawn_signals_every_worker_before_joining_even_when_one_disappears(monkeypatch):
    from uvicorn import supervisors

    if not hasattr(uvicorn.Config, "get_loop_factory"):
        pytest.skip("Installed Uvicorn cannot resolve the custom factory")
    monkeypatch.setattr(uvicorn, "__version__", "0.54.0")
    actions = []

    class Worker:
        def __init__(self, number):
            self.number = number

        def terminate(self):
            actions.append(("terminate", self.number))
            if self.number == 1:
                raise ProcessLookupError

        def join(self):
            actions.append(("join", self.number))
            if self.number == 2:
                raise OSError

    class Native:
        def __init__(self, config, sockets):
            self.processes = [Worker(1), Worker(2), Worker(3)]

        def run(self):
            raise OSError("Synthetic partial spawn")

        def terminate_all(self):
            for worker in self.processes:
                worker.terminate()

        def join_all(self):
            for worker in self.processes:
                worker.join()

    monkeypatch.setattr(supervisors, "Multiprocess", Native)
    with pytest.raises(OSError, match="Synthetic partial spawn"):
        worker_listener.serve("example:app", host="127.0.0.1", port=0, count=3)
    assert actions == [
        ("terminate", 1), ("terminate", 2), ("terminate", 3),
        ("join", 1), ("join", 2), ("join", 3),
    ]
    assert worker_listener._LISTENER_SOURCE not in os.environ
