"""Unit tests for ``base_harness.types.identifiers``.

Contract under test
-------------------
- ``new_thread_id`` and ``new_run_identifier`` return fresh 32-character uuid4 hex strings.
- ``validate_tool_name`` and ``validate_model_identifier`` return a valid value unchanged
  and raise ``ConfigurationError`` for any other; provider-native model ids get a hint.
- ``AgentNameField``, ``ToolNameField`` and ``ModelIdentifierField`` apply the same rules
  in Pydantic models: the ``ValidationError`` keeps the field path, the rule and the hint.
  An agent name stops at 52 characters, so that ``delegate_to_<name>`` is a tool name.
- No message ever holds the rejected value, which may be a secret in the wrong field.
"""

import re
from collections.abc import Callable

import pytest
from pydantic import BaseModel, ValidationError

from base_harness.errors import ConfigurationError
from base_harness.types import (
    AgentNameField,
    ModelIdentifierField,
    ToolNameField,
    new_run_identifier,
    new_thread_id,
    validate_model_identifier,
    validate_tool_name,
)

INVALID_TOOL_NAMES = ["", "1a", "_a", "Analyst", "factChecker", "a-b", "a" * 65, "caf\u00e9", "a\n"]

INVALID_MODEL_IDENTIFIERS = [
    "",
    "us.anthropic.claude-opus-5-5",
    "claude-opus-5-5-v1:0",
    "arn:aws:bedrock:us-east-1:123456789012:inference-profile/claude",
    "claude-opus@5",
    "Claude-Opus-5-5",
    "claude_opus_5",
    "claude-opus-",
    "-claude-opus",
    "claude--opus",
    "claude-opus-5-5\n",
]


class NamedThing(BaseModel):
    agent: AgentNameField
    tool: ToolNameField
    model: ModelIdentifierField


@pytest.mark.parametrize("factory", [new_thread_id, new_run_identifier])
def test_fresh_identifiers_are_unique_uuid_hex(factory: Callable[[], str]) -> None:
    first = factory()

    assert re.fullmatch(r"[0-9a-f]{32}", first) is not None
    assert first != factory()


def test_valid_values_are_returned_unchanged() -> None:
    for tool_name in ["a", "fact_checker_2", "a" + "b" * 63]:
        assert validate_tool_name(tool_name) == tool_name

    for model_identifier in ["claude-opus-5-5", "claude-haiku-4-5-20251001"]:
        assert validate_model_identifier(model_identifier) == model_identifier


@pytest.mark.parametrize("value", INVALID_TOOL_NAMES)
def test_invalid_tool_and_agent_names_raise(value: str) -> None:
    with pytest.raises(ValidationError, match="Invalid agent name"):
        NamedThing(agent=value, tool="calculator", model="claude-opus-5-5")
    with pytest.raises(ConfigurationError, match="Invalid tool name: it must start with"):
        validate_tool_name(value)


@pytest.mark.parametrize("value", INVALID_MODEL_IDENTIFIERS)
def test_invalid_model_identifiers_raise_with_a_hint(value: str) -> None:
    with pytest.raises(ConfigurationError, match="Invalid model identifier: ") as caught:
        validate_model_identifier(value)

    assert "`model_identifier_overrides`" in str(caught.value.hint)


def test_fields_keep_the_path_the_rule_and_the_hint() -> None:
    with pytest.raises(ValidationError) as caught:
        NamedThing(agent="Bad", tool="Bad", model="Bad")

    agent_error, tool_error, model_error = caught.value.errors()
    assert agent_error["loc"] == ("agent",)
    assert agent_error["msg"].endswith("and underscores, 52 characters at most.")
    assert tool_error["loc"] == ("tool",)
    assert tool_error["msg"].endswith("and underscores, 64 characters at most.")
    assert model_error["loc"] == ("model",)
    assert "Invalid model identifier: it must be groups" in model_error["msg"]
    assert "`model_identifier_overrides`" in model_error["msg"]


def test_every_valid_agent_name_fits_the_delegation_tool() -> None:
    longest_name = "a" * 52
    fields = {"tool": f"delegate_to_{longest_name}", "model": "claude-opus-5-5"}

    assert NamedThing(agent=longest_name, **fields).agent == longest_name

    with pytest.raises(ValidationError, match="52 characters at most"):
        NamedThing(agent=longest_name + "a", **fields)


def test_rejected_values_are_never_echoed() -> None:
    secret = "sk-CANARY-91"

    with pytest.raises(ConfigurationError) as from_function:
        validate_model_identifier(secret)
    with pytest.raises(ValidationError) as from_field:
        NamedThing(agent="analyst", tool="calculator", model=secret)

    assert "CANARY" not in from_function.value.render()
    assert "CANARY" not in from_field.value.errors()[0]["msg"]
