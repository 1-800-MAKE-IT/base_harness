"""Unit tests for ``http_exchange`` and ``http_replies`` (no sockets involved).

Contract under test
-------------------
- ``FakeClaudeExchange.handle`` routes, parses, records, authorizes and answers:
  JSON for plain calls (``model`` filled in from the request when absent, ids from one
  per-server sequence), chunked SSE for streaming calls, 404 for unknown routes,
  400 for non-object bodies (flagged, not recorded), 403 for unsigned requests
  (recorded, policy not consulted), token counts for ``count_tokens`` (policy not
  consulted), and simulated error statuses with retry headers.
- Every reply has ``request-id: req_fake_<n>``.
- ``require_signed_requests=False`` serves unsigned requests.

These run on the ``bedrock_mantle`` path; what differs per surface is covered in
``test_fake_claude_http_exchange_surfaces``, failures of the simulation itself in
``test_fake_claude_http_exchange_failures``.
"""

import json

from base_harness.testing.http_exchange import FakeClaudeExchange, IncomingHttpRequest
from base_harness.testing.http_replies import OutgoingHttpReply
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_errors import standard_http_error
from base_harness.testing.simulated_policies import ScriptedPolicy, SimulatedModelPolicy
from base_harness.testing.simulated_responses import text_response

BEARER_HEADER = ("Authorization", "Bearer fake-token")
MESSAGES_PATH = "/anthropic/v1/messages"


def build_exchange(
    policy: SimulatedModelPolicy, *, require_signed_requests: bool = True
) -> tuple[FakeClaudeExchange, RequestJournal]:
    journal = RequestJournal()
    exchange = FakeClaudeExchange(
        policy,
        journal,
        require_signed_requests=require_signed_requests,
        validate_protocol=True,
        region="us-east-1",
    )

    return exchange, journal


def valid_body(**extra: object) -> dict[str, object]:
    return {"model": "requested", "messages": [{"role": "user", "content": "hi"}], **extra}


def incoming(
    body: object,
    *,
    target: str = MESSAGES_PATH,
    method: str = "POST",
    signed: bool = True,
) -> IncomingHttpRequest:
    raw_body = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
    headers = (BEARER_HEADER,) if signed else ()

    return IncomingHttpRequest(method=method, target=target, headers=headers, body=raw_body)


def header(reply: OutgoingHttpReply, name: str) -> str | None:
    return next((value for key, value in reply.headers if key == name), None)


def json_body(reply: OutgoingHttpReply) -> dict[str, object]:
    assert not reply.chunked
    parsed = json.loads(b"".join(reply.body_chunks))
    assert isinstance(parsed, dict)

    return parsed


def error_message(reply: OutgoingHttpReply) -> str:
    error = json_body(reply)["error"]
    assert isinstance(error, dict)

    return str(error["message"])


# ---- Successful answers ---------------------------------------------------------------


def test_plain_call_gets_json_with_the_requested_model_and_request_ids() -> None:
    policy = ScriptedPolicy([text_response("one"), text_response("two", model="explicit")])
    exchange, journal = build_exchange(policy)

    first = exchange.handle(incoming(valid_body()))
    second = exchange.handle(incoming(valid_body()))

    assert first.status == 200
    assert header(first, "content-type") == "application/json"
    assert header(first, "request-id") == "req_fake_1"
    assert header(second, "request-id") == "req_fake_2"
    assert json_body(first)["model"] == "requested"
    assert json_body(second)["model"] == "explicit"
    assert (json_body(first)["id"], json_body(second)["id"]) == ("msg_fake_1", "msg_fake_2")
    assert journal.count == 2


def test_streaming_mantle_call_gets_chunked_server_sent_events() -> None:
    exchange, _journal = build_exchange(ScriptedPolicy([text_response("streamed")]))

    reply = exchange.handle(incoming(valid_body(stream=True), target=MESSAGES_PATH + "?beta=true"))

    assert reply.status == 200
    assert reply.chunked
    assert header(reply, "content-type") == "text/event-stream; charset=utf-8"
    assert reply.body_chunks[0].startswith(b"event: message_start\n")
    assert b'"model":"requested"' in reply.body_chunks[0]
    assert reply.body_chunks[-1] == b'event: message_stop\ndata: {"type":"message_stop"}\n\n'


def test_count_tokens_does_not_consult_the_policy() -> None:
    exchange, journal = build_exchange(ScriptedPolicy([]))
    request = incoming(valid_body(), target=MESSAGES_PATH + "/count_tokens")

    reply = exchange.handle(request)

    assert json_body(reply) == {"input_tokens": len(request.body) // 4}
    assert journal.last().path == MESSAGES_PATH + "/count_tokens"
    assert journal.failures() == ()


def test_simulated_error_status_and_retry_headers() -> None:
    error = standard_http_error(429, message="Throttled.", retry_after_seconds=0.1)
    exchange, _journal = build_exchange(ScriptedPolicy([error]))

    reply = exchange.handle(incoming(valid_body()))

    assert reply.status == 429
    assert json_body(reply)["error"] == {"type": "rate_limit_error", "message": "Throttled."}
    assert header(reply, "retry-after-ms") == "100"
    assert header(reply, "x-should-retry") is None


# ---- Refusals by the server -----------------------------------------------------------


def test_unknown_route_and_method_get_404() -> None:
    exchange, journal = build_exchange(ScriptedPolicy([]))

    unknown_path = exchange.handle(incoming({}, target="/v1/complete"))
    wrong_method = exchange.handle(incoming({}, method="GET"))

    assert unknown_path.status == 404
    assert wrong_method.status == 404
    assert json_body(unknown_path)["type"] == "error"
    assert journal.count == 0


def test_non_object_bodies_get_400_and_are_not_recorded() -> None:
    exchange, journal = build_exchange(ScriptedPolicy([]))

    assert exchange.handle(incoming(b"{not json")).status == 400
    assert exchange.handle(incoming([1, 2, 3])).status == 400
    assert journal.count == 0
    assert [failure.kind for failure in journal.failures()] == ["protocol_violation"] * 2


def test_unsigned_request_is_recorded_and_refused_without_consulting_the_policy() -> None:
    policy = ScriptedPolicy([text_response("unused")])
    exchange, journal = build_exchange(policy)

    reply = exchange.handle(incoming(valid_body(), signed=False))

    assert reply.status == 403
    assert "Missing Authentication Token" in error_message(reply)
    assert journal.last().authorization_scheme is None
    assert policy.remaining_count == 1


def test_unsigned_request_is_served_when_signing_is_not_required() -> None:
    exchange, _journal = build_exchange(
        ScriptedPolicy([text_response("ok")]), require_signed_requests=False
    )

    assert exchange.handle(incoming(valid_body(), signed=False)).status == 200
