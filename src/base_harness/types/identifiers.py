"""Identifier types (``NewType`` over ``str``) and the validation of names and model ids.

Contract
--------
Public names:
- NewTypes over ``str``: ``ThreadId``, ``AgentName``, ``ToolName``,
  ``ToolCallIdentifier``, ``ModelIdentifier``, ``PromptName``, ``SkillName``
  and ``RunIdentifier``.
- ``new_thread_id() -> ThreadId`` and ``new_run_identifier() -> RunIdentifier``: fresh
  random identifiers (uuid4 hex, 32 lowercase hex characters).
- ``validate_tool_name(value) -> ToolName``: the value must fully match
  ``[a-z][a-z0-9_]{0,63}`` (a lowercase letter, then up to 63 lowercase letters, digits
  or underscores). That suits Anthropic tool names and log keys.
- ``validate_model_identifier(value) -> ModelIdentifier``: the value must fully match
  ``[a-z0-9]+(-[a-z0-9]+)*``, the provider-neutral model id (``claude-opus-5-5``,
  ``claude-haiku-4-5-20251001``). Provider-native ids (Bedrock model ids, inference
  profiles, ARNs) are rejected with a hint: they belong in the Bedrock provider's
  ``model_identifier_overrides``, which maps neutral ids to native ones.
- The ``validate_*`` functions raise ``ConfigurationError`` stating the rule.
- ``AgentNameField`` (the tool-name rule, but 52 characters at most, so that
  ``delegate_to_<agent name>`` is a valid tool name), ``ToolNameField`` and
  ``ModelIdentifierField``:
  ``Annotated[str, AfterValidator(...)]`` aliases for settings models. They apply the
  same rules but raise ``ValueError`` (rule and hint in the message) inside Pydantic, so
  the failure becomes a ``ValidationError`` that keeps its field path; the
  ``ValidationError`` propagates raw (L3).

Invariants:
- Rules are checked with a full match, so a trailing newline is rejected.
- Error messages, hints and details state the rule, never the rejected value: a value
  may be a secret pasted into the wrong field (the field path or caller locates it).

This module does NOT validate thread ids or tool call identifiers: they come from
callers or the API and are only wrapped.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, NewType

from pydantic import AfterValidator

from base_harness.errors import ConfigurationError

# ---- Identifier types ----

ThreadId = NewType("ThreadId", str)
AgentName = NewType("AgentName", str)
ToolName = NewType("ToolName", str)
ToolCallIdentifier = NewType("ToolCallIdentifier", str)
ModelIdentifier = NewType("ModelIdentifier", str)
PromptName = NewType("PromptName", str)
SkillName = NewType("SkillName", str)
RunIdentifier = NewType("RunIdentifier", str)


# ---- Fresh identifiers ----


def new_thread_id() -> ThreadId:
    """Return a fresh random thread id (uuid4 hex)."""
    return ThreadId(uuid.uuid4().hex)


def new_run_identifier() -> RunIdentifier:
    """Return a fresh random run identifier (uuid4 hex)."""
    return RunIdentifier(uuid.uuid4().hex)


# ---- Rules ----


@dataclass(frozen=True, slots=True)
class _IdentifierRule:
    """One identifier rule: what it is called, its pattern, its wording and a fix hint."""

    kind: str
    pattern: re.Pattern[str]
    rule_text: str
    hint: str | None = None

    def problem(self, value: str) -> str | None:
        """Describe the broken rule (never the value), or return ``None`` when valid."""
        if self.pattern.fullmatch(value) is not None:
            return None

        return f"Invalid {self.kind}: {self.rule_text}."


def _name_rule(kind: str, maximum_length: int) -> _IdentifierRule:
    """The snake_case rule that agent and tool names share, apart from their length."""
    return _IdentifierRule(
        kind,
        re.compile(rf"[a-z][a-z0-9_]{{0,{maximum_length - 1}}}"),
        "it must start with a lowercase letter and contain only lowercase letters, digits "
        f"and underscores, {maximum_length} characters at most",
    )


# An agent's name must fit after "delegate_to_" in the tool that a supervisor calls it with.
_AGENT_NAME = _name_rule("agent name", 52)
_TOOL_NAME = _name_rule("tool name", 64)
_MODEL_IDENTIFIER = _IdentifierRule(
    "model identifier",
    re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*"),
    "it must be groups of lowercase letters and digits joined by single hyphens, the "
    "provider-neutral model id (for example claude-opus-5-5)",
    hint=(
        "Provider-native ids (Bedrock model ids, inference profiles, ARNs) belong in the "
        "Bedrock provider's `model_identifier_overrides`, keyed by the neutral id."
    ),
)


# ---- Validation for plain callers ----


def _checked(value: str, rule: _IdentifierRule) -> str:
    """Return ``value`` if it follows ``rule``; raise ``ConfigurationError`` if not."""
    problem = rule.problem(value)

    if problem is not None:
        raise ConfigurationError(problem, hint=rule.hint)

    return value


def validate_tool_name(value: str) -> ToolName:
    """Return ``value`` as a ``ToolName`` if it follows the name rule.

    Raises:
        ConfigurationError: The value breaks the name rule.
    """
    return ToolName(_checked(value, _TOOL_NAME))


def validate_model_identifier(value: str) -> ModelIdentifier:
    """Return ``value`` as a ``ModelIdentifier`` if it is a provider-neutral model id.

    Raises:
        ConfigurationError: The value breaks the model identifier rule.
    """
    return ModelIdentifier(_checked(value, _MODEL_IDENTIFIER))


# ---- Validation inside Pydantic models ----


def _field_check(rule: _IdentifierRule) -> Callable[[str], str]:
    """Build a Pydantic after-validator that raises ``ValueError``, so the field path is kept."""

    def check(value: str) -> str:
        problem = rule.problem(value)

        if problem is not None:
            raise ValueError(problem if rule.hint is None else f"{problem} {rule.hint}")

        return value

    return check


AgentNameField = Annotated[str, AfterValidator(_field_check(_AGENT_NAME))]
ToolNameField = Annotated[str, AfterValidator(_field_check(_TOOL_NAME))]
ModelIdentifierField = Annotated[str, AfterValidator(_field_check(_MODEL_IDENTIFIER))]
