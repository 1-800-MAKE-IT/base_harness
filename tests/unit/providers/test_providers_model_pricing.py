"""Unit tests for ``ModelPrice`` (the one cost formula) and ``PriceTable``.

Contract under test (``providers/model_pricing.py``):
- ``ModelPrice.cost_of``: input, output, cache-write and cache-read tokens, each times
  its own price, per million tokens, with the cache-write price of the given time to
  live (5 minutes or 1 hour); prices must be ``>= 0``;
- ``PriceTable`` rejects a repeated model id with ``ConfigurationError`` naming it;
- ``price_for`` finds a price by neutral id and gives ``None`` for an unpriced model;
- ``cost_of`` and ``cost_of_usage_by_model`` give ``None`` when a model is unpriced,
  and ``cost_of_usage_by_model`` sums the cost of every model otherwise.
"""

import pytest
from pydantic import ValidationError

from base_harness.errors import ConfigurationError
from base_harness.providers import CacheTimeToLive, ModelPrice, PriceTable
from base_harness.types import ModelIdentifier, TokenUsage

OPUS = ModelIdentifier("claude-opus-5-5")
HAIKU = ModelIdentifier("claude-haiku-4-5")
UNPRICED = ModelIdentifier("claude-unpriced-1")
FIVE_MINUTES = CacheTimeToLive.five_minutes

# Each count is a distinct power of ten, so a swapped price changes the result.
USAGE = TokenUsage(
    input_tokens=1_000_000,
    output_tokens=100_000,
    cache_creation_input_tokens=10_000,
    cache_read_input_tokens=1_000,
)


def price(model: str, *, scale: float = 1.0) -> ModelPrice:
    return ModelPrice(
        model_identifier=model,
        input_per_million=2.0 * scale,
        output_per_million=3.0 * scale,
        cache_write_five_minutes_per_million=5.0 * scale,
        cache_write_one_hour_per_million=11.0 * scale,
        cache_read_per_million=7.0 * scale,
    )


# ---- The cost formula ----


@pytest.mark.parametrize(
    ("cache_time_to_live", "cache_write_price"),
    [(CacheTimeToLive.five_minutes, 5.0), (CacheTimeToLive.one_hour, 11.0)],
    ids=["five-minutes", "one-hour"],
)
def test_cost_of_prices_each_token_kind_at_its_own_price(
    cache_time_to_live: CacheTimeToLive, cache_write_price: float
) -> None:
    expected = 1.0 * 2.0 + 0.1 * 3.0 + 0.01 * cache_write_price + 0.001 * 7.0

    cost = price(OPUS).cost_of(USAGE, cache_time_to_live=cache_time_to_live)

    assert cost == pytest.approx(expected)


def test_a_negative_price_is_rejected() -> None:
    with pytest.raises(ValidationError):
        price(OPUS, scale=-1.0)


# ---- The table ----


def test_the_table_rejects_a_repeated_model_naming_it() -> None:
    with pytest.raises(ConfigurationError) as raised:
        PriceTable([price(OPUS), price(HAIKU), price(OPUS, scale=2.0)])

    assert OPUS in raised.value.message


def test_price_for_finds_a_model_and_gives_none_when_unpriced() -> None:
    table = PriceTable([price(OPUS), price(HAIKU, scale=2.0)])

    assert table.price_for(HAIKU) == price(HAIKU, scale=2.0)
    assert table.price_for(UNPRICED) is None


def test_cost_of_gives_none_for_an_unpriced_model() -> None:
    table = PriceTable([price(OPUS)])

    expected = price(OPUS).cost_of(USAGE, cache_time_to_live=FIVE_MINUTES)

    assert table.cost_of(OPUS, USAGE, cache_time_to_live=FIVE_MINUTES) == expected
    assert table.cost_of(UNPRICED, USAGE, cache_time_to_live=FIVE_MINUTES) is None


def test_cost_of_usage_by_model_sums_models_and_gives_none_when_any_is_unpriced() -> None:
    table = PriceTable([price(OPUS), price(HAIKU, scale=2.0)])
    expected = price(OPUS).cost_of(USAGE, cache_time_to_live=FIVE_MINUTES) + price(
        HAIKU, scale=2.0
    ).cost_of(USAGE, cache_time_to_live=FIVE_MINUTES)

    priced = table.cost_of_usage_by_model(
        {OPUS: USAGE, HAIKU: USAGE}, cache_time_to_live=FIVE_MINUTES
    )
    unpriced = table.cost_of_usage_by_model(
        {OPUS: USAGE, UNPRICED: TokenUsage.ZERO}, cache_time_to_live=FIVE_MINUTES
    )

    assert priced == pytest.approx(expected)
    assert unpriced is None
