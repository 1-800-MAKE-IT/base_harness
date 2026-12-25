"""Unit tests for ``simulated_policies``: how scripted and routed policies answer.

Contract under test
-------------------
- ``ScriptedPolicy`` answers one reply per request, in order, then raises
  ``AssertionError("script exhausted")``.
- ``RoutedPolicy`` delegates to the first policy whose marker is a substring of the
  request's system text, and raises ``AssertionError`` when there is none.

These tests are pure: requests are built directly, with no server and no HTTP.
"""

import pytest

from base_harness.testing import (
    ClaudeSurface,
    RecordedRequest,
    RoutedPolicy,
    ScriptedPolicy,
    rate_limited,
    text_reply,
)


def recorded_request(*, system: str = "", user_text: str = "Hello") -> RecordedRequest:
    body = {
        "model": "claude-opus-5-5",
        "max_tokens": 64,
        "system": system,
        "messages": [{"role": "user", "content": user_text}],
    }

    return RecordedRequest(
        surface=ClaudeSurface.ANTHROPIC,
        path="/v1/messages",
        headers={},
        body=body,
        streaming=False,
    )


def test_a_script_answers_in_order_then_is_exhausted() -> None:
    first_reply = text_reply("First.")
    second_reply = rate_limited()
    policy = ScriptedPolicy([first_reply, second_reply])

    assert policy.respond(recorded_request()) is first_reply
    assert policy.respond(recorded_request()) is second_reply

    with pytest.raises(AssertionError, match="script exhausted"):
        policy.respond(recorded_request())


def test_the_first_route_whose_marker_matches_answers() -> None:
    report_reply = text_reply("Report.")
    policy = RoutedPolicy(
        {
            "PLANNER": ScriptedPolicy([]),
            "REPORTER": ScriptedPolicy([report_reply]),
            "You are": ScriptedPolicy([]),
        }
    )

    assert policy.respond(recorded_request(system="You are the REPORTER.")) is report_reply

    with pytest.raises(AssertionError, match="no route marker"):
        policy.respond(recorded_request(system="Somebody else."))
