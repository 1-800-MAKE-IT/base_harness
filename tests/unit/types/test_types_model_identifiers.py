"""Unit tests for the provider-neutral model identifier rule in ``base_harness.types``.

Contract under test
-------------------
- ``validate_model_identifier`` returns values that fully match
  ``[a-z0-9]+(-[a-z0-9]+)*`` unchanged (``claude-opus-5-5``,
  ``claude-haiku-4-5-20251001``, ``claude-fable-5-2``).
- Anything else raises ``ConfigurationValidationError``: provider-native ids (Bedrock
  ids such as ``anthropic.claude-…``, ``us.``-prefixed inference profiles, ARNs),
  ``@`` versions, upper case, spaces, underscores, leading, trailing or double hyphens,
  the empty string and a trailing newline. The message states the rule; the hint points
  to the Bedrock provider's ``model_identifier_overrides``; details are empty.
- ``ModelIdentifierField`` applies the same rule inside Pydantic models: the
  ``ValidationError`` keeps the field path and its message carries the rule and the hint.
- The rejected value never appears in any message, hint, rendering or details.
"""

import pytest
from pydantic import BaseModel, ValidationError

from base_harness.errors import ConfigurationValidationError
from base_harness.types import ModelIdentifierField, validate_model_identifier

RULE_TEXT = "groups of lowercase letters and digits joined by single hyphens"
HINT_TEXT = "`model_identifier_overrides`"

VALID_MODEL_IDENTIFIERS = [
    "claude-opus-5-5",
    "claude-haiku-4-5-20251001",
    "claude-fable-5-2",
    "claude",
    "4",
]

INVALID_MODEL_IDENTIFIERS = [
    "anthropic.claude-opus-5-5",
    "us.anthropic.claude-opus-5-5-20261101-v1:0",
    "arn:aws:bedrock:us-east-1:123456789012:inference-profile/us.anthropic.claude-opus-5-5",
    "claude-opus@5",
    "Claude-Opus-5-5",
    "claude opus 5",
    "claude_opus_5",
    "claude-opus-",
    "-claude-opus",
    "claude--opus",
    "",
    "claude-opus-5-5\n",
]


# ---- Plain validation ----


@pytest.mark.parametrize("value", VALID_MODEL_IDENTIFIERS)
def test_valid_model_identifiers_are_returned_unchanged(value: str) -> None:
    assert validate_model_identifier(value) == value


@pytest.mark.parametrize("value", INVALID_MODEL_IDENTIFIERS)
def test_invalid_model_identifiers_raise_with_rule_and_hint(value: str) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        validate_model_identifier(value)

    error = caught.value
    assert error.message.startswith("Invalid model identifier: ")
    assert RULE_TEXT in error.message
    assert error.hint is not None
    assert HINT_TEXT in error.hint
    assert dict(error.details) == {}


def test_rejected_model_identifier_is_never_echoed() -> None:
    secret_like_identifier = "sk-CANARY-Model-91"

    with pytest.raises(ConfigurationValidationError) as caught:
        validate_model_identifier(secret_like_identifier)

    assert "CANARY" not in caught.value.render()
    assert "CANARY" not in repr(caught.value)


# ---- Pydantic field alias ----


class ModelChoice(BaseModel):
    model_identifier: ModelIdentifierField


@pytest.mark.parametrize("value", VALID_MODEL_IDENTIFIERS)
def test_field_accepts_valid_model_identifiers(value: str) -> None:
    assert ModelChoice(model_identifier=value).model_identifier == value


@pytest.mark.parametrize("value", INVALID_MODEL_IDENTIFIERS)
def test_field_rejects_invalid_model_identifiers_with_field_path(value: str) -> None:
    with pytest.raises(ValidationError) as caught:
        ModelChoice(model_identifier=value)

    errors = caught.value.errors()
    assert len(errors) == 1
    assert errors[0]["loc"] == ("model_identifier",)
    assert "Invalid model identifier: " in errors[0]["msg"]
    assert RULE_TEXT in errors[0]["msg"]
    assert HINT_TEXT in errors[0]["msg"]


def test_field_message_never_echoes_the_value() -> None:
    with pytest.raises(ValidationError) as caught:
        ModelChoice(model_identifier="sk-CANARY-Model-91")

    assert "CANARY" not in caught.value.errors()[0]["msg"]
