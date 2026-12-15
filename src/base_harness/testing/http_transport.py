"""Socket layer of the fake Claude server: a threaded HTTP/1.1 server on 127.0.0.1.

Contract
--------
``FakeClaudeHttpServer(exchange)``: a ``ThreadingHTTPServer`` bound to ``127.0.0.1``
on a free port (``server_address[1]``) whose connections are served by
``FakeClaudeRequestHandler`` (``http_request_handler``) with ``exchange``.
- Each accepted connection is served in its own daemon thread and tracked until it
  closes.
- ``mark_closing()`` makes ``is_closing()`` true; handlers poll it between requests, so
  every idle keep-alive connection ends within one poll interval.
- ``close_connections(timeout_seconds)``: ``mark_closing()``, then shuts down every open
  connection (``SHUT_RDWR``: a request in flight fails instead of being answered) and
  waits for every handler thread, bounded by ``timeout_seconds`` in total. Call it after
  ``shutdown()`` and ``server_close()``, so no new connection arrives. Each of the two
  paths ends idle connections on its own; only ``SHUT_RDWR`` cuts a request in flight.
- The listen backlog is 128 (the standard library default of 5 makes bursts of
  concurrent connects stall on Windows). Connection-level errors are logged at debug
  level instead of printed to stderr.

Invariants
----------
- Never listens on anything but the loopback interface.
- After ``shutdown()``, ``server_close()`` and ``close_connections()``, no connection
  of this server is served and no handler thread is left running (within the bound).

Subclassing the standard library servers is the only inheritance in this package
besides the errors. This module holds no simulation logic (see ``http_exchange``).
"""

import contextlib
import logging
import socket
import threading
import time
from http.server import ThreadingHTTPServer

from base_harness.testing.http_exchange import FakeClaudeExchange
from base_harness.testing.http_request_handler import FakeClaudeRequestHandler

LOGGER = logging.getLogger(__name__)

LOOPBACK_HOST = "127.0.0.1"
LISTEN_BACKLOG = 128

type AcceptedRequest = socket.socket | tuple[bytes, socket.socket]


class FakeClaudeHttpServer(ThreadingHTTPServer):
    """Threaded loopback HTTP server that owns the fake Claude exchange."""

    block_on_close = False
    request_queue_size = LISTEN_BACKLOG

    def __init__(self, exchange: FakeClaudeExchange) -> None:
        self.exchange = exchange
        self._closing = threading.Event()
        self._connections_lock = threading.Lock()
        self._open_connections: dict[socket.socket, threading.Thread] = {}
        super().__init__((LOOPBACK_HOST, 0), FakeClaudeRequestHandler)

    def is_closing(self) -> bool:
        """Whether ``mark_closing`` (or ``close_connections``) has been called."""
        return self._closing.is_set()

    def mark_closing(self) -> None:
        """Ask every handler to end its connection instead of waiting for a request."""
        self._closing.set()

    # ---- Connection tracking (method names fixed by socketserver) -----------------------

    def process_request(self, request: AcceptedRequest, client_address: object) -> None:
        """Serve one accepted connection in its own tracked daemon thread."""
        connection_thread = threading.Thread(
            target=self.process_request_thread,
            args=(request, client_address),
            name=f"fake-claude-connection-{client_address}",
            daemon=True,
        )

        if isinstance(request, socket.socket):
            with self._connections_lock:
                self._open_connections[request] = connection_thread

        connection_thread.start()

    def shutdown_request(self, request: AcceptedRequest) -> None:
        """Close one connection and stop tracking it."""
        if isinstance(request, socket.socket):
            with self._connections_lock:
                self._open_connections.pop(request, None)

        super().shutdown_request(request)

    def handle_error(self, request: object, client_address: object) -> None:
        """Log connection-level errors instead of printing them to stderr."""
        LOGGER.debug(
            "Fake Claude connection error from %s (request %r)",
            client_address,
            request,
            exc_info=True,
        )

    # ---- Closing --------------------------------------------------------------------------

    def close_connections(self, timeout_seconds: float) -> None:
        """End every open connection and wait (bounded) for its handler thread."""
        self.mark_closing()

        with self._connections_lock:
            open_connections = tuple(self._open_connections.items())

        for connection, _connection_thread in open_connections:
            with contextlib.suppress(OSError):  # the client already closed it
                connection.shutdown(socket.SHUT_RDWR)

        deadline = time.monotonic() + timeout_seconds
        for _connection, connection_thread in open_connections:
            connection_thread.join(timeout=max(0.0, deadline - time.monotonic()))
