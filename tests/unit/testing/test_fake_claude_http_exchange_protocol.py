"""Unit tests for how ``FakeClaudeExchange`` refuses Messages protocol violations.

Contract under test
-------------------
- With ``validate_protocol=True`` a body breaking the protocol is recorded, refused
  with HTTP 400 ``invalid_request_error`` whose message lists the violations one per
  line, carries ``x-should-retry: false`` and a ``request-id``, is flagged in the
  journal as a ``"protocol_violation"`` failure, and never reaches the policy.
- Validation applies to ``count_tokens`` and bedrock-runtime ``invoke`` bodies too.
- Authorization is checked first: an unsigned, invalid request gets 403 and no flag.
- With ``validate_protocol=False`` the same body is answered by the policy.
"""

import json

from base_harness.testing.http_exchange import FakeClaudeExchange, IncomingHttpRequest
from base_harness.testing.http_replies import OutgoingHttpReply
from base_harness.testing.request_journal import RequestJournal
from base_harness.testing.simulated_policies import ScriptedPolicy
from base_harness.testing.simulated_responses import text_response


def bad_body() -> dict[str, object]:
    """Two violations: a removed sampling parameter and an assistant-first conversation."""
    return {
        "model": "requested",
        "temperature": 0.5,
        "messages": [
            {"role": "assistant", "content": "I speak first."},
            {"role": "user", "content": "Hi"},
        ],
    }


def build_exchange(
    policy: ScriptedPolicy, *, validate_protocol: bool = True
) -> tuple[FakeClaudeExchange, RequestJournal]:
    journal = RequestJournal()
    exchange = FakeClaudeExchange(
        policy,
        journal,
        require_signed_requests=True,
        validate_protocol=validate_protocol,
        region="us-east-1",
    )

    return exchange, journal


def incoming(target: str = "/anthropic/v1/messages", *, signed: bool = True) -> IncomingHttpRequest:
    headers = (("Authorization", "Bearer fake-token"),) if signed else ()

    return IncomingHttpRequest(
        method="POST", target=target, headers=headers, body=json.dumps(bad_body()).encode("utf-8")
    )


def header(reply: OutgoingHttpReply, name: str) -> str | None:
    return next((value for key, value in reply.headers if key == name), None)


def test_violations_are_refused_flagged_and_never_reach_the_policy() -> None:
    policy = ScriptedPolicy([text_response("unused")])
    exchange, journal = build_exchange(policy)

    reply = exchange.handle(incoming())
    error = json.loads(b"".join(reply.body_chunks))["error"]

    assert reply.status == 400
    assert header(reply, "x-should-retry") == "false"
    assert header(reply, "request-id") == "req_fake_1"
    assert error["type"] == "invalid_request_error"
    assert error["message"] == (
        "'temperature' is not supported by this API version; remove it.\nmessages[0] has role "
        "'assistant'; the first message must be 'user'."
    )
    assert journal.count == 1
    assert [failure.kind for failure in journal.failures()] == ["protocol_violation"]
    assert journal.failures()[0].description == error["message"]
    assert policy.remaining_count == 1


def test_count_tokens_and_runtime_invoke_bodies_are_validated() -> None:
    exchange, journal = build_exchange(ScriptedPolicy([]))

    counted = exchange.handle(incoming("/anthropic/v1/messages/count_tokens"))
    invoked = exchange.handle(incoming("/model/some-model/invoke"))

    assert (counted.status, invoked.status) == (400, 400)
    assert len(journal.failures()) == 2


def test_authorization_is_checked_before_the_protocol() -> None:
    exchange, journal = build_exchange(ScriptedPolicy([]))

    reply = exchange.handle(incoming(signed=False))

    assert reply.status == 403
    assert journal.failures() == ()


def test_validation_can_be_turned_off() -> None:
    exchange, journal = build_exchange(
        ScriptedPolicy([text_response("ok")]), validate_protocol=False
    )

    assert exchange.handle(incoming()).status == 200
    journal.assert_no_failures()
