"""The frontmatter of a prompt template, as a strict settings model.

Contract
--------
Public names:
- ``PromptNameField``: ``Annotated[PromptName, AfterValidator(...)]``, the field type of
  every prompt name in a settings or data model (frontmatter ``name``, manifest keys).
  The value must fully match ``[a-z][a-z0-9_]{0,63}``.
- ``is_valid_prompt_name(value) -> bool``: the same rule as a plain check, for code that
  looks prompts up by name (a name that breaks it cannot exist).
- ``JINJA_BOUND_NAMES``: the names Jinja binds itself (``self``, ``loop``, ``super``,
  ``caller``, ``varargs``, ``kwargs``, ``true``, ``false``, ``none``, ``range``,
  ``namespace``); no declared input may use one.
- ``PromptMetadata(HarnessSettings)``: the frontmatter of a template.
  - ``name: PromptName``: required; a root prompt's name equals its file stem
    (``root_prompts.py`` enforces that).
  - ``description: str``: required, not empty or blank.
  - ``inputs: tuple[str, ...]``: the variables a render must supply, default ``()``.
    Each input is an ASCII identifier (``[A-Za-z_][A-Za-z0-9_]*``), appears once and is
    not a Jinja-bound name.

Rules:
- Validators raise ``ValueError`` only (never a ``HarnessError``) and state the rule,
  never the value. Frontmatter reaches this model through ``config.validate_settings``
  (strict JSON mode), whose ``ConfigurationError`` ``template_text.split_frontmatter``
  re-raises as ``PromptFormatError``.

This module does NOT parse frontmatter text or read files.
"""

import re
from typing import Annotated

from pydantic import AfterValidator, Field, field_validator

from base_harness.config import HarnessSettings
from base_harness.types import PromptName

# ---- Prompt names ----

_PROMPT_NAME_PATTERN = re.compile(r"[a-z][a-z0-9_]{0,63}")


def is_valid_prompt_name(value: str) -> bool:
    """Return True when ``value`` follows the prompt name rule."""
    return _PROMPT_NAME_PATTERN.fullmatch(value) is not None


def _check_prompt_name(value: PromptName) -> PromptName:
    """Return ``value`` when it follows the prompt name rule; raise ``ValueError`` if not."""
    if not is_valid_prompt_name(value):
        raise ValueError(
            "a prompt name must start with a lowercase letter and contain only lowercase "
            "letters, digits and underscores, 64 characters at most"
        )

    return value


PromptNameField = Annotated[PromptName, AfterValidator(_check_prompt_name)]


# ---- Inputs ----

_INPUT_NAME_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")

JINJA_BOUND_NAMES = frozenset(
    {
        "self",
        "loop",
        "super",
        "caller",
        "varargs",
        "kwargs",
        "true",
        "false",
        "none",
        "range",
        "namespace",
    }
)


# ---- Frontmatter model ----


class PromptMetadata(HarnessSettings):
    """The frontmatter of a prompt template: its name, description and declared inputs."""

    name: PromptNameField = Field(description="The prompt name; a root prompt's file stem.")
    description: str = Field(description="What the prompt is for; not empty.")
    inputs: tuple[str, ...] = Field(
        default=(),
        description="The variables every render must supply; empty means none.",
    )

    @field_validator("description")
    @classmethod
    def _description_is_not_blank(cls, value: str) -> str:
        if value.strip() == "":
            raise ValueError("the description must not be empty or blank")

        return value

    @field_validator("inputs")
    @classmethod
    def _inputs_are_unique_free_identifiers(cls, value: tuple[str, ...]) -> tuple[str, ...]:
        for input_name in value:
            if _INPUT_NAME_PATTERN.fullmatch(input_name) is None:
                raise ValueError(
                    "every input must be an identifier: a letter or underscore, then "
                    "letters, digits or underscores"
                )

            if input_name in JINJA_BOUND_NAMES:
                raise ValueError(
                    "an input must not use a name Jinja binds itself: "
                    + ", ".join(sorted(JINJA_BOUND_NAMES))
                )

        if len(set(value)) != len(value):
            raise ValueError("every input must be declared once")

        return value
