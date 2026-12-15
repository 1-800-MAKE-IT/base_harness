"""Unit tests for ``base_harness.config.settings_base``.

Contract under test
-------------------
- ``HarnessSettings`` and ``HarnessDataModel`` subclasses are strict when built in code:
  exact types construct; a string for an int, a string for an enum and a list for a
  tuple are rejected (no coercion).
- Instances are frozen: assigning a field raises ``ValidationError``.
- Unknown keys are rejected (``extra="forbid"``).
- A missing value takes the default declared on the field; a default written in the
  wrong type fails as soon as the model is used (``validate_default=True``).

Both bases are tested with the same cases through parametrisation.
"""

import pytest
from pydantic import BaseModel, Field, ValidationError

from base_harness.config import HarnessDataModel, HarnessSettings
from base_harness.types import EffortLevel


class ExampleSettings(HarnessSettings):
    name: str
    retries: int = Field(default=3, description="Retries after the first attempt.")
    effort: EffortLevel = Field(default=EffortLevel.LOW, description="Model effort.")
    tools: tuple[str, ...] = Field(default=(), description="Tool names; none by default.")


class ExampleData(HarnessDataModel):
    name: str
    retries: int = Field(default=3, description="Retries after the first attempt.")
    effort: EffortLevel = Field(default=EffortLevel.LOW, description="Model effort.")
    tools: tuple[str, ...] = Field(default=(), description="Tool names; none by default.")


class WrongDefaultSettings(HarnessSettings):
    retries: int = Field(default="3", description="Wrong type.")  # type: ignore[assignment]


class WrongDefaultData(HarnessDataModel):
    retries: int = Field(default="3", description="Wrong type.")  # type: ignore[assignment]


MODEL_TYPES: list[type[BaseModel]] = [ExampleSettings, ExampleData]


@pytest.mark.parametrize("model_type", MODEL_TYPES)
def test_exact_types_construct_and_defaults_apply(model_type: type[BaseModel]) -> None:
    instance = model_type.model_validate({"name": "analyst", "effort": EffortLevel.HIGH})

    assert instance.model_dump() == {
        "name": "analyst",
        "retries": 3,
        "effort": EffortLevel.HIGH,
        "tools": (),
    }


@pytest.mark.parametrize("model_type", MODEL_TYPES)
@pytest.mark.parametrize(
    ("field_name", "loose_value"), [("retries", "3"), ("effort", "high"), ("tools", ["a"])]
)
def test_loose_types_are_rejected(
    model_type: type[BaseModel], field_name: str, loose_value: object
) -> None:
    with pytest.raises(ValidationError) as caught:
        model_type.model_validate({"name": "analyst", field_name: loose_value})

    assert caught.value.errors()[0]["loc"][0] == field_name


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


@pytest.mark.parametrize("model_type", [WrongDefaultSettings, WrongDefaultData])
def test_defaults_in_the_wrong_type_fail(model_type: type[BaseModel]) -> None:
    with pytest.raises(ValidationError) as caught:
        model_type.model_validate({})

    assert caught.value.errors()[0]["loc"] == ("retries",)
