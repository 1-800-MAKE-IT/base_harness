"""Unit tests for how ``FakeClaudeExchange`` reports failures of the simulation itself.

Contract under test
-------------------
- ``handle`` never raises: script exhaustion, policy exceptions and policies returning
  something that is neither a response mapping nor a ``SimulatedHttpError`` all become
  HTTP 500 ``api_error`` replies; so does a malformed response message, identically for
  ``create`` and ``stream`` (one validation point).
- Those replies carry ``x-should-retry: false`` (so the SDK does not retry a broken
  simulation) and the usual ``request-id``; the message explains the failure, with the
  error type and the innermost traceback frames for exceptions.
- Each failure is recorded in the journal with its kind: ``script_exhausted``,
  ``unexpected_exception`` or ``simulation_error``.

No sockets are involved: requests are handed to the exchange directly.
"""

import dataclasses
import json
from typing import cast

from base_harness.testing.http_exchange import FakeClaudeExchange, IncomingHttpRequest
from base_harness.testing.http_replies import OutgoingHttpReply
from base_harness.testing.recorded_request import RecordedRequest
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_policies import ScriptedPolicy
from base_harness.testing.simulated_responses import text_response

SIGNED_REQUEST = IncomingHttpRequest(
    method="POST",
    target="/anthropic/v1/messages",
    headers=(("Authorization", "Bearer fake-token"),),
    body=json.dumps({"model": "requested", "messages": [{"role": "user", "content": "hi"}]}).encode(
        "utf-8"
    ),
)


def build_exchange(policy: ScriptedPolicy) -> tuple[FakeClaudeExchange, RequestJournal]:
    journal = RequestJournal()
    exchange = FakeClaudeExchange(
        policy, journal, require_signed_requests=True, validate_protocol=True, region="us-east-1"
    )

    return exchange, journal


def header(reply: OutgoingHttpReply, name: str) -> str | None:
    return next((value for key, value in reply.headers if key == name), None)


def error_message(reply: OutgoingHttpReply) -> str:
    body = json.loads(b"".join(reply.body_chunks))
    assert body["type"] == "error"
    assert body["error"]["type"] == "api_error"

    return str(body["error"]["message"])


def test_script_exhaustion_becomes_a_non_retryable_500() -> None:
    exchange, journal = build_exchange(ScriptedPolicy([]))

    reply = exchange.handle(SIGNED_REQUEST)

    assert reply.status == 500
    assert header(reply, "x-should-retry") == "false"
    assert header(reply, "request-id") == "req_fake_1"
    assert "ScriptedPolicy received request number 1" in error_message(reply)
    assert journal.script_exhausted()


def test_policy_exceptions_and_bad_results_become_500_with_a_summary() -> None:
    def crash(request: RecordedRequest) -> dict[str, object]:
        raise RuntimeError("policy bug")

    def wrong_type(request: RecordedRequest) -> dict[str, object]:
        # Simulates a badly written user policy that lies about its return type.
        return cast("dict[str, object]", ["not", "a", "mapping"])

    exchange, journal = build_exchange(ScriptedPolicy([crash, wrong_type]))

    crashed = exchange.handle(SIGNED_REQUEST)
    mistyped = exchange.handle(SIGNED_REQUEST)

    assert crashed.status == 500
    assert header(crashed, "x-should-retry") == "false"
    assert "RuntimeError: policy bug" in error_message(crashed)
    assert "in crash" in error_message(crashed)
    assert mistyped.status == 500
    assert "InvalidSimulationError" in error_message(mistyped)
    assert [failure.kind for failure in journal.failures()] == [
        "unexpected_exception",
        "simulation_error",
    ]


def test_malformed_policy_messages_fail_the_same_way_for_create_and_stream() -> None:
    broken = {**text_response("x"), "content": [{"type": "tool_use", "name": "get_weather"}]}
    exchange, journal = build_exchange(ScriptedPolicy([broken, broken]))
    streaming_body = {**json.loads(SIGNED_REQUEST.body), "stream": True}
    streaming_request = dataclasses.replace(
        SIGNED_REQUEST, body=json.dumps(streaming_body).encode("utf-8")
    )

    created = exchange.handle(SIGNED_REQUEST)
    streamed = exchange.handle(streaming_request)

    assert (created.status, streamed.status) == (500, 500)
    assert "content[0] (tool_use) needs an object 'input'" in error_message(created)
    assert error_message(created) == error_message(streamed)
    assert [failure.kind for failure in journal.failures()] == ["simulation_error"] * 2
