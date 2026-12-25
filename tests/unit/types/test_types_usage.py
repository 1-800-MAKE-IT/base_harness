"""Unit tests for ``base_harness.types.usage``.

Contract under test
-------------------
- ``TokenUsage`` is frozen and keyword-only, defaults to zero, adds field by field and
  derives ``cache_creation_input_tokens`` and ``total_input_tokens``.
- A negative or non-int count (``bool`` included) raises ``ModelResponseInvalidError``
  naming the field.
- ``to_dict`` and ``from_dict`` round-trip the five counts. ``from_dict`` reads our own
  form, so a missing or unknown key raises ``ModelResponseInvalidError``, never a silent 0.
"""

import dataclasses
from typing import cast

import pytest

from base_harness.errors import ModelResponseInvalidError
from base_harness.types import TokenUsage, TokenUsageDict

USAGE = TokenUsage(
    input_tokens=1,
    output_tokens=2,
    cache_creation_five_minutes_input_tokens=3,
    cache_creation_one_hour_input_tokens=4,
    cache_read_input_tokens=5,
)


def test_usage_is_frozen_and_keyword_only() -> None:
    with pytest.raises(dataclasses.FrozenInstanceError):
        USAGE.input_tokens = 2  # type: ignore[misc]  # proving immutability
    with pytest.raises(TypeError):
        TokenUsage(1, 2)  # type: ignore[call-arg]  # proving keyword-only construction


def test_addition_is_field_by_field() -> None:
    assert TokenUsage() + USAGE == USAGE
    assert (USAGE + USAGE).to_dict() == {
        "input_tokens": 2,
        "output_tokens": 4,
        "cache_creation_five_minutes_input_tokens": 6,
        "cache_creation_one_hour_input_tokens": 8,
        "cache_read_input_tokens": 10,
    }


def test_cache_creation_and_total_input_tokens_are_derived() -> None:
    assert USAGE.cache_creation_input_tokens == 7
    assert USAGE.total_input_tokens == 13


@pytest.mark.parametrize("field_name", [field.name for field in dataclasses.fields(TokenUsage)])
@pytest.mark.parametrize("bad_count", [-1, 1.0, True, None])
def test_bad_counts_are_rejected(bad_count: object, field_name: str) -> None:
    with pytest.raises(ModelResponseInvalidError) as caught:
        TokenUsage(**{field_name: bad_count})  # type: ignore[arg-type]  # proving the guard

    assert caught.value.details["field"] == field_name


def test_dict_round_trip() -> None:
    assert TokenUsage.from_dict(USAGE.to_dict()) == USAGE


def test_from_dict_names_missing_and_unknown_keys() -> None:
    data = {**USAGE.to_dict(), "thinking_tokens": 1}
    del data["output_tokens"]

    with pytest.raises(ModelResponseInvalidError, match="exactly the five counts") as caught:
        TokenUsage.from_dict(cast("TokenUsageDict", data))

    assert caught.value.details == {
        "missing_keys": "output_tokens",
        "unknown_keys": "thinking_tokens",
    }
