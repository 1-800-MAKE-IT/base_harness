"""Unit tests for ``message_validation``: the conversation rules the fake server enforces.

Contract under test
-------------------
``message_violations(body)`` returns ``()`` for a valid history (string and block
content, parallel tool calls answered in one user message, nested tool_result text,
consecutive user messages),
and exactly one sentence for a history that breaks exactly one rule:
1. the conversation starts or ends with an assistant message;
2. a message is empty, or a text block is, also inside a ``tool_result``;
3. a ``tool_use`` is unanswered or answered twice, a ``tool_result`` answers nothing, or it
   comes after another block;
4. a ``tool_use`` id is reused in a later turn.

These tests are pure: no server, no HTTP.
"""

from typing import Any

import pytest

from base_harness.testing.message_validation import message_violations

USER_TEXT = {"role": "user", "content": "Find the weather."}

PARALLEL_CALLS = {
    "role": "assistant",
    "content": [
        {"type": "text", "text": "Checking."},
        {"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {"city": "Paris"}},
        {"type": "tool_use", "id": "toolu_2", "name": "get_time", "input": {}},
    ],
}

BOTH_RESULTS = {
    "role": "user",
    "content": [
        {"type": "tool_result", "tool_use_id": "toolu_1", "content": "Sunny"},
        {
            "type": "tool_result",
            "tool_use_id": "toolu_2",
            "content": [{"type": "text", "text": "Noon"}],
        },
        {"type": "text", "text": "Continue."},
    ],
}

TEXT_BLOCK = {"type": "text", "text": "Continue."}


def one_result(content: object) -> dict[str, Any]:
    """A user message that answers only the first call."""
    block = {"type": "tool_result", "tool_use_id": "toolu_1", "content": content}
    return {"role": "user", "content": [block]}


FIRST_RESULT_ONLY = one_result("Sunny")

REPEATED_CALL = {
    "role": "assistant",
    "content": [{"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {}}],
}

CASES = [
    pytest.param([USER_TEXT, PARALLEL_CALLS, BOTH_RESULTS], (), id="valid"),
    pytest.param(
        [USER_TEXT, {"role": "assistant", "content": "Done."}],
        ("first and the last message",),
        id="rule-1-ends-with-assistant",
    ),
    pytest.param(
        [USER_TEXT, PARALLEL_CALLS, BOTH_RESULTS, {"role": "user", "content": "Again."}],
        (),
        id="valid-consecutive-users",
    ),
    pytest.param(
        [USER_TEXT, {"role": "assistant", "content": [{"type": "text", "text": ""}]}, USER_TEXT],
        ("empty text",),
        id="rule-2-empty-text-block",
    ),
    pytest.param(
        [{"role": "assistant", "content": "Hello."}, USER_TEXT],
        ("first and the last message",),
        id="rule-1-starts-with-assistant",
    ),
    pytest.param(
        [{"role": "user", "content": ""}],
        ("empty content",),
        id="rule-2-empty-content",
    ),
    pytest.param(
        [USER_TEXT, REPEATED_CALL, one_result([{"type": "text", "text": ""}])],
        ("empty text",),
        id="rule-2-empty-text-in-a-result",
    ),
    pytest.param(
        [USER_TEXT, REPEATED_CALL, {"role": "user", "content": FIRST_RESULT_ONLY["content"] * 2}],
        ("exactly one tool_result",),
        id="rule-3-answered-twice",
    ),
    pytest.param([FIRST_RESULT_ONLY], ("answers no tool_use",), id="rule-3-orphan-result"),
    pytest.param(
        [
            USER_TEXT,
            REPEATED_CALL,
            {"role": "user", "content": [TEXT_BLOCK, *FIRST_RESULT_ONLY["content"]]},
        ],
        ("before every other block",),
        id="rule-3-result-after-text",
    ),
    pytest.param(
        [USER_TEXT, PARALLEL_CALLS, FIRST_RESULT_ONLY],
        ("'toolu_2'",),
        id="rule-3-unanswered-tool-use",
    ),
    pytest.param(
        [USER_TEXT, REPEATED_CALL, FIRST_RESULT_ONLY, REPEATED_CALL, FIRST_RESULT_ONLY],
        ("more than once",),
        id="rule-4-reused-tool-use-id",
    ),
]


@pytest.mark.parametrize(("messages", "expected_fragments"), CASES)
def test_each_rule_is_reported_once(
    messages: list[dict[str, object]], expected_fragments: tuple[str, ...]
) -> None:
    violations = message_violations({"messages": messages})

    assert len(violations) == len(expected_fragments), violations
    for fragment, sentence in zip(expected_fragments, violations, strict=True):
        assert fragment in sentence
