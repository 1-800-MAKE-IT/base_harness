"""Unit tests for ``simulated_responses`` and ``simulated_content``.

Contract under test
-------------------
- ``text_response``, ``tool_use_response``, ``refusal_response`` and
  ``truncated_response`` return Messages API response dicts with the right content
  blocks, stop reason, stop details and usage, but no server-assigned parts: no
  message ``id``, no ``tool_use`` id unless the call names one (the server assigns
  them, see ``test_fake_claude_simulated_message_completion``).
- ``model=None`` omits ``model`` (the server fills it in later).
- Thinking blocks carry the deterministic fake signature ``"sig_" + sha256[:24]``.
- Builders are deterministic; invalid inputs raise ``InvalidSimulationError``.

These tests are pure: no server, no SDK.
"""

import hashlib
from collections.abc import Callable

import pytest

from base_harness.testing.simulated_content import (
    SimulatedToolCall,
    SimulatedUsage,
    fake_signature,
)
from base_harness.testing.simulated_responses import (
    refusal_response,
    text_response,
    tool_use_response,
    truncated_response,
)
from base_harness.testing.testing_errors import InvalidSimulationError


def test_text_response_has_the_messages_api_shape() -> None:
    response = text_response("Hello.", model="anthropic.claude-opus-5-5")

    assert response["type"] == "message"
    assert response["role"] == "assistant"
    assert response["model"] == "anthropic.claude-opus-5-5"
    assert response["content"] == [{"type": "text", "text": "Hello."}]
    assert response["stop_reason"] == "end_turn"
    assert response["stop_sequence"] is None
    assert response["usage"] == {
        "input_tokens": 25,
        "output_tokens": 10,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 0,
    }
    assert "id" not in response


def test_model_is_omitted_when_not_given() -> None:
    assert "model" not in text_response("Hello.")


def test_thinking_block_comes_first_with_a_deterministic_signature() -> None:
    response = text_response("Answer.", thinking="Reasoning.")
    expected_signature = "sig_" + hashlib.sha256(b"Reasoning.").hexdigest()[:24]

    assert response["content"] == [
        {"type": "thinking", "thinking": "Reasoning.", "signature": expected_signature},
        {"type": "text", "text": "Answer."},
    ]
    assert fake_signature("Reasoning.") == expected_signature


def test_custom_usage_and_stop_reason() -> None:
    usage = SimulatedUsage(
        input_tokens=7, output_tokens=3, cache_creation_input_tokens=2, cache_read_input_tokens=1
    )
    response = text_response("Hi", usage=usage, stop_reason="stop_sequence")

    assert response["stop_reason"] == "stop_sequence"
    assert response["usage"] == usage.as_wire_dict()


def test_tool_use_response_leaves_ids_to_the_server() -> None:
    calls = [
        SimulatedToolCall(name="get_weather", arguments={"city": "Paris"}),
        SimulatedToolCall(name="get_time", arguments={"zone": "UTC"}, identifier="toolu_custom"),
    ]

    response = tool_use_response(calls, text="Checking.", thinking="Two tools.")

    content = response["content"]
    assert isinstance(content, list)
    assert [block["type"] for block in content] == ["thinking", "text", "tool_use", "tool_use"]
    assert content[2] == {"type": "tool_use", "name": "get_weather", "input": {"city": "Paris"}}
    assert content[3]["id"] == "toolu_custom"
    assert response["stop_reason"] == "tool_use"
    assert "id" not in response


def test_builders_are_deterministic_and_random_free() -> None:
    call = SimulatedToolCall(name="get_weather", arguments={"city": "Paris"})

    assert tool_use_response([call, call]) == tool_use_response([call, call])
    assert text_response("Hi", thinking="Hmm") == text_response("Hi", thinking="Hmm")


def test_refusal_response_has_stop_details_and_no_content() -> None:
    response = refusal_response(category="bio", explanation="Declined.")

    assert response["content"] == []
    assert response["stop_reason"] == "refusal"
    assert response["stop_details"] == {
        "type": "refusal",
        "category": "bio",
        "explanation": "Declined.",
    }


def test_truncated_response_stops_at_max_tokens() -> None:
    response = truncated_response(partial_text="The answer is")

    assert response["stop_reason"] == "max_tokens"
    assert response["content"] == [{"type": "text", "text": "The answer is"}]


@pytest.mark.parametrize(
    "build_invalid",
    [
        lambda: tool_use_response([]),
        lambda: tool_use_response([SimulatedToolCall(name="", arguments={})]),
        lambda: SimulatedUsage(input_tokens=-1),
    ],
    ids=["no-calls", "empty-tool-name", "negative-usage"],
)
def test_invalid_inputs_are_rejected(build_invalid: Callable[[], object]) -> None:
    with pytest.raises(InvalidSimulationError):
        build_invalid()
