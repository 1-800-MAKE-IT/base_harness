"""The stdlib HTTP server and request handler that play the Claude service for the real SDK.

Contract
--------
- ``FakeClaudeHttpServer(policy, journal, *, validate_protocol)``: a
  ``ThreadingHTTPServer`` bound to ``127.0.0.1`` on a free port, serving each
  connection with ``FakeClaudeRequestHandler`` on a daemon thread. It holds ``policy``,
  ``journal`` and ``validate_protocol`` as public attributes for its handlers.
- ``FakeClaudeRequestHandler``: HTTP/1.1 (keep-alive), access logs silenced.
  ``do_POST`` answers one request, in order:
  1. it reads exactly ``Content-Length`` bytes first, so the connection stays usable;
  2. ``route_request(path)``; no route gives 404 and a journal failure;
  3. invalid JSON, or a body that is not an object, gives 400 ``invalid_request_error``
     and a journal failure;
  4. it builds the ``RecordedRequest`` and records it in the journal;
  5. inside one ``try`` (any exception gives 500 with ``x-should-retry: false``, so the
     SDK never retries a test bug, and a journal failure with the exception text):
     with ``validate_protocol``, ``message_violations(body)`` plus
     ``request_violations`` of the body with ``model`` set to the request's
     ``model_identifier`` (bedrock-runtime bodies carry no ``model``), where any
     violation gives 400 ``invalid_request_error`` (sentences joined by ``"; "``) and a
     journal failure, without asking the policy; then ``policy.respond(request)``; then
     the full answer: a ``SimulatedError``'s status, headers and ``error_body``, or
     ``complete_message(reply, model=model_identifier)`` as ``text/event-stream``
     (streaming on ANTHROPIC or BEDROCK_MANTLE), ``application/vnd.amazon.eventstream``
     (streaming on BEDROCK_RUNTIME) or ``application/json``;
  6. it writes the answer: ``Content-Length`` and the whole body at once.

Invariants
----------
- Only the loopback interface is ever bound.
- Subclassing the standard library server and handler is the only inheritance here.
"""

import json
from collections.abc import Mapping
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import cast

from base_harness.testing.aws_event_stream import encode_message_as_event_stream_frames
from base_harness.testing.claude_surfaces import ClaudeSurface, route_request
from base_harness.testing.message_validation import message_violations
from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.request_validation import request_violations
from base_harness.testing.simulated_errors import SimulatedError, error_body, invalid_request
from base_harness.testing.simulated_policies import SimulatedModelPolicy
from base_harness.testing.simulated_responses import complete_message
from base_harness.testing.stream_encoding import server_sent_events

LOOPBACK_ADDRESS = ("127.0.0.1", 0)
JSON_CONTENT_TYPE = "application/json"
SERVER_SENT_EVENTS_CONTENT_TYPE = "text/event-stream"
AWS_EVENT_STREAM_CONTENT_TYPE = "application/vnd.amazon.eventstream"

type _HttpAnswer = tuple[int, str, bytes, Mapping[str, str]]


# ---- The server -------------------------------------------------------------------------


class FakeClaudeHttpServer(ThreadingHTTPServer):
    """A threaded loopback HTTP server that carries the policy, journal and flag."""

    daemon_threads = True

    def __init__(
        self, policy: SimulatedModelPolicy, journal: RequestJournal, *, validate_protocol: bool
    ) -> None:
        super().__init__(LOOPBACK_ADDRESS, FakeClaudeRequestHandler)
        self.policy = policy
        self.journal = journal
        self.validate_protocol = validate_protocol


# ---- The handler ------------------------------------------------------------------------


