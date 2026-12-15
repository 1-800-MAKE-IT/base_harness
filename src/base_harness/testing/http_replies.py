"""Transport-neutral HTTP replies produced by the fake Claude exchange.

Contract
--------
- ``OutgoingHttpReply``: frozen dataclass ``{status, headers, body_chunks, chunked}``.
  ``chunked=True`` means the transport sends each body chunk as one HTTP/1.1 chunk
  (``Transfer-Encoding: chunked``), as real servers stream; otherwise it sends one
  body with ``Content-Length``. ``with_header(name, value)`` returns a copy with one
  more header.
- ``json_reply(status, payload, *, extra_headers=())``: ``application/json`` reply.
- ``error_reply(status, error_type, message, *, extra_headers=())``: JSON reply with
  the first-party error body ``{"type": "error", "error": {"type", "message"}}``.
- ``event_stream_reply(frames)``: chunked ``text/event-stream`` reply, one chunk
  per SSE frame.
- ``aws_event_stream_reply(frames)``: chunked ``application/vnd.amazon.eventstream``
  reply, one chunk per binary frame.
- ``StreamFormat``: ``"server_sent_events"`` or ``"aws_event_stream"``.
- ``reply_for_simulated_result(result, *, requested_model, stream_format,
  identifiers)``: the reply for a policy's answer. A ``SimulatedHttpError`` becomes its
  status, error body and retry headers, whatever the format (real services refuse before
  streaming). A response mapping is completed and validated once
  (``complete_simulated_message``: ids from ``identifiers``, ``model`` from
  ``requested_model``), then sent as JSON (``stream_format=None``), SSE or AWS
  eventstream; every path sends the same completed message.

Errors
------
- ``InvalidSimulationError`` when a policy answered with anything else, or with a
  malformed message (for ``create`` and ``stream`` alike).

Invariants
----------
- Replies are immutable values; building one has no side effects.
- Header names are lowercase; HTTP header names are case-insensitive.

This module does not touch sockets (see ``http_transport``).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import Literal

from base_harness.testing.aws_event_stream import encode_message_as_event_stream_frames
from base_harness.testing.server_sent_events import encode_message_as_event_frames
from base_harness.testing.simulated_errors import SimulatedHttpError
from base_harness.testing.simulated_message_completion import (
    ResponseIdentifierSequence,
    complete_simulated_message,
)
from base_harness.testing.testing_errors import InvalidSimulationError
from base_harness.testing.wire_json import encode_wire_json

JSON_CONTENT_TYPE = "application/json"
EVENT_STREAM_CONTENT_TYPE = "text/event-stream; charset=utf-8"
AWS_EVENT_STREAM_CONTENT_TYPE = "application/vnd.amazon.eventstream"

type StreamFormat = Literal["server_sent_events", "aws_event_stream"]


# ---- Reply value ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class OutgoingHttpReply:
    """Status, headers and body of one reply, independent of the socket layer."""

    status: int
    headers: tuple[tuple[str, str], ...]
    body_chunks: tuple[bytes, ...]
    chunked: bool

    def with_header(self, name: str, value: str) -> "OutgoingHttpReply":
        """A copy of this reply with one more header."""
        return replace(self, headers=(*self.headers, (name, value)))


# ---- Reply builders -------------------------------------------------------------------


def json_reply(
    status: int,
    payload: Mapping[str, object],
    *,
    extra_headers: Sequence[tuple[str, str]] = (),
) -> OutgoingHttpReply:
    """A JSON reply with ``payload`` as its body."""
    return OutgoingHttpReply(
        status=status,
        headers=(("content-type", JSON_CONTENT_TYPE), *extra_headers),
        body_chunks=(encode_wire_json(payload).encode("utf-8"),),
        chunked=False,
    )


def error_reply(
    status: int,
    error_type: str,
    message: str,
    *,
    extra_headers: Sequence[tuple[str, str]] = (),
) -> OutgoingHttpReply:
    """A JSON reply carrying the first-party error body."""
    body = {"type": "error", "error": {"type": error_type, "message": message}}

    return json_reply(status, body, extra_headers=extra_headers)


def event_stream_reply(frames: Sequence[bytes]) -> OutgoingHttpReply:
    """A chunked Server-Sent Events reply, one HTTP chunk per frame."""
    return _streamed_reply(EVENT_STREAM_CONTENT_TYPE, frames)


def aws_event_stream_reply(frames: Sequence[bytes]) -> OutgoingHttpReply:
    """A chunked AWS eventstream reply, one HTTP chunk per binary frame."""
    return _streamed_reply(AWS_EVENT_STREAM_CONTENT_TYPE, frames)


def _streamed_reply(content_type: str, frames: Sequence[bytes]) -> OutgoingHttpReply:
    """A chunked 200 reply, one HTTP chunk per frame."""
    return OutgoingHttpReply(
        status=200,
        headers=(("content-type", content_type), ("cache-control", "no-cache")),
        body_chunks=tuple(frames),
        chunked=True,
    )


# ---- Policy answers -------------------------------------------------------------------


def reply_for_simulated_result(
    result: object,
    *,
    requested_model: str | None,
    stream_format: StreamFormat | None,
    identifiers: ResponseIdentifierSequence,
) -> OutgoingHttpReply:
    """The reply for a policy's answer: an error, or the message as JSON or a stream.

    Args:
        result: What the policy returned; typed loosely because user policies may
            return anything at runtime.
        requested_model: The model id of the request, used when the message has none.
        stream_format: How to stream the message, or ``None`` for JSON.
        identifiers: The server's id sequence, for message and tool use ids.

    Returns:
        The reply to send.
    """
    if isinstance(result, SimulatedHttpError):
        return error_reply(
            result.status,
            result.error_type,
            result.message,
            extra_headers=result.response_headers(),
        )

    if not isinstance(result, Mapping):
        raise InvalidSimulationError(
            f"A policy returned {type(result).__name__}; expected a response mapping or a "
            "SimulatedHttpError."
        )

    message = complete_simulated_message(
        result, requested_model=requested_model, identifiers=identifiers
    )

    if stream_format == "server_sent_events":
        return event_stream_reply(encode_message_as_event_frames(message))

    if stream_format == "aws_event_stream":
        return aws_event_stream_reply(encode_message_as_event_stream_frames(message))

    return json_reply(200, message)
