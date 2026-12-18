"""Unit tests for ``base_harness.types.usage``.

Contract under test
-------------------
- ``TokenUsage`` is keyword-only (a positional call raises ``TypeError``), defaults to
  zero, is frozen, adds field by field (the five-minute and
  one-hour cache-creation counts separately), exposes ``cache_creation_input_tokens``
  (both lifetimes) and ``total_input_tokens`` as derived properties and the ``ZERO``
  constant, and rejects negative and non-int counts (float, bool, ``None``, str) with
  ``ModelResponseInvalidError``; adding a non-``TokenUsage`` raises ``TypeError``.
- ``to_dict``/``from_dict`` round-trip the five counts; ``from_dict`` reads our own
  serialised form, so a missing or unknown key raises ``ModelResponseInvalidError``
  (never a silent 0).
"""

import dataclasses
from typing import cast

import pytest

from base_harness.errors import ModelResponseInvalidError
from base_harness.types import TokenUsage, TokenUsageDict

FIELD_NAMES = [
    "input_tokens",
    "output_tokens",
    "cache_creation_five_minutes_input_tokens",
    "cache_creation_one_hour_input_tokens",
    "cache_read_input_tokens",
]


def usage_of(*counts: int) -> TokenUsage:
    """Build a ``TokenUsage`` from the five counts in field order, passed as keywords."""
    return TokenUsage(**dict(zip(FIELD_NAMES, counts, strict=True)))


# ---- Value type ----


def test_defaults_and_zero_constant() -> None:
    assert TokenUsage() == usage_of(0, 0, 0, 0, 0)
    assert TokenUsage() == TokenUsage.ZERO


def test_addition_is_field_by_field() -> None:
    left = usage_of(1, 2, 3, 4, 5)
    right = usage_of(10, 20, 30, 40, 50)

    assert left + right == usage_of(11, 22, 33, 44, 55)
    assert left + TokenUsage.ZERO == left


def test_cache_creation_and_total_input_tokens_are_derived() -> None:
    usage = TokenUsage(
        input_tokens=5,
        output_tokens=100,
        cache_creation_five_minutes_input_tokens=7,
        cache_creation_one_hour_input_tokens=13,
        cache_read_input_tokens=11,
    )

    assert usage.cache_creation_input_tokens == 20
    assert usage.total_input_tokens == 36


def test_positional_counts_are_rejected() -> None:
    with pytest.raises(TypeError):
        TokenUsage(1, 2)  # type: ignore[call-arg]  # proving keyword-only construction


def test_token_usage_is_frozen() -> None:
    usage = TokenUsage(input_tokens=1)

    with pytest.raises(dataclasses.FrozenInstanceError):
        usage.input_tokens = 2  # type: ignore[misc]  # proving immutability


@pytest.mark.parametrize("field_name", FIELD_NAMES)
def test_negative_counts_are_rejected(field_name: str) -> None:
    with pytest.raises(ModelResponseInvalidError) as caught:
        TokenUsage(**{field_name: -1})

    assert caught.value.details["field"] == field_name
    assert field_name in caught.value.message


@pytest.mark.parametrize("bad_count", [1.0, True, None, "3"])
@pytest.mark.parametrize("field_name", FIELD_NAMES)
def test_non_int_counts_are_rejected(field_name: str, bad_count: object) -> None:
    with pytest.raises(ModelResponseInvalidError) as caught:
        TokenUsage(**{field_name: bad_count})  # type: ignore[arg-type]  # proving the guard

    assert caught.value.details["field"] == field_name
    assert caught.value.details["value_type"] == type(bad_count).__name__


def test_corrupt_state_dict_raises_model_response_invalid() -> None:
    corrupt = cast("TokenUsageDict", {**TokenUsage.ZERO.to_dict(), "input_tokens": None})

    with pytest.raises(ModelResponseInvalidError):
        TokenUsage.from_dict(corrupt)


def test_adding_a_non_usage_raises_type_error() -> None:
    usage = TokenUsage(input_tokens=1)

    with pytest.raises(TypeError):
        _ = usage + 5  # __add__ returns NotImplemented, so Python raises TypeError


# ---- Dict form ----


def test_dict_round_trip() -> None:
    usage = usage_of(1, 2, 3, 4, 5)

    assert usage.to_dict() == {
        "input_tokens": 1,
        "output_tokens": 2,
        "cache_creation_five_minutes_input_tokens": 3,
        "cache_creation_one_hour_input_tokens": 4,
        "cache_read_input_tokens": 5,
    }
    assert TokenUsage.from_dict(usage.to_dict()) == usage


@pytest.mark.parametrize(
    ("data", "missing_keys", "unknown_keys"),
    [
        (
            {"output_tokens": 9},
            "cache_creation_five_minutes_input_tokens, cache_creation_one_hour_input_tokens, "
            "cache_read_input_tokens, input_tokens",
            "",
        ),
        ({**TokenUsage.ZERO.to_dict(), "thinking_tokens": 1}, "", "thinking_tokens"),
    ],
)
def test_from_dict_requires_exactly_the_five_keys(
    data: dict[str, int], missing_keys: str, unknown_keys: str
) -> None:
    with pytest.raises(ModelResponseInvalidError) as caught:
        TokenUsage.from_dict(cast("TokenUsageDict", data))

    assert caught.value.details["missing_keys"] == missing_keys
    assert caught.value.details["unknown_keys"] == unknown_keys
