"""Unit tests for ``simulated_message_completion`` and ``simulated_message_validation``.

Contract under test
-------------------
- ``complete_simulated_message`` fills the message ``id`` (``msg_fake_<n>``), the
  ``model`` (the requested one) and every missing ``tool_use`` id (``toolu_fake_<n>``)
  from one ``ResponseIdentifierSequence``; explicit ids and models win; the input is
  never mutated, so completing the same dict twice gives fresh ids each time.
- ``validate_simulated_message`` refuses every malformed message with
  ``InvalidSimulationError`` naming the problem, and accepts every builder output once
  completed.

These tests are pure: no server, no SDK.
"""

import copy
from collections.abc import Callable
from typing import Any

import pytest

from base_harness.testing.simulated_content import SimulatedToolCall
from base_harness.testing.simulated_message_completion import (
    ResponseIdentifierSequence,
    complete_simulated_message,
)
from base_harness.testing.simulated_message_validation import validate_simulated_message
from base_harness.testing.simulated_responses import (
    refusal_response,
    text_response,
    tool_use_response,
    truncated_response,
)
from base_harness.testing.testing_errors import InvalidSimulationError


def weather_call() -> SimulatedToolCall:
    return SimulatedToolCall(name="get_weather", arguments={"city": "Paris"})


def complete(message: dict[str, object], identifiers: ResponseIdentifierSequence) -> dict[str, Any]:
    return complete_simulated_message(message, requested_model="model-a", identifiers=identifiers)


# ---- Completion ------------------------------------------------------------------------


def test_completion_fills_ids_and_model_from_one_sequence() -> None:
    identifiers = ResponseIdentifierSequence()

    first = complete(tool_use_response([weather_call(), weather_call()]), identifiers)
    second = complete(tool_use_response([weather_call()]), identifiers)

    assert first["id"] == "msg_fake_1"
    assert first["model"] == "model-a"
    assert [block["id"] for block in first["content"]] == ["toolu_fake_1", "toolu_fake_2"]
    assert second["id"] == "msg_fake_2"
    assert [block["id"] for block in second["content"]] == ["toolu_fake_3"]


def test_explicit_ids_and_model_win() -> None:
    call = SimulatedToolCall(name="get_weather", arguments={}, identifier="toolu_custom")
    message = {**tool_use_response([call], model="model-b"), "id": "msg_custom"}

    completed = complete(message, ResponseIdentifierSequence())

    assert completed["id"] == "msg_custom"
    assert completed["model"] == "model-b"
    assert completed["content"][0]["id"] == "toolu_custom"


def test_the_same_scripted_dict_gets_fresh_ids_and_is_never_mutated() -> None:
    identifiers = ResponseIdentifierSequence()
    scripted = tool_use_response([weather_call()])
    pristine = copy.deepcopy(scripted)

    first = complete(scripted, identifiers)
    second = complete(scripted, identifiers)

    assert scripted == pristine
    assert first["content"][0]["id"] != second["content"][0]["id"]
    assert first["id"] != second["id"]


@pytest.mark.parametrize(
    "build",
    [
        lambda: text_response("Hi", thinking="Hmm"),
        lambda: tool_use_response([weather_call()], text="Checking."),
        refusal_response,
        lambda: truncated_response(partial_text="The answer"),
    ],
    ids=["text", "tool-use", "refusal", "truncated"],
)
def test_every_builder_output_completes_and_validates(
    build: Callable[[], dict[str, object]],
) -> None:
    validate_simulated_message(complete(build(), ResponseIdentifierSequence()))


# ---- Validation ------------------------------------------------------------------------


def valid_message() -> dict[str, object]:
    return complete(text_response("Hi"), ResponseIdentifierSequence())


def with_block(block: object) -> dict[str, object]:
    return {**valid_message(), "content": [block]}


@pytest.mark.parametrize(
    ("malformed", "expected_fragment"),
    [
        ({**valid_message(), "role": "user"}, "role 'assistant'"),
        ({**valid_message(), "id": ""}, "non-empty string 'id'"),
        ({**valid_message(), "stop_reason": 3}, "non-string 'stop_reason'"),
        ({**valid_message(), "usage": {"input_tokens": 1}}, "'usage' object"),
        ({**valid_message(), "content": "text"}, "'content' list"),
        (with_block("text"), "content[0] must be an object"),
        (with_block({"type": "text"}), "string 'text'"),
        (with_block({"type": "text", "text": "a", "citations": "x"}), "'citations'"),
        (with_block({"type": "thinking", "thinking": "a"}), "string 'signature'"),
        (with_block({"type": "redacted_thinking"}), "string 'data'"),
        (with_block({"type": "tool_use", "id": "t", "name": "n"}), "object 'input'"),
        (with_block({"type": "tool_use", "name": "n", "input": {}}), "string 'id'"),
        (with_block({"type": "server_tool_use", "id": "s", "input": {}}), "string 'name'"),
    ],
    ids=lambda value: value if isinstance(value, str) else "",
)
def test_malformed_messages_are_refused(
    malformed: dict[str, object], expected_fragment: str
) -> None:
    with pytest.raises(InvalidSimulationError, match="Invalid simulated response") as raised:
        validate_simulated_message(malformed)

    assert expected_fragment in str(raised.value)
