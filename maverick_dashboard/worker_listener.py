"""Start one TCP listener per dashboard worker after native Uvicorn startup.

The parent only reserves the address. The native supervisor still manages
worker lifetimes and hands its unlistened socket to each worker for validation.
The custom loop hosts only the verified Uvicorn TCP listener.
"""
from __future__ import annotations

import asyncio
import ipaddress
import json
import logging
import os
import re
import socket
import sys
from contextlib import suppress
from dataclasses import dataclass

import uvicorn
from uvicorn.config import STARTUP_FAILURE

_LISTENER_SOURCE = "_SECOND_SHIFT_WORKER_LISTENER"
_LOOP_FACTORY = "maverick_dashboard.worker_listener:create_loop"
_LOG = logging.getLogger("uvicorn.error")


class WorkerListenerError(RuntimeError):
    """The opted-in dashboard listener could not start."""


@dataclass(frozen=True, slots=True)
class _Anchor:
    parent: int
    device: int
    inode: int
    host: str
    port: int

    def matches(self, sock: socket.socket) -> bool:
        info = os.fstat(sock.fileno())
        return (
            (info.st_dev, info.st_ino) == (self.device, self.inode)
            and sock.getsockname() == (self.host, self.port)
            and sock.getsockopt(socket.SOL_SOCKET, socket.SO_DOMAIN) == socket.AF_INET
            and sock.getsockopt(socket.SOL_SOCKET, socket.SO_TYPE) == socket.SOCK_STREAM
            and sock.getsockopt(socket.SOL_SOCKET, socket.SO_PROTOCOL) == socket.IPPROTO_TCP
            and sock.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT) == 1
            and sock.getsockopt(socket.SOL_SOCKET, socket.SO_ACCEPTCONN) == 0
        )


def _ipv4(host: object) -> bool:
    try:
        return isinstance(host, str) and str(ipaddress.IPv4Address(host)) == host
    except ValueError:
        return False


def _socket_supported() -> bool:
    return sys.platform == "linux" and all(
        hasattr(socket, name) for name in ("SO_DOMAIN", "SO_PROTOCOL", "SO_REUSEPORT", "SO_ACCEPTCONN")
    )


def _read_anchor() -> _Anchor:
    raw = os.environ.get(_LISTENER_SOURCE, "")
    if not raw or len(raw) > 128:
        raise ValueError
    values = json.loads(raw)
    if not isinstance(values, list) or len(values) != 5:
        raise ValueError
    parent, device, inode, host, port = values
    if (
        any(type(value) is not int for value in (parent, device, inode, port))
        or parent <= 0
        or parent != os.getppid()
        or device < 0
        or inode <= 0
        or not _ipv4(host)
        or not 1 <= port <= 65535
    ):
        raise ValueError
    return _Anchor(parent, device, inode, host, port)


def _bind(host: str, port: int, protocol: int = 0) -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM, protocol)
    try:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEPORT, 1)
        sock.bind((host, port))
    except BaseException:
        sock.close()
        raise
    return sock


def _startup_failure(message: str) -> SystemExit:
    _LOG.error(message)
    return SystemExit(STARTUP_FAILURE)


class _ListenerLoop(asyncio.SelectorEventLoop):
    def __init__(self, anchor: _Anchor):
        self._listener: socket.socket | None = None
        super().__init__()
        self._anchor = anchor
        try:
            # The selector transport enables TCP_NODELAY when accepted
            # sockets carry explicit TCP protocol metadata.
            self._listener = _bind(anchor.host, anchor.port, socket.IPPROTO_TCP)
        except OSError:
            self.close()
            raise _startup_failure("The dashboard worker could not bind its TCP listener.") from None

    async def create_server(self, protocol_factory, *args, sock=None, **kwargs):
        # This loop serves one Uvicorn socket. Uvicorn calls create_server
        # only after its ASGI lifespan startup succeeds.
        listener, self._listener = self._listener, None
        if listener is None:
            raise _startup_failure("The dashboard worker already opened its TCP listener.")
        try:
            if sock is None or not self._anchor.matches(sock):
                raise _startup_failure("The dashboard worker could not verify its supervisor's TCP listener.")
            return await super().create_server(protocol_factory, *args, sock=listener, **kwargs)
        except BaseException as error:
            listener.close()
            if isinstance(error, Exception):
                raise _startup_failure("The dashboard worker could not start its TCP listener.") from None
            raise

    def close(self) -> None:
        if self._listener is not None:
            self._listener.close()
            self._listener = None
        super().close()


