"""Unit tests for ``simulated_policies``: how scripted, rule and routed policies answer.

Contract under test
-------------------
- ``ScriptedPolicy`` answers one reply per request, in order, then raises
  ``AssertionError("script exhausted")``.
- ``RulePolicy`` answers with the reply builder of the first rule whose predicate
  matches, skipping rules that do not match.
- ``RoutedPolicy`` delegates to the policy whose marker is a substring of the request's
  system text.

These tests are pure: requests are built directly, with no server and no HTTP.
"""

import pytest

from base_harness.testing import (
    ClaudeSurface,
    RecordedRequest,
    RoutedPolicy,
    RulePolicy,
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


def test_the_first_matching_rule_answers() -> None:
    weather_reply = text_reply("Sunny.")
    policy = RulePolicy(
        [
            (lambda request: "time" in request.last_user_text, lambda _: text_reply("Noon.")),
            (lambda request: "weather" in request.last_user_text, lambda _: weather_reply),
            (lambda _: True, lambda _: text_reply("Fallback.")),
        ]
    )

    assert policy.respond(recorded_request(user_text="The weather?")) is weather_reply


def test_routes_are_chosen_by_the_system_marker() -> None:
    report_reply = text_reply("Report.")
    policy = RoutedPolicy(
        {
            "PLANNER": ScriptedPolicy([text_reply("Plan.")]),
            "REPORTER": ScriptedPolicy([report_reply]),
        }
    )

    assert policy.respond(recorded_request(system="You are the REPORTER.")) is report_reply
