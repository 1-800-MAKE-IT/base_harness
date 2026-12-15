"""Unit tests for ``base_harness.types.usage``.

Contract under test
-------------------
- ``TokenUsage`` defaults to zero, is frozen, adds field by field, exposes
  ``total_input_tokens`` and the ``ZERO`` constant, and rejects negative and non-int
  counts (float, bool, ``None``, str) with ``ModelResponseInvalidError``; adding a
  non-``TokenUsage`` raises ``TypeError``.
- ``from_sdk_usage`` treats ``None`` cache fields as 0.
- ``to_dict``/``from_dict`` round-trip; ``from_dict`` treats missing keys as 0.
- ``add_token_usage_dicts`` adds two dicts without changing them, and works as a real
  LangGraph reducer (whose channel starts from an empty dict).

These tests build real ``anthropic.types.Usage`` objects and a real ``StateGraph``.
"""

import dataclasses
from typing import Annotated, TypedDict, cast

import pytest
from anthropic.types import Usage
from langgraph.graph import END, START, StateGraph

from base_harness.errors import ModelResponseInvalidError
from base_harness.types import TokenUsage, TokenUsageDict, add_token_usage_dicts

FIELD_NAMES = [
    "input_tokens",
    "output_tokens",
    "cache_creation_input_tokens",
    "cache_read_input_tokens",
]


# ---- Value type ----


def test_defaults_and_zero_constant() -> None:
    assert TokenUsage() == TokenUsage(0, 0, 0, 0)
    assert TokenUsage() == TokenUsage.ZERO


def test_addition_is_field_by_field() -> None:
    left = TokenUsage(input_tokens=1, output_tokens=2, cache_creation_input_tokens=3)
    right = TokenUsage(input_tokens=10, output_tokens=20, cache_read_input_tokens=40)

    assert left + right == TokenUsage(11, 22, 3, 40)
    assert left + TokenUsage.ZERO == left


def test_total_input_tokens_sums_the_three_input_fields() -> None:
    usage = TokenUsage(input_tokens=5, output_tokens=100, cache_creation_input_tokens=7)
    usage = usage + TokenUsage(cache_read_input_tokens=11)

    assert usage.total_input_tokens == 23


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
    corrupt = cast("TokenUsageDict", {"input_tokens": None})

    with pytest.raises(ModelResponseInvalidError):
        TokenUsage.from_dict(corrupt)


def test_adding_a_non_usage_raises_type_error() -> None:
    usage = TokenUsage(input_tokens=1)

    with pytest.raises(TypeError):
        _ = usage + 5  # __add__ returns NotImplemented, so Python raises TypeError


# ---- SDK conversion ----


def test_from_sdk_usage_treats_missing_cache_fields_as_zero() -> None:
    sdk_usage = Usage(input_tokens=12, output_tokens=5)

    assert TokenUsage.from_sdk_usage(sdk_usage) == TokenUsage(12, 5, 0, 0)


def test_from_sdk_usage_copies_cache_fields() -> None:
    sdk_usage = Usage(
        input_tokens=12,
        output_tokens=5,
        cache_creation_input_tokens=100,
        cache_read_input_tokens=3,
    )

    assert TokenUsage.from_sdk_usage(sdk_usage) == TokenUsage(12, 5, 100, 3)


# ---- Dict form ----


def test_dict_round_trip() -> None:
    usage = TokenUsage(1, 2, 3, 4)

    assert usage.to_dict() == {
        "input_tokens": 1,
        "output_tokens": 2,
        "cache_creation_input_tokens": 3,
        "cache_read_input_tokens": 4,
    }
    assert TokenUsage.from_dict(usage.to_dict()) == usage


def test_from_dict_treats_missing_keys_as_zero() -> None:
    partial = cast("TokenUsageDict", {"output_tokens": 9})

    assert TokenUsage.from_dict(partial) == TokenUsage(output_tokens=9)


def test_reducer_adds_without_changing_inputs() -> None:
    left = TokenUsage(1, 2, 3, 4).to_dict()
    right = TokenUsage(10, 20, 30, 40).to_dict()

    combined = add_token_usage_dicts(left, right)

    assert combined == TokenUsage(11, 22, 33, 44).to_dict()
    assert left == TokenUsage(1, 2, 3, 4).to_dict()
    assert right == TokenUsage(10, 20, 30, 40).to_dict()


# ---- Real LangGraph reducer ----


class UsageState(TypedDict):
    usage: Annotated[TokenUsageDict, add_token_usage_dicts]


def first_call(state: UsageState) -> dict[str, TokenUsageDict]:
    return {"usage": TokenUsage(input_tokens=3, output_tokens=1).to_dict()}


def second_call(state: UsageState) -> dict[str, TokenUsageDict]:
    return {"usage": TokenUsage(cache_read_input_tokens=7, output_tokens=2).to_dict()}


def test_reducer_accumulates_in_a_real_state_graph() -> None:
    builder = StateGraph(UsageState)
    builder.add_node("first_call", first_call)
    builder.add_node("second_call", second_call)
    builder.add_edge(START, "first_call")
    builder.add_edge("first_call", "second_call")
    builder.add_edge("second_call", END)
    graph = builder.compile()

    # An empty input: the first reducer call receives LangGraph's own empty-dict seed.
    empty_input = cast("UsageState", {})
    final_state = graph.invoke(empty_input)

    assert final_state["usage"] == TokenUsage(3, 3, 0, 7).to_dict()
