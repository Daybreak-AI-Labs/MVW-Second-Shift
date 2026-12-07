"""Enable immediate TCP writes on accepted shared-listener HTTP connections.

Uvicorn's native protocol still handles the original transport and peer.
"""
from __future__ import annotations

import asyncio
import socket
from contextlib import suppress

from uvicorn.protocols.http.auto import AutoHTTPProtocol


class SharedTCPProtocol(AutoHTTPProtocol):
    """Set TCP_NODELAY before the auto-selected protocol handles the connection."""

    def connection_made(self, transport: asyncio.Transport) -> None:
        peer_socket = transport.get_extra_info("socket")
        if (peer_socket is not None and peer_socket.family in (socket.AF_INET, socket.AF_INET6)
                and peer_socket.type == socket.SOCK_STREAM):
            with suppress(OSError):
                peer_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
        super().connection_made(transport)
