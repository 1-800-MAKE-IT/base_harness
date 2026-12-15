"""Unit tests for ``base_harness.testing.request_inspection``.

Contract under test
-------------------
- ``last_tool_results`` returns the ``tool_result`` blocks of the last message only when
  it is a user message with block content; ``()`` for string content, a trailing
  assistant message or an empty conversation.
- ``available_tool_names`` lists the offered tools in request order.
- ``last_user_text`` returns the latest user message's text (string content, or its
  ``text`` blocks joined with newlines), skipping assistant messages; ``""`` when there
  is no user message.

These tests are pure: no server, no SDK.
"""

from base_harness.testing.recorded_request import RecordedRequest, build_recorded_request
from base_harness.testing.request_inspection import (
    available_tool_names,
    last_tool_results,
    last_user_text,
)


def build_request(*, messages: list[object], tools: list[object] | None = None) -> RecordedRequest:
    body: dict[str, object] = {
        "model": "anthropic.claude-opus-5-5",
        "messages": messages,
        "tools": tools if tools is not None else [],
    }

    return build_recorded_request(
        method="POST",
        path="/anthropic/v1/messages",
        headers=[],
        body=body,
        surface="bedrock_mantle",
    )


def test_last_tool_results_reads_only_a_trailing_user_message() -> None:
    tool_result = {"type": "tool_result", "tool_use_id": "toolu_fake_1", "content": "18C"}
    with_results = build_request(
        messages=[
            {"role": "user", "content": "weather?"},
            {"role": "assistant", "content": [{"type": "tool_use", "id": "toolu_fake_1"}]},
            {"role": "user", "content": [tool_result, {"type": "text", "text": "note"}]},
        ]
    )
    plain_user_message = build_request(messages=[{"role": "user", "content": "hi"}])
    ending_with_assistant = build_request(messages=[{"role": "assistant", "content": "done"}])

    assert last_tool_results(with_results) == (tool_result,)
    assert last_tool_results(plain_user_message) == ()
    assert last_tool_results(ending_with_assistant) == ()
    assert last_tool_results(build_request(messages=[])) == ()


def test_available_tool_names_and_last_user_text() -> None:
    request = build_request(
        tools=[{"name": "calculator"}, {"name": "emit_output"}],
        messages=[
            {
                "role": "user",
                "content": [{"type": "text", "text": "a"}, {"type": "text", "text": "b"}],
            },
            {"role": "assistant", "content": "ok"},
        ],
    )

    assert available_tool_names(request) == ("calculator", "emit_output")
    assert last_user_text(request) == "a\nb"
    assert last_user_text(build_request(messages=[{"role": "user", "content": "plain"}])) == "plain"
    assert last_user_text(build_request(messages=[])) == ""