class FakeClaudeRequestHandler(BaseHTTPRequestHandler):
    """Answers each POST the way the Claude service would, as the policy decides."""

    protocol_version = "HTTP/1.1"

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        """Silenced: the journal is the record of every request."""

    def do_POST(self) -> None:
        """Read, route, parse and record one request, then validate and answer it."""
        server = cast(FakeClaudeHttpServer, self.server)

        # ---- 1. Read the whole body first, so the connection stays usable ------------
        raw_body = self.rfile.read(int(self.headers["Content-Length"]))

        # ---- 2. Route ----------------------------------------------------------------
        routed_request = route_request(self.path)
        if routed_request is None:
            description = f"No fake Claude route for POST {self.path}."
            self._refuse(server, SimulatedError(404, "not_found_error", description, {}))
            return

        # ---- 3. Parse ----------------------------------------------------------------
        try:
            body = json.loads(raw_body)
        except ValueError as error:
            self._refuse(server, invalid_request(f"The request body is not valid JSON: {error}"))
            return

        if not isinstance(body, dict):
            self._refuse(server, invalid_request("The request body must be a JSON object."))
            return

        # ---- 4. Record ---------------------------------------------------------------
        is_runtime = routed_request.surface is ClaudeSurface.BEDROCK_RUNTIME
        streaming = routed_request.runtime_streaming if is_runtime else body.get("stream") is True
        request = RecordedRequest(
            surface=routed_request.surface,
            path=self.path,
            headers={name.lower(): value for name, value in self.headers.items()},
            body=body,
            streaming=streaming,
        )
        server.journal.record_request(request)

        # ---- 5. Validate, ask the policy and build the answer, all guarded ------------
        try:
            answer = _build_answer(server, request)
        except Exception as error:
            description = f"The fake Claude server raised {type(error).__name__}: {error}"
            no_retry = {"x-should-retry": "false"}
            self._refuse(server, SimulatedError(500, "api_error", description, no_retry))
            return

        # ---- 6. Write ----------------------------------------------------------------
        self._send(*answer)

    # ---- Writing ------------------------------------------------------------------------

    def _refuse(self, server: FakeClaudeHttpServer, error: SimulatedError) -> None:
        """Record ``error``'s message as a journal failure, then answer with ``error``."""
        server.journal.record_failure(error.message)

        self._send(*_error_answer(error))

    def _send(
        self, status: int, content_type: str, body: bytes, headers: Mapping[str, str]
    ) -> None:
        """Write the status, the headers and the whole body at once."""
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))

        for name, value in headers.items():
            self.send_header(name, value)

        self.end_headers()
        self.wfile.write(body)


# ---- Answers: (status, content type, body, headers) -------------------------------------


def _build_answer(server: FakeClaudeHttpServer, request: RecordedRequest) -> _HttpAnswer:
    """Validate the request, ask the policy and encode its reply; ``do_POST`` guards it."""
    if server.validate_protocol:
        violations = message_violations(request.body) + request_violations(
            {**request.body, "model": request.model_identifier}
        )
        if violations:
            error = invalid_request("; ".join(violations))
            server.journal.record_failure(error.message)
            return _error_answer(error)

    reply = server.policy.respond(request)
    if isinstance(reply, SimulatedError):
        return _error_answer(reply)

    message = complete_message(reply, model=request.model_identifier)

    if not request.streaming:
        return 200, JSON_CONTENT_TYPE, _json_bytes(message), {}

    if request.surface is ClaudeSurface.BEDROCK_RUNTIME:
        frames = encode_message_as_event_stream_frames(message)
        return 200, AWS_EVENT_STREAM_CONTENT_TYPE, b"".join(frames), {}

    return 200, SERVER_SENT_EVENTS_CONTENT_TYPE, server_sent_events(message), {}


def _error_answer(error: SimulatedError) -> _HttpAnswer:
    """``error``'s status, its headers and its first-party error body."""
    return error.status, JSON_CONTENT_TYPE, _json_bytes(error_body(error)), error.headers


def _json_bytes(payload: object) -> bytes:
    """``payload`` as UTF-8 JSON."""
    return json.dumps(payload).encode("utf-8")
