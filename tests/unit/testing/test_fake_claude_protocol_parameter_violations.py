"""Unit tests: each request parameter rule rejects its known-bad body with one message.

Contract under test
-------------------
``find_protocol_violations`` reports exactly one readable violation for each body
below, each body breaking exactly one parameter rule: forced ``tool_choice`` (``any``
or ``tool``), removed sampling parameters (``temperature``, ``top_p``, ``top_k``),
thinking other than ``adaptive`` (``enabled``; ``disabled`` and ``between_tools`` are
refused on purpose, stricter than the real API, and the message says so), invalid or
too long custom tool names (no ``type`` or ``type: "custom"``) and duplicate names.

Conversation rules live in ``test_fake_claude_protocol_violations`` and
``test_fake_claude_protocol_content_violations``. Every body is built fresh per test.
"""

from collections.abc import Callable

import pytest

from base_harness.testing.messages_protocol_validation import find_protocol_violations


def weather_tool() -> dict[str, object]:
    return {"name": "get_weather", "input_schema": {"type": "object"}}


def asked() -> dict[str, object]:
    return {"role": "user", "content": "Weather in Paris?"}


def body(messages: object, **extra: object) -> dict[str, object]:
    return {"model": "m", "tools": [weather_tool()], "messages": messages, **extra}


BAD_BODIES = (
    pytest.param(
        lambda: body([asked()], tool_choice={"type": "any"}),
        "tool_choice type 'any' forces tool use; use 'auto' (the harness never forces "
        "tool_choice).",
        id="tool-choice-any",
    ),
    pytest.param(
        lambda: body([asked()], tool_choice={"type": "tool", "name": "get_weather"}),
        "tool_choice type 'tool' forces tool use",
        id="tool-choice-tool",
    ),
    pytest.param(lambda: body([asked()], temperature=0.2), "'temperature' is not", id="temp"),
    pytest.param(lambda: body([asked()], top_p=0.9), "'top_p' is not supported", id="top-p"),
    pytest.param(lambda: body([asked()], top_k=5), "'top_k' is not supported", id="top-k"),
    pytest.param(
        lambda: body([asked()], thinking={"type": "enabled", "budget_tokens": 1024}),
        "thinking type 'enabled' is refused by the fake on purpose (stricter than the API): "
        "the harness only sends {'type': 'adaptive'}; use it or omit 'thinking'.",
        id="thinking-enabled",
    ),
    pytest.param(
        lambda: body([asked()], thinking={"type": "disabled"}),
        "thinking type 'disabled' is refused by the fake on purpose",
        id="thinking-disabled",
    ),
    pytest.param(
        lambda: body([asked()], thinking={"type": "between_tools"}),
        "thinking type 'between_tools' is refused by the fake on purpose (stricter than the API)",
        id="thinking-between-tools",
    ),
    pytest.param(
        lambda: {
            **body([asked()]),
            "tools": [{"type": "custom", "name": "a.b", "input_schema": {}}],
        },
        "tools[0] name 'a.b' is invalid",
        id="invalid-custom-typed-tool-name",
    ),
    pytest.param(
        lambda: {**body([asked()]), "tools": [{"name": "get weather", "input_schema": {}}]},
        "tools[0] name 'get weather' is invalid; it must match ^[a-zA-Z0-9_-]{1,64}$.",
        id="invalid-tool-name",
    ),
    pytest.param(
        lambda: {**body([asked()]), "tools": [{"name": "x" * 65, "input_schema": {}}]},
        "tools[0] name 'xxxxx",
        id="too-long-tool-name",
    ),
    pytest.param(
        lambda: {**body([asked()]), "tools": [weather_tool(), weather_tool()]},
        "tools[1] name 'get_weather' duplicates an earlier tool's name.",
        id="duplicate-tool-names",
    ),
)


@pytest.mark.parametrize(("build_body", "expected_message"), BAD_BODIES)
def test_each_rule_reports_its_violation(
    build_body: Callable[[], dict[str, object]], expected_message: str
) -> None:
    violations = find_protocol_violations(build_body())

    assert len(violations) == 1, violations
    assert violations[0].startswith(expected_message)
