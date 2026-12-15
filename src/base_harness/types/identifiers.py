"""Identifier types (``NewType`` over ``str``) and the validation of names and model ids.

Contract
--------
Public names:
- NewTypes over ``str``: ``ThreadId``, ``AgentName``, ``ToolName``,
  ``ToolCallIdentifier``, ``ModelIdentifier``, ``PromptName``, ``SkillName``,
  ``RunIdentifier`` and ``InvocationIdentifier``.
- ``new_thread_id() -> ThreadId``, ``new_run_identifier() -> RunIdentifier`` and
  ``new_invocation_identifier() -> InvocationIdentifier``: fresh random identifiers
  (uuid4 hex, 32 lowercase hex characters).
- ``validate_agent_name(value) -> AgentName`` and ``validate_tool_name(value) ->
  ToolName``: the value must fully match ``[a-z][a-z0-9_]{0,63}`` (a lowercase letter,
  then up to 63 lowercase letters, digits or underscores). That suits Anthropic tool
  names and log keys.
- ``validate_model_identifier(value) -> ModelIdentifier``: the value must fully match
  ``[a-z0-9]+(-[a-z0-9]+)*``, the provider-neutral model id (``claude-opus-5-5``,
  ``claude-haiku-4-5-20251001``). Provider-native ids (Bedrock model ids, inference
  profiles, ARNs) are rejected with a hint: they belong in the Bedrock provider's
  ``model_identifier_overrides``, which maps neutral ids to native ones.
- The ``validate_*`` functions raise ``ConfigurationValidationError`` stating the rule.
- ``AgentNameField``, ``ToolNameField`` and ``ModelIdentifierField``:
  ``Annotated[str, AfterValidator(...)]`` aliases for settings models. They apply the
  same rules but raise ``ValueError`` (rule and hint in the message) inside Pydantic, so
  the failure becomes a ``ValidationError`` that keeps its field path (the config
  loaders then turn it into a ``ConfigurationValidationError``).

Invariants:
- Rules are checked with a full match, so a trailing newline is rejected.
- Error messages, hints and details state the rule, never the rejected value: a value
  may come from the environment and hold a secret (the field path or caller locates it).

This module does NOT validate thread ids or tool call identifiers: they come from
callers or the API and are only wrapped.
"""

import re
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated, NewType

from pydantic import AfterValidator

from base_harness.errors import ConfigurationValidationError

# ---- Identifier types ----

ThreadId = NewType("ThreadId", str)
AgentName = NewType("AgentName", str)
ToolName = NewType("ToolName", str)
ToolCallIdentifier = NewType("ToolCallIdentifier", str)
ModelIdentifier = NewType("ModelIdentifier", str)
PromptName = NewType("PromptName", str)
SkillName = NewType("SkillName", str)
RunIdentifier = NewType("RunIdentifier", str)
InvocationIdentifier = NewType("InvocationIdentifier", str)


# ---- Fresh identifiers ----


def new_thread_id() -> ThreadId:
    """Return a fresh random thread id (uuid4 hex)."""
    return ThreadId(uuid.uuid4().hex)


def new_run_identifier() -> RunIdentifier:
    """Return a fresh random run identifier (uuid4 hex)."""
    return RunIdentifier(uuid.uuid4().hex)


def new_invocation_identifier() -> InvocationIdentifier:
    """Return a fresh random invocation identifier (uuid4 hex)."""
    return InvocationIdentifier(uuid.uuid4().hex)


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


_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")
_NAME_RULE_TEXT = (
    "it must start with a lowercase letter and contain only lowercase letters, digits "
    "and underscores, 64 characters at most"
)

_AGENT_NAME = _IdentifierRule("agent name", _NAME_PATTERN, _NAME_RULE_TEXT)
_TOOL_NAME = _IdentifierRule("tool name", _NAME_PATTERN, _NAME_RULE_TEXT)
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
    """Return ``value`` if it follows ``rule``; raise ``ConfigurationValidationError`` if not."""
    problem = rule.problem(value)

    if problem is not None:
        raise ConfigurationValidationError(problem, hint=rule.hint)

    return value


def validate_agent_name(value: str) -> AgentName:
    """Return ``value`` as an ``AgentName`` if it follows the name rule.

    Raises:
        ConfigurationValidationError: The value breaks the name rule.
    """
    return AgentName(_checked(value, _AGENT_NAME))


def validate_tool_name(value: str) -> ToolName:
    """Return ``value`` as a ``ToolName`` if it follows the name rule.

    Raises:
        ConfigurationValidationError: The value breaks the name rule.
    """
    return ToolName(_checked(value, _TOOL_NAME))


def validate_model_identifier(value: str) -> ModelIdentifier:
    """Return ``value`` as a ``ModelIdentifier`` if it is a provider-neutral model id.

    Raises:
        ConfigurationValidationError: The value breaks the model identifier rule.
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
