"""Unit tests for what ``http_exchange`` does differently on each surface (no sockets).

Contract under test
-------------------
- Each surface's paths are recorded with that ``surface``, and the reply's ``model``
  is the wire model id of the surface (body, or path on bedrock-runtime).
- An unauthenticated request is recorded, not answered by the policy, and refused with
  401 ``authentication_error`` on ``anthropic`` and 403 ``permission_error`` on Bedrock.
- A streamed reply is chunked ``text/event-stream`` on ``anthropic`` and
  ``bedrock_mantle``, and chunked ``application/vnd.amazon.eventstream`` on
  ``bedrock_runtime`` (where the path, not the body, asks for the stream); a plain reply
  is JSON everywhere.

These tests are pure: no server, no SDK.
"""

import json

import pytest

from base_harness.testing import ScriptedPolicy, Surface, text_response
from base_harness.testing.http_exchange import FakeClaudeExchange, IncomingHttpRequest
from base_harness.testing.http_replies import OutgoingHttpReply
from base_harness.testing.request_journal import RequestJournal

RUNTIME_MODEL_PATH = "/model/us.anthropic.m-v1%3A0"


def plain_target(surface: Surface) -> str:
    if surface == "bedrock_runtime":
        return f"{RUNTIME_MODEL_PATH}/invoke"

    return "/anthropic/v1/messages" if surface == "bedrock_mantle" else "/v1/messages"


def stream_target(surface: Surface) -> str:
    if surface == "bedrock_runtime":
        return f"{RUNTIME_MODEL_PATH}/invoke-with-response-stream"

    return plain_target(surface)


def build_exchange(policy: ScriptedPolicy) -> tuple[FakeClaudeExchange, RequestJournal]:
    journal = RequestJournal()
    exchange = FakeClaudeExchange(
        policy, journal, require_signed_requests=True, validate_protocol=True, region="us-east-1"
    )

    return exchange, journal


def incoming(
    target: str, body: dict[str, object], *, authenticated: bool = True
) -> IncomingHttpRequest:
    headers = (("Authorization", "Bearer fake-token"),) if authenticated else ()

    return IncomingHttpRequest(
        method="POST", target=target, headers=headers, body=json.dumps(body).encode("utf-8")
    )


def request_body(**extra: object) -> dict[str, object]:
    return {"model": "body-model", "messages": [{"role": "user", "content": "hi"}], **extra}


def header(reply: OutgoingHttpReply, name: str) -> str | None:
    return next((value for key, value in reply.headers if key == name), None)


@pytest.mark.parametrize(
    ("surface", "expected_model"),
    [
        ("anthropic", "body-model"),
        ("bedrock_mantle", "body-model"),
        ("bedrock_runtime", "us.anthropic.m-v1:0"),
    ],
)
def test_plain_reply_and_recorded_surface(surface: Surface, expected_model: str) -> None:
    exchange, journal = build_exchange(ScriptedPolicy([text_response("ok")]))

    reply = exchange.handle(incoming(plain_target(surface), request_body()))

    assert reply.status == 200
    assert not reply.chunked
    assert json.loads(b"".join(reply.body_chunks))["model"] == expected_model
    assert journal.last().surface == surface


@pytest.mark.parametrize(
    ("surface", "expected_status", "expected_type"),
    [
        ("anthropic", 401, "authentication_error"),
        ("bedrock_mantle", 403, "permission_error"),
        ("bedrock_runtime", 403, "permission_error"),
    ],
)
def test_unauthenticated_request_is_refused_per_surface(
    surface: Surface, expected_status: int, expected_type: str
) -> None:
    policy = ScriptedPolicy([text_response("unused")])
    exchange, journal = build_exchange(policy)

    reply = exchange.handle(incoming(plain_target(surface), request_body(), authenticated=False))

    assert reply.status == expected_status
    assert json.loads(b"".join(reply.body_chunks))["error"]["type"] == expected_type
    assert journal.last().surface == surface
    assert policy.remaining_count == 1


@pytest.mark.parametrize(
    ("surface", "expected_content_type"),
    [
        ("anthropic", "text/event-stream; charset=utf-8"),
        ("bedrock_mantle", "text/event-stream; charset=utf-8"),
        ("bedrock_runtime", "application/vnd.amazon.eventstream"),
    ],
)
def test_streamed_reply_framing_per_surface(surface: Surface, expected_content_type: str) -> None:
    exchange, journal = build_exchange(ScriptedPolicy([text_response("ok")]))
    body = request_body() if surface == "bedrock_runtime" else request_body(stream=True)

    reply = exchange.handle(incoming(stream_target(surface), body))

    assert reply.status == 200
    assert reply.chunked
    assert header(reply, "content-type") == expected_content_type
    assert journal.last().is_streaming
