"""Unit tests for ``RunBudgetSettings``.

Contract under test
-------------------
- Every cap defaults to ``None`` (no cap on that dimension).
- ``max_model_calls``, ``max_input_tokens`` and ``max_output_tokens`` must be at least
  1, and ``max_estimated_cost`` greater than 0; values on the boundary are accepted.
- Strict validation rejects a wrong type (a string for a count).
"""

import pytest

from base_harness.config import validate_settings
from base_harness.errors import ConfigurationValidationError
from base_harness.runtime import RunBudgetSettings


def test_every_cap_defaults_to_none() -> None:
    settings = validate_settings({}, RunBudgetSettings, source_description="test")

    assert settings == RunBudgetSettings(
        max_model_calls=None,
        max_input_tokens=None,
        max_output_tokens=None,
        max_estimated_cost=None,
    )


def test_boundary_values_are_accepted() -> None:
    data = {
        "max_model_calls": 1,
        "max_input_tokens": 1,
        "max_output_tokens": 1,
        "max_estimated_cost": 0.01,
    }

    settings = validate_settings(data, RunBudgetSettings, source_description="test")

    assert settings.max_model_calls == 1
    assert settings.max_estimated_cost == 0.01


@pytest.mark.parametrize(
    ("field_name", "value"),
    [
        ("max_model_calls", 0),
        ("max_input_tokens", 0),
        ("max_output_tokens", 0),
        ("max_estimated_cost", 0.0),
        ("max_model_calls", "200"),
    ],
)
def test_out_of_range_or_mistyped_caps_are_rejected(field_name: str, value: object) -> None:
    with pytest.raises(ConfigurationValidationError, match=field_name):
        validate_settings({field_name: value}, RunBudgetSettings, source_description="test")
