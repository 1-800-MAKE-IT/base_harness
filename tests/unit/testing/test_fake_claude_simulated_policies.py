"""Unit tests for ``base_harness.testing.simulated_policies``.

Contract under test
-------------------
- ``ScriptedPolicy`` answers with its items in order (dicts, errors, and policies or
  factories asked with the request), counts ``remaining_count``, raises ``ScriptExhaustedError`` (an
  ``AssertionError``) past the end, and hands out each item once under concurrency.
- ``RuleBasedPolicy``: first matching predicate wins, then the fallback, else
  ``UnmatchedRequestError``. Handlers may be policies or plain factories.
- ``RoutedPolicy``: first marker found in the system prompt wins, then the default,
  else ``UnmatchedRequestError``; empty markers raise ``InvalidSimulationError``.

Rule predicates use ``last_user_text`` (tested in ``test_fake_claude_request_inspection``).
These tests are pure: no server, no SDK.
"""

import threading

import pytest

from base_harness.testing.recorded_request import RecordedRequest, build_recorded_request
from base_harness.testing.request_inspection import last_user_text
from base_harness.testing.simulated_errors import SimulatedHttpError, standard_http_error
from base_harness.testing.simulated_policies import (
    RoutedPolicy,
    RuleBasedPolicy,
    ScriptedPolicy,
    SimulatedModelPolicy,
    SimulatedResult,
)
from base_harness.testing.simulated_responses import text_response
from base_harness.testing.testing_errors import (
    InvalidSimulationError,
    ScriptExhaustedError,
    UnmatchedRequestError,
)


def build_request(*, system: str = "", messages: list[object] | None = None) -> RecordedRequest:
    body: dict[str, object] = {
        "model": "anthropic.claude-opus-5-5",
        "system": system,
        "messages": messages if messages is not None else [{"role": "user", "content": "hi"}],
    }

    return build_recorded_request(
        method="POST",
        path="/anthropic/v1/messages",
        headers=[],
        body=body,
        surface="bedrock_mantle",
    )


def response_text(result: SimulatedResult) -> str:
    assert not isinstance(result, SimulatedHttpError)
    content = result["content"]
    assert isinstance(content, list)

    return str(content[-1]["text"])


# ---- ScriptedPolicy -------------------------------------------------------------------


def test_scripted_policy_answers_in_order_then_reports_exhaustion() -> None:
    error = standard_http_error(429)
    policy = ScriptedPolicy(
        [
            text_response("first"),
            error,
            lambda request: text_response(f"echo {last_user_text(request)}"),
            ScriptedPolicy([text_response("from a nested policy")]),
        ]
    )
    request = build_request()

    assert isinstance(policy, SimulatedModelPolicy)
    assert policy.remaining_count == 4
    assert response_text(policy.respond(request)) == "first"
    assert policy.respond(request) is error
    assert response_text(policy.respond(request)) == "echo hi"
    assert response_text(policy.respond(request)) == "from a nested policy"
    assert policy.remaining_count == 0

    with pytest.raises(ScriptExhaustedError, match="only 4 response"):
        policy.respond(request)

    assert issubclass(ScriptExhaustedError, AssertionError)


def test_scripted_policy_hands_out_each_item_once_under_concurrency() -> None:
    item_count = 200
    policy = ScriptedPolicy([text_response(str(position)) for position in range(item_count)])
    answers: list[str] = []
    answers_lock = threading.Lock()

    def consume(count: int) -> None:
        for _ in range(count):
            answer = response_text(policy.respond(build_request()))
            with answers_lock:
                answers.append(answer)

    threads = [threading.Thread(target=consume, args=(item_count // 4,)) for _ in range(4)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert sorted(answers, key=int) == [str(position) for position in range(item_count)]


# ---- RuleBasedPolicy ------------------------------------------------------------------


def test_rule_based_policy_uses_the_first_matching_rule_then_the_fallback() -> None:
    nested_policy = ScriptedPolicy([text_response("from nested policy")])
    policy = RuleBasedPolicy(
        [
            (lambda request: "weather" in last_user_text(request), nested_policy),
            (lambda _request: True, lambda _request: text_response("second rule")),
        ],
        fallback=lambda _request: text_response("fallback"),
    )
    weather_request = build_request(messages=[{"role": "user", "content": "weather?"}])

    assert response_text(policy.respond(weather_request)) == "from nested policy"
    assert response_text(policy.respond(build_request())) == "second rule"

    fallback_only = RuleBasedPolicy([], fallback=lambda _request: text_response("fallback"))
    assert response_text(fallback_only.respond(build_request())) == "fallback"


def test_rule_based_policy_without_match_or_fallback_raises() -> None:
    policy = RuleBasedPolicy([(lambda _request: False, lambda _request: text_response("never"))])

    with pytest.raises(UnmatchedRequestError, match="none of its 1 rule"):
        policy.respond(build_request())


# ---- RoutedPolicy ---------------------------------------------------------------------


def test_routed_policy_routes_by_system_prompt_marker() -> None:
    policy = RoutedPolicy(
        {
            "[gate-verifier]": lambda _request: text_response("verifier"),
            "[worker]": ScriptedPolicy([text_response("worker")]),
        },
        default=lambda _request: text_response("default"),
    )

    assert response_text(policy.respond(build_request(system="You are [worker]."))) == "worker"
    verifier_request = build_request(system="[worker] [gate-verifier]")
    assert response_text(policy.respond(verifier_request)) == "verifier"
    assert response_text(policy.respond(build_request(system="other"))) == "default"


def test_routed_policy_failures() -> None:
    policy = RoutedPolicy({"[worker]": lambda _request: text_response("worker")})

    with pytest.raises(UnmatchedRequestError, match="no default route"):
        policy.respond(build_request(system="other"))

    with pytest.raises(InvalidSimulationError, match="must not be empty"):
        RoutedPolicy({"": lambda _request: text_response("everything")})
