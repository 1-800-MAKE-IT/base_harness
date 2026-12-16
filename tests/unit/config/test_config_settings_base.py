"""Unit tests for ``base_harness.config.settings_base``.

Contract under test
-------------------
- ``HarnessSettings`` and ``HarnessDataModel`` subclasses are strict when built in code:
  exact types construct; a string for an int, a string for an enum and a list for a
  tuple are rejected (no coercion).
- Instances are frozen: assigning a field raises ``ValidationError``.
- Unknown keys are rejected (``extra="forbid"``).
- A missing value takes the default declared on the field.
- Each default is checked once, when the class is complete: one of the wrong type
  (``"3"`` for an int) or not in its stored form (a raw ``{}`` for a ``FrozenMapping``,
  with its own reason; ``1`` for a float) raises ``ConfigurationValidationError``
  naming the class and the field. A model with
  forward references is checked when it is rebuilt.

Both bases are tested with the same cases through parametrisation.
"""

import pytest
from pydantic import BaseModel, Field, ValidationError

from base_harness.config import FrozenMapping, HarnessDataModel, HarnessSettings
from base_harness.errors import ConfigurationValidationError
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


# ---- Default checks ----


def build_model_class(base_type: type[BaseModel], annotation: object, default: object) -> type:
    """Create ``WrongDefault(base_type)`` with one ``retries`` field and the given default."""
    namespace = {
        "__module__": __name__,
        "__annotations__": {"retries": annotation},
        "retries": Field(default=default, description="Under test."),
    }
    return type("WrongDefault", (base_type,), namespace)


@pytest.mark.parametrize(
    ("base_type", "annotation", "default", "reason"),
    [
        (HarnessSettings, int, "3", "Input should be a valid integer"),
        (HarnessDataModel, FrozenMapping[str, int], {}, "A mapping default must be an"),
        (HarnessSettings, float, 1, "The default is not written as"),
    ],
)
def test_a_bad_default_fails_when_the_class_is_created(
    base_type: type[BaseModel], annotation: object, default: object, reason: str
) -> None:
    with pytest.raises(ConfigurationValidationError) as caught:
        build_model_class(base_type, annotation, default)

    first_line, problem_line = caught.value.message.splitlines()
    assert first_line == f"Configuration in the defaults of {__name__}.WrongDefault is invalid:"
    assert problem_line.startswith(f"- retries: {reason}")


def test_a_model_with_forward_references_is_checked_when_rebuilt() -> None:
    deferred = build_model_class(HarnessSettings, "LaterChild | None", "3")

    class LaterChild(HarnessSettings):
        size: int = Field(default=1, description="Under test.")

    assert deferred.__pydantic_complete__ is False  # type: ignore[attr-defined]
    with pytest.raises(ConfigurationValidationError, match="- retries: Input should be"):
        deferred.model_rebuild()  # type: ignore[attr-defined]
