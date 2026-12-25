"""Unit tests for ``request_validation``: the request rules the fake server enforces.

Contract under test
-------------------
``request_violations(body)`` returns ``()`` for a valid request (declared tools, a tool
call in the history, ``tool_choice`` auto, adaptive thinking, three cache markers), and
exactly one sentence for a request that breaks exactly one rule:
1. ``max_tokens`` is not positive, or ``model`` is empty or missing;
2. the history calls a tool that is not declared, or a declared name is malformed;
3. ``tool_choice`` forces a tool;
4. five ``cache_control`` markers (top-level, two system blocks, a tool, a message
   block);
5. a sampling parameter is present, or ``thinking`` is not adaptive.

These tests are pure: no server, no HTTP.
"""

import pytest

from base_harness.testing import ClaudeSurface
from base_harness.testing.request_validation import request_violations

EPHEMERAL = {"type": "ephemeral"}
WEATHER_TOOL = {
    "name": "get_weather",
    "input_schema": {"type": "object"},
    "cache_control": EPHEMERAL,
}

VALID_BODY: dict[str, object] = {
    "model": "claude-opus-5-5",
    "max_tokens": 1024,
    "system": [{"type": "text", "text": "Be brief.", "cache_control": EPHEMERAL}],
    "tools": [WEATHER_TOOL],
    "tool_choice": {"type": "auto"},
    "thinking": {"type": "adaptive"},
    "messages": [
        {"role": "user", "content": "Weather in Paris?"},
        {
            "role": "assistant",
            "content": [
                {"type": "tool_use", "id": "toolu_1", "name": "get_weather", "input": {}},
            ],
        },
        {
            "role": "user",
            "content": [
                {
                    "type": "tool_result",
                    "tool_use_id": "toolu_1",
                    "content": "Sunny",
                    "cache_control": EPHEMERAL,
                },
            ],
        },
    ],
}

TWO_MARKED_SYSTEM_BLOCKS = [
    {"type": "text", "text": "Be brief.", "cache_control": EPHEMERAL},
    {"type": "text", "text": "Be kind.", "cache_control": EPHEMERAL},
]

CASES = [
    pytest.param(VALID_BODY, (), id="valid"),
    pytest.param({**VALID_BODY, "max_tokens": 0}, ("max_tokens",), id="rule-1-max-tokens"),
    pytest.param({**VALID_BODY, "model": ""}, ("model",), id="rule-1-empty-model"),
    pytest.param({**VALID_BODY, "model": None}, ("model",), id="rule-1-missing-model"),
    pytest.param(
        {**VALID_BODY, "tools": [WEATHER_TOOL, {"name": "get time"}]},
        ("'get time'",),
        id="rule-2-malformed-name",
    ),
    pytest.param(
        {**VALID_BODY, "tools": [{**WEATHER_TOOL, "name": "get_time"}]},
        ("'get_weather'",),
        id="rule-2-undeclared-tool",
    ),
    pytest.param(
        {**VALID_BODY, "tool_choice": {"type": "tool", "name": "get_weather"}},
        ("forces",),
        id="rule-3-forced-tool-choice",
    ),
    pytest.param(
        {**VALID_BODY, "cache_control": EPHEMERAL, "system": TWO_MARKED_SYSTEM_BLOCKS},
        ("5 cache_control markers",),
        id="rule-4-five-cache-markers",
    ),
    pytest.param({**VALID_BODY, "temperature": 0.5}, ("temperature",), id="rule-5-temperature"),
    pytest.param({**VALID_BODY, "top_p": 0.5, "top_k": 5}, ("top_p, top_k",), id="rule-5-top"),
    pytest.param(
        {**VALID_BODY, "thinking": {"type": "disabled"}}, ("adaptive",), id="rule-5-thinking"
    ),
]


@pytest.mark.parametrize(("body", "expected_fragments"), CASES)
def test_each_rule_is_reported_once(
    body: dict[str, object], expected_fragments: tuple[str, ...]
) -> None:
    violations = request_violations(body, surface=ClaudeSurface.ANTHROPIC)

    assert len(violations) == len(expected_fragments), violations
    for fragment, sentence in zip(expected_fragments, violations, strict=True):
        assert fragment in sentence


def test_only_bedrock_runtime_rejects_automatic_caching() -> None:
    body = {**VALID_BODY, "cache_control": EPHEMERAL}

    violations = {surface: request_violations(body, surface=surface) for surface in ClaudeSurface}

    assert violations[ClaudeSurface.ANTHROPIC] == ()
    assert violations[ClaudeSurface.BEDROCK_MANTLE] == ()
    assert "top-level cache_control" in violations[ClaudeSurface.BEDROCK_RUNTIME][0]
