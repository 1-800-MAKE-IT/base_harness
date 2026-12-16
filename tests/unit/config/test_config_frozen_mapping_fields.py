"""Unit tests for ``FrozenMapping[K, V]`` as a field type in frozen settings models.

Contract under test
-------------------
- Validation accepts a JSON object, and in code a ``dict`` or an ``ImmutableMapping``
  (its own stored form, items validated again); it stores ``ImmutableMapping`` values,
  nested ``FrozenMapping`` values included.
- Any other mapping (``MappingProxyType``), a loosely typed value (also inside an
  ``ImmutableMapping``) and a non-mapping input fail with field paths.
- ``model_dump`` and ``model_dump_json`` give plain dicts and JSON objects, nested
  values included; a JSON dump validates back to an equal model.
- Frozen models holding such fields are hashable and survive ``copy.deepcopy``,
  ``model_copy(deep=True)`` and pickling.
- A declared ``ImmutableMapping()`` default is the frozen empty mapping in both
  validation modes.
- The JSON schema is a plain object schema without ``$defs`` entries for the mapping.

Building ``Pipeline(stages={...})`` with dict literals also proves that mypy --strict
accepts the field type.
"""

import copy
import pickle
import warnings
from types import MappingProxyType

import pytest
from pydantic import Field, ValidationError

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping


class Stage(HarnessSettings):
    retries: int


class Pipeline(HarnessSettings):
    limits: FrozenMapping[str, int]
    nested: FrozenMapping[str, FrozenMapping[str, int]] = Field(
        default=ImmutableMapping(), description="Nested limits; none by default."
    )
    stages: FrozenMapping[str, Stage] = Field(
        default=ImmutableMapping(), description="Stages by name; none by default."
    )


def build_pipeline() -> Pipeline:
    return Pipeline(
        limits={"calls": 3},
        nested={"outer": {"inner": 1}},
        stages={"first": Stage(retries=2)},
    )


# ---- Validation ----


def test_dicts_and_json_objects_become_immutable_mappings() -> None:
    from_code = Pipeline(limits={"calls": 3})
    from_json = Pipeline.model_validate_json('{"limits": {"calls": 3}}')
    from_stored_form = Pipeline(limits=from_code.limits)

    assert type(from_code.limits) is ImmutableMapping
    assert from_json == from_code == from_stored_form


@pytest.mark.parametrize(
    ("limits", "location"),
    [
        (MappingProxyType({"calls": 3}), ("limits",)),
        (ImmutableMapping({"calls": "3"}), ("limits", "calls")),
        ({"calls": "3"}, ("limits", "calls")),
        ([("calls", 3)], ("limits",)),
    ],
)
def test_other_mappings_and_loose_values_are_rejected(
    limits: object, location: tuple[str, ...]
) -> None:
    with pytest.raises(ValidationError) as caught:
        Pipeline.model_validate({"limits": limits})

    assert caught.value.errors()[0]["loc"] == location


def test_nested_values_are_immutable_mappings() -> None:
    pipeline = build_pipeline()

    assert type(pipeline.nested) is ImmutableMapping
    assert type(pipeline.nested["outer"]) is ImmutableMapping
    assert pipeline.stages["first"] == Stage(retries=2)


def test_declared_default_is_the_frozen_empty_mapping() -> None:
    from_code = Pipeline(limits={})
    from_json = Pipeline.model_validate_json('{"limits": {}}', strict=True)

    assert type(from_code.nested) is ImmutableMapping
    assert type(from_json.nested) is ImmutableMapping
    assert from_code.nested == from_json.nested == {}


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
    model_copied = pipeline.model_copy(deep=True)
    restored = pickle.loads(pickle.dumps(pipeline))

    assert copied == model_copied == restored == pipeline
    assert type(restored.nested["outer"]) is ImmutableMapping
