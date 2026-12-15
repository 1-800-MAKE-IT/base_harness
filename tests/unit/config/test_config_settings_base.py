"""Unit tests for ``base_harness.config.settings_base``.

Contract under test
-------------------
- ``HarnessSettings`` and ``HarnessDataModel`` subclasses are frozen: assigning a field
  raises ``ValidationError``.
- Unknown keys are rejected (``extra="forbid"``).
- Defaults are validated (``validate_default=True``), so a bad default fails at
  construction instead of slipping through.
- Valid data constructs normally.

Both bases are tested with the same cases through parametrisation.
"""

import pytest
from pydantic import BaseModel, Field, ValidationError

from base_harness.config import HarnessDataModel, HarnessSettings


class ExampleSettings(HarnessSettings):
    name: str
    retries: int = 3


class ExampleData(HarnessDataModel):
    name: str
    retries: int = 3


class BadDefaultSettings(HarnessSettings):
    retries: int = Field(default=-1, ge=0)


class BadDefaultData(HarnessDataModel):
    retries: int = Field(default=-1, ge=0)


MODEL_TYPES: list[type[BaseModel]] = [ExampleSettings, ExampleData]


@pytest.mark.parametrize("model_type", MODEL_TYPES)
def test_valid_data_constructs(model_type: type[BaseModel]) -> None:
    instance = model_type.model_validate({"name": "analyst"})

    assert instance.model_dump() == {"name": "analyst", "retries": 3}


@pytest.mark.parametrize("model_type", MODEL_TYPES)
def test_instances_are_frozen(model_type: type[BaseModel]) -> None:
    instance = model_type.model_validate({"name": "analyst"})

    with pytest.raises(ValidationError, match="frozen"):
        instance.name = "other"  # type: ignore[attr-defined]  # proving immutability


@pytest.mark.parametrize("model_type", MODEL_TYPES)
def test_unknown_keys_are_rejected(model_type: type[BaseModel]) -> None:
    with pytest.raises(ValidationError) as caught:
        model_type.model_validate({"name": "analyst", "nmae": "typo"})

    assert caught.value.errors()[0]["type"] == "extra_forbidden"
    assert caught.value.errors()[0]["loc"] == ("nmae",)


@pytest.mark.parametrize("model_type", [BadDefaultSettings, BadDefaultData])
def test_defaults_are_validated(model_type: type[BaseModel]) -> None:
    with pytest.raises(ValidationError) as caught:
        model_type.model_validate({})

    assert caught.value.errors()[0]["loc"] == ("retries",)
