"""Unit tests for ``base_harness.types.identifiers``.

Contract under test
-------------------
- ``new_thread_id``, ``new_run_identifier`` and ``new_invocation_identifier`` return
  fresh 32-character uuid4 hex strings (all re-exported from ``base_harness.types``).
- ``validate_agent_name`` and ``validate_tool_name`` accept names that fully match
  ``[a-z][a-z0-9_]{0,63}`` and raise ``ConfigurationValidationError`` for anything else,
  stating the rule but never the value (neither in the message nor in the details).
- ``AgentNameField`` and ``ToolNameField`` apply the same rule inside Pydantic models and
  fail with a ``ValidationError`` that keeps the field path and does not echo the value.

Every validator gets failing inputs: empty, leading digit or underscore, upper case,
punctuation, spaces, too long, non-ASCII letters and a trailing newline.
"""

import re
from collections.abc import Callable

import pytest
from pydantic import BaseModel, ValidationError

from base_harness.errors import ConfigurationValidationError
from base_harness.types import (
    AgentNameField,
    InvocationIdentifier,
    ToolNameField,
    new_invocation_identifier,
    new_run_identifier,
    new_thread_id,
    validate_agent_name,
    validate_tool_name,
)

NAME_RULE_TEXT = "must start with a lowercase letter"

VALID_NAMES = ["a", "analyst", "fact_checker_2", "a" + "b" * 63, "x_"]

INVALID_NAMES = [
    "",
    "1analyst",
    "_analyst",
    "Analyst",
    "fact-checker",
    "fact checker",
    "a" * 65,
    "caf\N{LATIN SMALL LETTER E WITH ACUTE}",
    "analyst\n",
]


# ---- Fresh identifiers ----


@pytest.mark.parametrize("factory", [new_thread_id, new_run_identifier, new_invocation_identifier])
def test_fresh_identifiers_are_unique_uuid_hex(factory: Callable[[], str]) -> None:
    first = factory()
    second = factory()

    assert isinstance(first, str)
    assert re.fullmatch(r"[0-9a-f]{32}", first) is not None
    assert first != second


def test_invocation_identifier_is_a_str_new_type() -> None:
    identifier: InvocationIdentifier = new_invocation_identifier()

    assert InvocationIdentifier("abc") == "abc"
    assert type(identifier) is str


# ---- Plain validation ----


@pytest.mark.parametrize("value", VALID_NAMES)
def test_valid_names_are_returned_unchanged(value: str) -> None:
    assert validate_agent_name(value) == value
    assert validate_tool_name(value) == value


@pytest.mark.parametrize("value", INVALID_NAMES)
def test_invalid_agent_names_raise(value: str) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        validate_agent_name(value)

    assert caught.value.message.startswith("Invalid agent name: ")
    assert NAME_RULE_TEXT in caught.value.message
    assert dict(caught.value.details) == {}


@pytest.mark.parametrize("value", INVALID_NAMES)
def test_invalid_tool_names_raise(value: str) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        validate_tool_name(value)

    assert caught.value.message.startswith("Invalid tool name: ")
    assert NAME_RULE_TEXT in caught.value.message
    assert dict(caught.value.details) == {}


def test_rejected_name_is_never_echoed() -> None:
    secret_like_name = "sk-CANARY-Name-91"

    with pytest.raises(ConfigurationValidationError) as caught:
        validate_tool_name(secret_like_name)

    assert secret_like_name not in caught.value.render()
    assert secret_like_name not in repr(caught.value)


# ---- Pydantic field aliases ----


class NamedThing(BaseModel):
    agent: AgentNameField
    tool: ToolNameField


def test_field_aliases_accept_valid_names() -> None:
    thing = NamedThing(agent="analyst", tool="calculator")

    assert thing.agent == "analyst"
    assert thing.tool == "calculator"


def test_agent_name_field_rejects_invalid_name_with_field_path() -> None:
    with pytest.raises(ValidationError) as caught:
        NamedThing(agent="Bad-Agent", tool="calculator")

    errors = caught.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("agent",)
    assert "Invalid agent name: " in errors[0]["msg"]
    assert "Bad-Agent" not in errors[0]["msg"]


def test_tool_name_field_rejects_invalid_name_with_field_path() -> None:
    with pytest.raises(ValidationError) as caught:
        NamedThing(agent="analyst", tool="calculator\n")

    errors = caught.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("tool",)
    assert "Invalid tool name" in errors[0]["msg"]
