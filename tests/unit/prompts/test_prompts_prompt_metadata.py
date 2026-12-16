"""Unit tests for ``PromptMetadata``, the strict frontmatter model.

Contract under test
-------------------
- Valid frontmatter data validates through ``config.validate_settings``: ``inputs``
  becomes a tuple and defaults to ``()``.
- One failing input per validator rule, each a ``ConfigurationValidationError`` naming
  the field path: the prompt name pattern, a blank description, a missing required key,
  an unknown key, ``inputs`` that is not a list (no coercion), an input that is not an
  identifier, an input Jinja binds itself, and an input declared twice.
- ``is_valid_prompt_name`` applies the same name rule as a plain check.

Pure validation: no files, no Jinja rendering.
"""

import pytest

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.prompts import PromptMetadata, is_valid_prompt_name


def test_valid_frontmatter_data_validates_with_tuple_inputs_and_default() -> None:
    declared = validate_settings(
        {"name": "react_agent", "description": "System prompt.", "inputs": ["agent_name"]},
        PromptMetadata,
        source_description="test",
    )
    bare = validate_settings(
        {"name": "plain", "description": "No inputs."}, PromptMetadata, source_description="t"
    )

    assert declared.inputs == ("agent_name",)
    assert bare.inputs == ()


@pytest.mark.parametrize(
    ("data", "field_path"),
    [
        ({"name": "Bad-Name", "description": "d"}, "name"),
        ({"name": "ok", "description": "   "}, "description"),
        ({"name": "ok"}, "description"),
        ({"name": "ok", "description": "d", "version": "1"}, "version"),
        ({"name": "ok", "description": "d", "inputs": "agent_name"}, "inputs"),
        ({"name": "ok", "description": "d", "inputs": ["agent-name"]}, "inputs"),
        ({"name": "ok", "description": "d", "inputs": ["loop"]}, "inputs"),
        ({"name": "ok", "description": "d", "inputs": ["task", "task"]}, "inputs"),
    ],
    ids=[
        "name-pattern",
        "blank-description",
        "missing-description",
        "unknown-key",
        "inputs-not-a-list",
        "input-not-identifier",
        "input-bound-by-jinja",
        "input-repeated",
    ],
)
def test_each_rule_rejects_its_failing_input(data: dict[str, object], field_path: str) -> None:
    with pytest.raises(ConfigurationValidationError) as raised:
        validate_settings(data, PromptMetadata, source_description="frontmatter")

    assert f"- {field_path}" in raised.value.message


@pytest.mark.parametrize(
    ("value", "expected"),
    [("react_agent_system", True), ("a" * 64, True), ("a" * 65, False), ("../x", False)],
)
def test_is_valid_prompt_name_applies_the_name_rule(value: str, expected: bool) -> None:
    assert is_valid_prompt_name(value) is expected
