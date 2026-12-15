"""Unit tests: each structure, pairing and parameter rule rejects its known-bad body.

Contract under test
-------------------
``find_protocol_violations`` reports exactly one readable violation for each body
below, each body breaking exactly one rule: unanswered ``tool_use``, orphan or
duplicate ``tool_result``, a block (text or image) before a ``tool_result`` (also
across merged user messages), duplicate ``tool_use`` ids, a ``tool_use`` of an
undeclared tool (also with no tools at all), the first-message and role rules,
mid-conversation system placement and assistant prefill.

Parameter rules live in ``test_fake_claude_protocol_parameter_violations``, content
and cache rules in ``test_fake_claude_protocol_content_violations``, known-good
bodies in ``test_fake_claude_protocol_valid_bodies``. Every body is built fresh per
test (no shared mutable data).
"""

from collections.abc import Callable

import pytest

from base_harness.testing.messages_protocol_validation import find_protocol_violations


def weather_tool() -> dict[str, object]:
    return {"name": "get_weather", "input_schema": {"type": "object"}}


def user(content: object) -> dict[str, object]:
    return {"role": "user", "content": content}


def assistant(content: object) -> dict[str, object]:
    return {"role": "assistant", "content": content}


def system(content: object) -> dict[str, object]:
    return {"role": "system", "content": content}


def tool_use(identifier: str, name: str = "get_weather") -> dict[str, object]:
    return {"type": "tool_use", "id": identifier, "name": name, "input": {}}


def tool_result(identifier: str) -> dict[str, object]:
    return {"type": "tool_result", "tool_use_id": identifier, "content": "18C"}


def asked() -> dict[str, object]:
    return user("Weather in Paris?")


def called() -> dict[str, object]:
    return assistant([tool_use("toolu_1")])


def answered() -> dict[str, object]:
    return user([tool_result("toolu_1")])


def body(messages: object, **extra: object) -> dict[str, object]:
    return {"model": "m", "tools": [weather_tool()], "messages": messages, **extra}


def image() -> dict[str, object]:
    return {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": "AA"}}


BAD_BODIES = (
    pytest.param(
        lambda: body([asked(), called(), user("Never mind.")]),
        "messages[1]: tool_use 'toolu_1' has no matching tool_result in the immediately "
        "following user message (messages[2]).",
        id="unanswered-tool-use",
    ),
    pytest.param(
        lambda: body([asked(), called(), user([tool_result("toolu_1"), tool_result("toolu_2")])]),
        "messages[2]: tool_result references tool_use_id 'toolu_2', which is not a tool_use "
        "in the immediately preceding assistant message.",
        id="orphan-tool-result",
    ),
    pytest.param(
        lambda: body([asked(), called(), user([tool_result("toolu_1"), tool_result("toolu_1")])]),
        "messages[2]: tool_use_id 'toolu_1' has more than one tool_result; each tool_use must "
        "have exactly one result.",
        id="duplicate-tool-result",
    ),
    pytest.param(
        lambda: body(
            [asked(), called(), user([{"type": "text", "text": "Here:"}, tool_result("toolu_1")])]
        ),
        "messages[2]: a 'text' block comes before a tool_result block; tool_result blocks "
        "must come first in a user message.",
        id="text-before-tool-result",
    ),
    pytest.param(
        lambda: body([asked(), called(), user([image(), tool_result("toolu_1")])]),
        "messages[2]: a 'image' block comes before a tool_result block",
        id="image-before-tool-result",
    ),
    pytest.param(
        lambda: body([asked(), called(), user("Here:"), answered()]),
        "messages[2..3]: a 'text' block comes before a tool_result block",
        id="text-before-tool-result-across-merged-user-messages",
    ),
    pytest.param(
        lambda: body([asked(), called(), answered(), called(), answered()]),
        "messages[3]: tool_use id 'toolu_1' is used more than once in the conversation; "
        "tool_use ids must be unique.",
        id="duplicate-tool-use-ids",
    ),
    pytest.param(
        lambda: body([asked(), assistant([tool_use("toolu_1", name="send_email")]), answered()]),
        "messages[1]: tool_use 'toolu_1' calls tool 'send_email', which is not in the "
        "request's tools.",
        id="undeclared-tool-in-history",
    ),
    pytest.param(
        lambda: {"model": "m", "messages": [asked(), called(), answered()]},
        "messages[1]: tool_use 'toolu_1' calls tool 'get_weather', which is not in the "
        "request's tools.",
        id="tool-use-without-declared-tools",
    ),
    pytest.param(
        lambda: body([assistant("Hello."), asked()]),
        "messages[0] has role 'assistant'; the first message must be 'user'.",
        id="first-message-assistant",
    ),
    pytest.param(
        lambda: body([system("Be terse."), asked()]),
        "messages[0] is a system message; system-role messages are only allowed mid-conversation.",
        id="system-message-first",
    ),
    pytest.param(
        lambda: body([asked(), {"role": "tool", "content": "18C"}]),
        "messages[1] has invalid role 'tool'; allowed roles are 'user', 'assistant' and 'system'.",
        id="invalid-role",
    ),
    pytest.param(
        lambda: body([asked(), assistant("Hi."), system("Be terse.")]),
        "messages[2] is a system message after a 'assistant' message; a mid-conversation "
        "system message must come right after a user message.",
        id="system-after-assistant",
    ),
    pytest.param(
        lambda: body([asked(), system("Be terse."), user("Really?")]),
        "messages[1] is a system message followed by a 'user' message; it must be the last "
        "message or be followed by an assistant message.",
        id="system-followed-by-user",
    ),
    pytest.param(
        lambda: body([asked(), assistant("The weather is")]),
        "messages[1] is an assistant message at the end of the conversation; assistant "
        "prefill is not supported, so the last message must be a user message.",
        id="assistant-prefill",
    ),
    pytest.param(
        lambda: body([asked(), called()]),
        "messages[1] is an assistant message at the end of the conversation",
        id="trailing-tool-use",
    ),
    pytest.param(lambda: body([]), "'messages' is empty; the first", id="no-messages"),
    pytest.param(lambda: body("Weather?"), "'messages' must be a list", id="messages-not-a-list"),
)


@pytest.mark.parametrize(("build_body", "expected_message"), BAD_BODIES)
def test_each_rule_reports_its_violation(
    build_body: Callable[[], dict[str, object]], expected_message: str
) -> None:
    violations = find_protocol_violations(build_body())

    assert len(violations) == 1, violations
    assert violations[0].startswith(expected_message)
