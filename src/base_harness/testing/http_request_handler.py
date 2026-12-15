"""Per-connection HTTP/1.1 handling of the fake Claude server.

Contract
--------
``FakeClaudeRequestHandler`` serves one keep-alive connection for a
``FakeClaudeHttpServer`` (``http_transport``), like a real model service:
- before each request it waits for the first request bytes by polling every
  ``POLL_INTERVAL_SECONDS`` (0.05 s): bytes already buffered or arriving start the
  request; the client closing, ``server.is_closing()`` or 30 s of idleness ends the
  connection. Polling is what lets ``stop()`` end idle keep-alive connections on every
  platform (on Windows neither ``shutdown`` nor ``close`` wakes a blocked reader);
- it reads the ``Content-Length`` body, passes an ``IncomingHttpRequest`` to
  ``server.exchange.handle`` and writes the reply. A declared length above
  ``MAXIMUM_BODY_BYTES`` is never read: the request carries ``unread_body_length``
  (the exchange answers 413) and the connection is closed after the reply. Replies are
  one body with ``content-length``, or ``transfer-encoding: chunked`` with one HTTP
  chunk per stream frame (SSE or eventstream), flushed as it is written. Any method
  reaches the exchange (non-POST gets 404);
- access logs go to ``logging`` at debug level.

Invariants
----------
- A client that disconnects mid-reply only closes its own connection.
- A request without ``Content-Length`` (the SDK always sends it) is read as an empty
  body and its connection is closed afterwards. Memory use per request is bounded by
  ``MAXIMUM_BODY_BYTES``.
- Pipelined requests already buffered are served, never stalled.

This module holds no simulation logic (see ``http_exchange``).
"""

import io
import logging
import select
import time
from http.server import BaseHTTPRequestHandler
from typing import TYPE_CHECKING, cast

from base_harness.testing.http_exchange import IncomingHttpRequest
from base_harness.testing.http_replies import OutgoingHttpReply
from base_harness.testing.request_body_parsing import MAXIMUM_BODY_BYTES

if TYPE_CHECKING:
    from base_harness.testing.http_transport import FakeClaudeHttpServer

LOGGER = logging.getLogger(__name__)

IDLE_CONNECTION_TIMEOUT_SECONDS = 30.0
POLL_INTERVAL_SECONDS = 0.05
LAST_CHUNK = b"0\r\n\r\n"


class FakeClaudeRequestHandler(BaseHTTPRequestHandler):
    """Reads one HTTP request at a time and writes the exchange's reply."""

    protocol_version = "HTTP/1.1"
    timeout = IDLE_CONNECTION_TIMEOUT_SECONDS
    server: "FakeClaudeHttpServer"

    # ---- Request loop (names fixed by BaseHTTPRequestHandler) ---------------------------

    def handle_one_request(self) -> None:
        """Serve the next request once its first bytes arrive; else close the connection."""
        if self._await_request_bytes():
            super().handle_one_request()
        else:
            self.close_connection = True

    def do_POST(self) -> None:
        """Serve a POST request."""
        self._serve()

    def do_GET(self) -> None:
        """Serve a GET request (answered with 404 by the exchange)."""
        self._serve()

    def do_PUT(self) -> None:
        """Serve a PUT request (answered with 404 by the exchange)."""
        self._serve()

    def do_DELETE(self) -> None:
        """Serve a DELETE request (answered with 404 by the exchange)."""
        self._serve()

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Send access logs to ``logging`` (debug) instead of stderr."""
        LOGGER.debug("Fake Claude %s - " + format, self.address_string(), *args)

    # ---- Waiting --------------------------------------------------------------------------

    def _await_request_bytes(self) -> bool:
        """Poll until request bytes are available; ``False`` on close, stop or idleness."""
        reader = cast(io.BufferedReader, self.rfile)
        idle_deadline = time.monotonic() + IDLE_CONNECTION_TIMEOUT_SECONDS

        self.connection.settimeout(0.0)
        try:
            while not self.server.is_closing() and time.monotonic() < idle_deadline:
                if reader.peek(1):
                    return True

                readable, _, _ = select.select([self.connection], [], [], POLL_INTERVAL_SECONDS)
                if readable and not reader.peek(1):
                    return False

            return False

        finally:
            self.connection.settimeout(IDLE_CONNECTION_TIMEOUT_SECONDS)

    # ---- Request and reply --------------------------------------------------------------

    def _serve(self) -> None:
        """Read the request, ask the exchange, write the reply."""
        body, unread_body_length = self._read_body()
        incoming = IncomingHttpRequest(
            method=self.command,
            target=self.path,
            headers=tuple((name, str(value)) for name, value in self.headers.items()),
            body=body,
            unread_body_length=unread_body_length,
        )

        reply = self.server.exchange.handle(incoming)

        self._write_reply(reply)

    def _read_body(self) -> tuple[bytes, int | None]:
        """Read exactly ``Content-Length`` bytes; an oversized body is left unread.

        Returns:
            The body, and the declared length of a body too large to read (else ``None``).
        """
        length_text = self.headers.get("Content-Length")

        if length_text is None or not length_text.strip().isdigit():
            self.close_connection = True
            return b"", None

        declared_length = int(length_text)
        if declared_length > MAXIMUM_BODY_BYTES:
            self.close_connection = True
            return b"", declared_length

        return self.rfile.read(declared_length), None

    def _write_reply(self, reply: OutgoingHttpReply) -> None:
        """Write status, headers and body; tolerate a client that went away."""
        try:
            self.send_response(reply.status)

            for name, value in reply.headers:
                self.send_header(name, value)

            if reply.chunked:
                self.send_header("transfer-encoding", "chunked")
            else:
                body_length = sum(len(chunk) for chunk in reply.body_chunks)
                self.send_header("content-length", str(body_length))

            self.end_headers()
            self._write_body(reply)

        except OSError:
            LOGGER.debug("Fake Claude client disconnected mid-reply", exc_info=True)
            self.close_connection = True

    def _write_body(self, reply: OutgoingHttpReply) -> None:
        """Write the body as one block or as HTTP chunks."""
        for chunk in reply.body_chunks:
            if not chunk:
                continue

            if reply.chunked:
                self.wfile.write(f"{len(chunk):X}\r\n".encode("ascii") + chunk + b"\r\n")
            else:
                self.wfile.write(chunk)

            self.wfile.flush()

        if reply.chunked:
            self.wfile.write(LAST_CHUNK)
            self.wfile.flush()
