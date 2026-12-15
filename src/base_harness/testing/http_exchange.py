"""The fake Claude request/response logic, independent of sockets.

Contract
--------
- ``IncomingHttpRequest``: frozen dataclass ``{method, target (path and query),
  headers (raw pairs), body, unread_body_length=None}``; the last is the declared length
  of a body the transport refused to read because it is too large.
- ``FakeClaudeExchange(policy, journal, *, require_signed_requests, validate_protocol,
  region)``; ``handle(request) -> OutgoingHttpReply`` answers one request:
  1. route it to a surface by path (``request_routing``; unknown routes get 404);
  2. parse the body (``request_body_parsing``): a refused body gets 413/400 and is
     flagged, unrecorded; a JSON object is recorded in the journal;
  3. with ``require_signed_requests``, refuse what the surface's real service would not
     authenticate (``request_authorization``: 401 on ``anthropic``, 403 on Bedrock);
  4. with ``validate_protocol``, refuse Messages protocol violations (the same on every
     surface) with 400 ``invalid_request_error``, one per line, without the policy;
  5. ``count_tokens`` answers ``{"input_tokens": max(1, body_bytes // 4)}``;
  6. otherwise the policy's answer is completed (ids from the exchange's single
     ``ResponseIdentifierSequence``), validated and sent as JSON, or streamed as SSE
     (``anthropic``, ``bedrock_mantle``) or AWS eventstream (``bedrock_runtime``).
- Every reply carries a ``request-id: req_fake_<n>`` header (``n`` counts from 1).

Errors and invariants
---------------------
``handle`` never raises and is thread-safe. Refused bodies and protocol violations are
flagged ``"protocol_violation"`` failures; any exception while answering becomes a
failure and HTTP 500 ``api_error``. Flagged replies carry ``x-should-retry: false``.
"""

import logging
import threading
from dataclasses import dataclass
from urllib.parse import urlsplit

from base_harness.testing.http_replies import (
    OutgoingHttpReply,
    StreamFormat,
    error_reply,
    json_reply,
    reply_for_simulated_result,
)
from base_harness.testing.messages_protocol_validation import find_protocol_violations
from base_harness.testing.recorded_request import RecordedRequest, build_recorded_request
from base_harness.testing.request_authorization import authorization_rejection
from base_harness.testing.request_body_parsing import BodyRejection, parse_request_body
from base_harness.testing.request_journal import (
    RequestJournal,
    ServerFailure,
    describe_exception,
)
from base_harness.testing.request_routing import RouteRejection, resolve_route
from base_harness.testing.simulated_message_completion import ResponseIdentifierSequence
from base_harness.testing.simulated_policies import SimulatedModelPolicy
from base_harness.testing.testing_errors import FakeClaudeError, ScriptExhaustedError

LOGGER = logging.getLogger(__name__)

BYTES_PER_COUNTED_TOKEN = 4
DO_NOT_RETRY_HEADER = ("x-should-retry", "false")


@dataclass(frozen=True, slots=True)
class IncomingHttpRequest:
    """One HTTP request as read from the socket."""

    method: str
    target: str
    headers: tuple[tuple[str, str], ...]
    body: bytes
    unread_body_length: int | None = None


class FakeClaudeExchange:
    """Turns incoming HTTP requests into simulated Claude replies."""

    def __init__(
        self,
        policy: SimulatedModelPolicy,
        journal: RequestJournal,
        *,
        require_signed_requests: bool,
        validate_protocol: bool,
        region: str,
    ) -> None:
        self._policy = policy
        self._journal = journal
        self._require_signed_requests = require_signed_requests
        self._validate_protocol = validate_protocol
        self._region = region
        self._identifiers = ResponseIdentifierSequence()
        self._counter_lock = threading.Lock()
        self._request_count = 0

    def handle(self, request: IncomingHttpRequest) -> OutgoingHttpReply:
        """Answer one request; never raises (failures become HTTP 500)."""
        request_identifier = self._next_request_identifier()

        try:
            reply = self._answer(request)
        except ScriptExhaustedError as error:
            reply = self._server_failure(ServerFailure("script_exhausted", str(error)))
        except FakeClaudeError as error:
            reply = self._server_failure(
                ServerFailure("simulation_error", describe_exception(error))
            )
        except Exception as error:
            reply = self._server_failure(
                ServerFailure("unexpected_exception", describe_exception(error))
            )

        return reply.with_header("request-id", request_identifier)

    # ---- Steps --------------------------------------------------------------------------

    def _answer(self, request: IncomingHttpRequest) -> OutgoingHttpReply:
        """Route, parse, record, screen and answer one request."""
        path = urlsplit(request.target).path
        route = resolve_route(request.method, path)
        if isinstance(route, RouteRejection):
            return error_reply(route.status, route.error_type, route.message)

        body = parse_request_body(request.body, unread_length=request.unread_body_length)
        if isinstance(body, BodyRejection):
            failure = ServerFailure("protocol_violation", body.message)
            return self._flagged_reply(failure, body.status, body.error_type, body.message)

        recorded = build_recorded_request(
            method=request.method,
            path=path,
            headers=request.headers,
            body=body,
            surface=route.surface,
        )
        self._journal.record(recorded)

        refusal = self._screen(recorded)
        if refusal is not None:
            return refusal

        if route.operation == "count_tokens":
            token_count = max(1, len(request.body) // BYTES_PER_COUNTED_TOKEN)
            return json_reply(200, {"input_tokens": token_count})

        return reply_for_simulated_result(
            self._policy.respond(recorded),
            requested_model=recorded.model_identifier,
            stream_format=_stream_format(recorded),
            identifiers=self._identifiers,
        )

    def _screen(self, recorded: RecordedRequest) -> OutgoingHttpReply | None:
        """Refuse unauthenticated requests (401/403), then protocol violations (400)."""
        if self._require_signed_requests:
            rejection = authorization_rejection(
                recorded.authorization,
                surface=recorded.surface,
                region=self._region,
            )
            if rejection is not None:
                return error_reply(rejection.status, rejection.error_type, rejection.message)

        violations = find_protocol_violations(recorded.body) if self._validate_protocol else ()
        if not violations:
            return None

        message = "\n".join(violations)
        failure = ServerFailure("protocol_violation", message)

        return self._flagged_reply(failure, 400, "invalid_request_error", message)

    # ---- Flagged replies ----------------------------------------------------------------

    def _server_failure(self, failure: ServerFailure) -> OutgoingHttpReply:
        """HTTP 500 for a failure inside the fake (a broken script or policy)."""
        message = f"Fake Claude server failure ({failure.kind}): {failure.description}"

        return self._flagged_reply(failure, 500, "api_error", message)

    def _flagged_reply(
        self, failure: ServerFailure, status: int, error_type: str, message: str
    ) -> OutgoingHttpReply:
        """Record ``failure`` in the journal and answer an error the SDK must not retry."""
        self._journal.record_failure(failure)
        LOGGER.warning("Fake Claude flagged a request [%s]: %s", failure.kind, failure.description)

        return error_reply(status, error_type, message, extra_headers=(DO_NOT_RETRY_HEADER,))

    def _next_request_identifier(self) -> str:
        """``req_fake_<n>``, counting from 1."""
        with self._counter_lock:
            self._request_count += 1
            return f"req_fake_{self._request_count}"


def _stream_format(recorded: RecordedRequest) -> StreamFormat | None:
    """How the request's surface streams, or ``None`` for a plain JSON reply."""
    if not recorded.is_streaming:
        return None

    return "aws_event_stream" if recorded.surface == "bedrock_runtime" else "server_sent_events"
