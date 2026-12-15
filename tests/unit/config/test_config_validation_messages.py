"""Rule tests for validation messages: no input value ever appears, and paths are readable.

Contract under test
-------------------
- Rule (F03): for every error type a settings model can trigger with a secret-looking
  canary value (literals, enums, numbers, patterns, lengths, UUIDs, dates and times,
  URLs, IP addresses, decimals, JSON strings, discriminated and plain unions, mappings,
  nested models, lists and the library's name fields), the canary appears nowhere in the
  resulting ``ConfigurationValidationError``: not in ``str``, ``repr``, ``render()``,
  ``to_record()`` or a chained cause. The same holds after environment interpolation.
- ``union_tag_invalid`` gets a value-free reason naming the discriminator and the tags.
- Field paths (F07): union members and tags render as `` (as <label>)``, Pydantic's key
  marker as `` (key)``, non-identifier keys as ``["key"]``, integer keys and items as
  ``[index]``, and fields inside union members are followed (``item (as first).size``).
"""

import json
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

import pytest
from pydantic import (
    AnyUrl,
    AwareDatetime,
    Field,
    HttpUrl,
    IPvAnyAddress,
    Json,
    StringConstraints,
)

from base_harness.config import (
    FrozenMapping,
    HarnessSettings,
    ImmutableMapping,
    parse_settings_text,
    validate_settings,
)
from base_harness.errors import ConfigurationValidationError
from base_harness.types import AgentNameField, ToolNameField, TraceVerbosity

CANARY = "sk-CANARY-4f2b-secret"


class FirstKind(HarnessSettings):
    kind: Literal["first"]
    size: int = 0


class SecondKind(HarnessSettings):
    kind: Literal["second"]


class Inner(HarnessSettings):
    count: int = 0


class EveryFieldType(HarnessSettings):
    literal: Literal["a", "b"] = "a"
    enumeration: TraceVerbosity = TraceVerbosity.OFF
    integer: int = 0
    floating: float = 0.0
    boolean: bool = False
    patterned: Annotated[str, StringConstraints(pattern=r"^[a-z]+$")] = "a"
    short_text: Annotated[str, StringConstraints(max_length=3)] = "a"
    identifier: UUID | None = None
    moment: datetime | None = None
    aware_moment: AwareDatetime | None = None
    day: date | None = None
    clock: time | None = None
    duration: timedelta | None = None
    address: AnyUrl | None = None
    web_address: HttpUrl | None = None
    ip_address: IPvAnyAddress | None = None
    amount: Decimal | None = None
    json_number: Json[int] | None = None
    item: Annotated[FirstKind | SecondKind, Field(discriminator="kind")] | None = None
    plain_union: int | bool = 0
    model_union: Inner | FirstKind | None = None
    mapping: FrozenMapping[str, int] = ImmutableMapping()
    int_keys: FrozenMapping[int, Inner] = ImmutableMapping()
    nested: Inner = Inner()
    numbers: list[int] = Field(default_factory=list)
    text_or_list: str | list[str] = ""
    pair: tuple[int, str] = (0, "")
    agent: AgentNameField = "analyst"
    tool: ToolNameField = "calculator"
    aliased: int = Field(default=0, alias="Aliased-Name")


def validation_failure(data: dict[str, object]) -> ConfigurationValidationError:
    """Validate ``data`` against ``EveryFieldType`` and return the expected failure."""
    with pytest.raises(ConfigurationValidationError) as caught:
        validate_settings(data, EveryFieldType, source_description="canary.yaml")
    return caught.value


def assert_canary_absent(error: ConfigurationValidationError) -> None:
    """Assert that no rendering of ``error`` (or a chained cause) contains the canary."""
    renderings = [str(error), repr(error), error.render(), json.dumps(error.to_record())]
    assert all(CANARY not in rendering for rendering in renderings)
    assert error.__cause__ is None
    assert error.__context__ is None


# ---- Rule: input values are never echoed ----

CANARY_INPUTS = {
    field_name: CANARY
    for field_name in EveryFieldType.model_fields
    if field_name not in {"item", "mapping", "int_keys", "numbers", "text_or_list", "aliased"}
} | {
    "item": {"kind": CANARY},
    "text_or_list": {"key": CANARY},
    "mapping": {"key": CANARY},
    "int_keys": {"1": CANARY},
    "numbers": [CANARY],
    "Aliased-Name": CANARY,
}


@pytest.mark.parametrize(("field_name", "canary_input"), list(CANARY_INPUTS.items()))
def test_no_error_type_echoes_the_input(field_name: str, canary_input: object) -> None:
    error = validation_failure({field_name: canary_input})

    assert field_name in str(error.details["field_paths"])
    assert_canary_absent(error)


def test_interpolated_secret_is_never_echoed() -> None:
    text = "item:\n  kind: ${env:SECRET}\nidentifier: ${env:SECRET}\nagent: ${env:SECRET}\n"

    with pytest.raises(ConfigurationValidationError) as caught:
        parse_settings_text(
            text, EveryFieldType, source_description="run.yaml", environment={"SECRET": CANARY}
        )

    assert_canary_absent(caught.value)


def test_union_tag_reason_names_the_discriminator_and_tags_only() -> None:
    error = validation_failure({"item": {"kind": CANARY}})

    assert error.message.splitlines()[1] == (
        "- item: The 'kind' tag does not match any of the expected tags: 'first', 'second'"
    )


# ---- Field paths ----


@pytest.mark.parametrize(
    ("data", "expected_paths"),
    [
        ({"item": {"kind": "first", "size": "x"}}, "item (as first).size"),
        ({"plain_union": [1]}, "plain_union (as int), plain_union (as bool)"),
        (
            {"model_union": {"count": "x"}},
            "model_union (as Inner).count, model_union (as FirstKind).kind, "
            "model_union (as FirstKind).count",
        ),
        (
            {"mapping": {1: 2, "my key": "y", "ok": "z"}},
            'mapping[1] (key), mapping["my key"], mapping.ok',
        ),
        ({"int_keys": {"1": {"count": "x"}, "q": {}}}, 'int_keys["1"].count, int_keys.q (key)'),
        ({"numbers": [1, "x"]}, "numbers[1]"),
        ({"text_or_list": [1]}, "text_or_list (as str), text_or_list (as list[str])[0]"),
        ({"pair": ["x", 1]}, "pair[0], pair[1]"),
        ({"Aliased-Name": "x"}, '["Aliased-Name"]'),
        ({"surprise": 1}, "surprise"),
    ],
)
def test_field_paths_are_readable(data: dict[str, object], expected_paths: str) -> None:
    error = validation_failure(data)

    assert error.details["field_paths"] == expected_paths
