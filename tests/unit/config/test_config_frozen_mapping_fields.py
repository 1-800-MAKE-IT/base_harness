"""Unit tests for ``FrozenMapping[K, V]`` as a field type in frozen settings models.

Contract under test
-------------------
- Validation accepts any ``Mapping`` (dict, ``MappingProxyType``, ``ImmutableMapping``)
  and JSON objects, validates keys and values, and stores ``ImmutableMapping`` values,
  nested ``FrozenMapping`` values included. Strict models accept any ``Mapping`` too
  (for example another model's field value) while values stay strictly checked.
- Invalid values and non-mapping inputs fail with field paths.
- ``model_dump`` and ``model_dump_json`` give plain dicts and JSON objects, nested
  values included; a JSON dump validates back to an equal model.
- Frozen models holding such fields are hashable, deep-copyable and picklable.
- An ``ImmutableMapping()`` default is validated and frozen.
- The JSON schema is a plain object schema without ``$defs`` entries for the mapping.

Building ``Pipeline(stages={...})`` with dict literals also proves that mypy --strict
accepts the field type.
"""

import copy
import pickle
import warnings
from types import MappingProxyType

import pytest
from pydantic import ConfigDict, ValidationError

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping


class Stage(HarnessSettings):
    retries: int


class Pipeline(HarnessSettings):
    limits: FrozenMapping[str, int]
    nested: FrozenMapping[str, FrozenMapping[str, int]] = ImmutableMapping()
    stages: FrozenMapping[str, Stage] = ImmutableMapping()


def build_pipeline() -> Pipeline:
    return Pipeline(
        limits={"calls": 3},
        nested={"outer": {"inner": 1}},
        stages={"first": Stage(retries=2)},
    )


# ---- Validation ----


@pytest.mark.parametrize(
    "limits",
    [{"calls": 3}, MappingProxyType({"calls": 3}), ImmutableMapping({"calls": 3}), {"calls": "3"}],
)
def test_accepts_any_mapping_and_stores_immutable_mapping(limits: object) -> None:
    pipeline = Pipeline.model_validate({"limits": limits})

    assert type(pipeline.limits) is ImmutableMapping
    assert pipeline.limits == {"calls": 3}


def test_nested_values_are_immutable_mappings() -> None:
    pipeline = build_pipeline()

    assert type(pipeline.nested) is ImmutableMapping
    assert type(pipeline.nested["outer"]) is ImmutableMapping
    assert pipeline.stages["first"] == Stage(retries=2)


def test_default_is_validated_and_frozen() -> None:
    pipeline = Pipeline(limits={})

    assert type(pipeline.nested) is ImmutableMapping
    assert pipeline.nested == {}


def test_invalid_value_fails_with_field_path() -> None:
    with pytest.raises(ValidationError) as caught:
        Pipeline.model_validate({"limits": {"calls": "many"}, "nested": {"outer": {"x": "y"}}})

    locations = [error["loc"] for error in caught.value.errors()]
    assert locations == [("limits", "calls"), ("nested", "outer", "x")]


def test_non_mapping_input_is_rejected() -> None:
    with pytest.raises(ValidationError) as caught:
        Pipeline.model_validate({"limits": [("calls", 3)]})

    assert caught.value.errors()[0]["loc"] == ("limits",)


class StrictLimits(HarnessSettings):
    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    limits: FrozenMapping[str, int]


@pytest.mark.parametrize("limits", [ImmutableMapping({"calls": 3}), MappingProxyType({"calls": 3})])
def test_strict_models_accept_any_mapping(limits: object) -> None:
    strict = StrictLimits.model_validate({"limits": limits})

    assert strict.limits == {"calls": 3}
    assert type(strict.limits) is ImmutableMapping
    assert StrictLimits(limits=strict.limits) == strict


def test_strict_models_still_check_values_strictly() -> None:
    with pytest.raises(ValidationError) as caught:
        StrictLimits.model_validate({"limits": ImmutableMapping({"calls": "3"})})

    assert caught.value.errors()[0]["loc"] == ("limits", "calls")


def test_field_values_cannot_be_mutated() -> None:
    pipeline = build_pipeline()

    with pytest.raises(TypeError):
        pipeline.limits["calls"] = 4  # type: ignore[index]  # proving immutability


# ---- Serialisation ----


def test_model_dump_gives_plain_dicts() -> None:
    dumped = build_pipeline().model_dump()

    assert dumped == {
        "limits": {"calls": 3},
        "nested": {"outer": {"inner": 1}},
        "stages": {"first": {"retries": 2}},
    }
    assert type(dumped["limits"]) is dict
    assert type(dumped["nested"]["outer"]) is dict


def test_model_dump_json_round_trip() -> None:
    pipeline = build_pipeline()

    json_text = pipeline.model_dump_json()

    assert json_text == (
        '{"limits":{"calls":3},"nested":{"outer":{"inner":1}},"stages":{"first":{"retries":2}}}'
    )
    assert Pipeline.model_validate_json(json_text) == pipeline


def test_json_schema_is_a_plain_object_schema_with_defaults() -> None:
    # Any warning (for example an unserialisable default being dropped) fails the test.
    with warnings.catch_warnings():
        warnings.simplefilter("error")
        schema = Pipeline.model_json_schema()

    assert schema["properties"]["limits"] == {
        "additionalProperties": {"type": "integer"},
        "title": "Limits",
        "type": "object",
    }
    assert schema["properties"]["nested"]["default"] == {}
    assert set(schema["$defs"]) == {"Stage"}


# ---- Hashing, copying and pickling ----


def test_frozen_models_with_mappings_are_hashable() -> None:
    assert hash(build_pipeline()) == hash(build_pipeline())


def test_models_survive_deepcopy_and_pickle() -> None:
    pipeline = build_pipeline()

    copied = copy.deepcopy(pipeline)
    restored = pickle.loads(pickle.dumps(pipeline))

    assert copied == pipeline
    assert restored == pipeline
    assert type(restored.nested["outer"]) is ImmutableMapping
