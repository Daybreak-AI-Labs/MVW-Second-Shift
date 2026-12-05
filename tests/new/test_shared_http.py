"""The shared HTTP protocol sets a socket option before native handling."""
from __future__ import annotations

import socket
from types import SimpleNamespace

import pytest


@pytest.mark.parametrize(
    ("family", "kind", "refused", "sets_option"),
    [
        (socket.AF_INET, socket.SOCK_STREAM, False, True),
        (socket.AF_INET6, socket.SOCK_STREAM, False, True),
        (socket.AF_INET, socket.SOCK_STREAM, True, True),
        (socket.AF_INET, socket.SOCK_DGRAM, False, False),
        (getattr(socket, "AF_UNIX", -1), socket.SOCK_STREAM, False, False),
        (None, None, False, False),
    ],
)
def test_shared_http_keeps_the_original_transport(monkeypatch, family, kind, refused, sets_option):
    from uvicorn.protocols.http.auto import AutoHTTPProtocol

    from maverick_dashboard.shared_http import SharedTCPProtocol

    calls = []

    def setsockopt(level, name, value):
        calls.append((level, name, value))
        if refused:
            raise OSError("TCP option unavailable")

    worker_socket = SimpleNamespace(family=family, type=kind, setsockopt=setsockopt) if family is not None else None
    transport = SimpleNamespace(get_extra_info=lambda name: worker_socket if name == "socket" else None)

    def connect(self, received):
        assert received is transport
        calls.append("native")

    monkeypatch.setattr(AutoHTTPProtocol, "connection_made", connect)
    protocol = object.__new__(SharedTCPProtocol)
    protocol.connection_made(transport)

    expected = [(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)] if sets_option else []
    assert calls == [*expected, "native"]