def create_loop() -> asyncio.AbstractEventLoop:
    """Resolve the private source published by this worker's own supervisor."""
    try:
        if not _socket_supported():
            raise ValueError
        anchor = _read_anchor()
    except ValueError:
        raise _startup_failure("The dashboard worker could not verify its listener startup settings.") from None
    try:
        return _ListenerLoop(anchor)
    except OSError:
        raise _startup_failure("The dashboard worker could not create its listener event loop.") from None


def _check_launch(host: str, port: int, count: int, options: dict) -> None:
    if not _ipv4(host):
        raise WorkerListenerError("Per-worker listeners require a numeric IPv4 address.")
    if type(port) is not int or not 0 <= port <= 65535:
        raise WorkerListenerError("Select a dashboard port from 0 to 65535.")
    if type(count) is not int or not 2 <= count <= 8:
        raise WorkerListenerError("Per-worker listeners require 2 to 8 dashboard workers.")
    if not _socket_supported():
        raise WorkerListenerError("Per-worker listeners require Linux TCP socket sharing.")
    # The imported loop factory is public. The native multiprocess constructor
    # and its retained startup status were verified with the 0.54 series.
    if not re.fullmatch(r"0\.54\.[0-9]+", uvicorn.__version__):
        raise WorkerListenerError("Per-worker listeners require Uvicorn 0.54.x.")
    if _LISTENER_SOURCE in os.environ:
        raise WorkerListenerError("Per-worker listeners must start from a single dashboard supervisor.")
    if options.keys() - {"log_level", "proxy_headers", "forwarded_allow_ips"}:
        raise WorkerListenerError("The requested server options are unavailable with per-worker listeners.")
    if options.get("proxy_headers", False) is not False:
        raise WorkerListenerError("Per-worker listeners require proxy-header rewriting to be disabled.")


def _run(config: uvicorn.Config, anchor: socket.socket) -> None:
    from uvicorn.supervisors import Multiprocess

    try:
        if config.get_loop_factory() is not create_loop:
            raise WorkerListenerError("Uvicorn could not load the per-worker listener.")
    except (AttributeError, SystemExit):
        raise WorkerListenerError("Uvicorn could not load the per-worker listener.") from None
    native = Multiprocess(config, sockets=[anchor])
    _LOG.info("The dashboard will serve on %s:%d with one listener per worker.", config.host, config.port)
    try:
        native.run()
    except BaseException:
        # Handle an interrupted or partial spawn outside Uvicorn's usual
        # run/terminate/join sequence. Socket and source cleanup stay in serve.
        for worker in native.processes:
            with suppress(OSError, RuntimeError):
                worker.terminate()
        for worker in native.processes:
            with suppress(OSError, RuntimeError):
                worker.join()
        raise
    if any(worker.exitcode == STARTUP_FAILURE for worker in native.processes):
        raise WorkerListenerError("A dashboard worker failed to start. Check the startup log before retrying.")


def serve(target: str, *, host: str, port: int, count: int, **options) -> None:
    """Run the explicit opt-in inside the dashboard's existing supervisor lease."""
    _check_launch(host, port, count, options)
    try:
        anchor = _bind(host, port)
    except OSError:
        raise WorkerListenerError("The dashboard could not reserve the address for per-worker listeners.") from None
    with anchor:
        info = os.fstat(anchor.fileno())
        actual_port = anchor.getsockname()[1]
        config = uvicorn.Config(
            target, host=host, port=actual_port, workers=count, lifespan="on", loop=_LOOP_FACTORY,
            **{"proxy_headers": False, **options},
        )
        os.environ[_LISTENER_SOURCE] = json.dumps([os.getpid(), info.st_dev, info.st_ino, host, actual_port])
        try:
            _run(config, anchor)
        finally:
            os.environ.pop(_LISTENER_SOURCE, None)
