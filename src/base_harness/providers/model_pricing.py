"""Model prices and the one cost formula: what a model provider charges for its tokens.

Contract
--------
Public names:
- ``ModelPrice(HarnessSettings)``: the price of one model at one provider, in USD per
  million tokens. Fields (all required, floats ``>= 0``): ``model_identifier`` (a
  neutral id, ``types.ModelIdentifierField``), ``input_per_million``,
  ``output_per_million``, ``cache_write_five_minutes_per_million``,
  ``cache_write_one_hour_per_million`` and ``cache_read_per_million``.
  ``cost_of(usage: TokenUsage) -> float`` is **the one cost formula**: input, output,
  five-minute cache-write, one-hour cache-write and cache-read tokens, each times its
  own price, divided by one million (the API prices a one-hour cache write higher than
  a five-minute one, and ``TokenUsage`` counts the two separately).
- ``PriceTable(prices: Sequence[ModelPrice])``: an immutable lookup of prices by neutral
  model id.
  - ``price_for(model) -> ModelPrice | None``: ``None`` when the model is unpriced.
  - ``cost_of(model, usage) -> float | None``: ``None`` when the model is unpriced.
  - ``cost_of_usage_by_model(usage_by_model) -> float | None``:
    the summed cost of every model in the mapping; ``None`` when any of them is
    unpriced (an empty mapping costs ``0.0``).

Errors:
- ``PriceTable`` raises ``ConfigurationError`` naming the first repeated
  ``model_identifier``. The settings models reject duplicates earlier, with a
  ``ValueError`` that states the rule (``provider_settings.py``).

Invariants:
- Prices are keyed by neutral ids only; wire ids never reach this module.
- An unpriced model stays unpriced: nothing here guesses or defaults a price.

This module does NOT enforce budgets (``models.RunBudgetLedger`` does) and holds no
price data: prices come from a provider config file.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from types import MappingProxyType

from pydantic import Field

from base_harness.config import HarnessSettings
from base_harness.errors import ConfigurationError
from base_harness.types import ModelIdentifier, ModelIdentifierField, TokenUsage

TOKENS_PER_MILLION = 1_000_000


# ---- One model's price ----


class ModelPrice(HarnessSettings):
    """The price of one model at one provider, in USD per million tokens."""

    model_identifier: ModelIdentifierField = Field(
        description="The neutral model id this price applies to, for example claude-opus-5-5."
    )
    input_per_million: float = Field(ge=0, description="USD per million uncached input tokens.")
    output_per_million: float = Field(ge=0, description="USD per million output tokens.")
    cache_write_five_minutes_per_million: float = Field(
        ge=0, description="USD per million tokens written to the prompt cache for 5 minutes."
    )
    cache_write_one_hour_per_million: float = Field(
        ge=0, description="USD per million tokens written to the prompt cache for 1 hour."
    )
    cache_read_per_million: float = Field(
        ge=0, description="USD per million tokens read from the prompt cache."
    )

    def cost_of(self, usage: TokenUsage) -> float:
        """Return the USD cost of ``usage`` at this price (the one cost formula)."""
        weighted_tokens = (
            usage.input_tokens * self.input_per_million
            + usage.output_tokens * self.output_per_million
            + usage.cache_creation_five_minutes_input_tokens
            * self.cache_write_five_minutes_per_million
            + usage.cache_creation_one_hour_input_tokens * self.cache_write_one_hour_per_million
            + usage.cache_read_input_tokens * self.cache_read_per_million
        )

        return weighted_tokens / TOKENS_PER_MILLION


# ---- The provider's price table ----


@dataclass(frozen=True, slots=True)
class PriceTable:
    """Immutable prices by neutral model id; unpriced models give ``None``."""

    prices: Sequence[ModelPrice]
    _prices_by_model: Mapping[str, ModelPrice] = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        prices_by_model: dict[str, ModelPrice] = {}

        for price in self.prices:
            if price.model_identifier in prices_by_model:
                raise ConfigurationError(
                    f"The price table lists model {price.model_identifier!r} more than once.",
                    hint="Keep one model_prices entry per model_identifier.",
                    details={"model_identifier": price.model_identifier},
                )

            prices_by_model[price.model_identifier] = price

        object.__setattr__(self, "prices", tuple(self.prices))
        object.__setattr__(self, "_prices_by_model", MappingProxyType(prices_by_model))

    def price_for(self, model: ModelIdentifier) -> ModelPrice | None:
        """Return the price of ``model``, or ``None`` when it is unpriced."""
        return self._prices_by_model.get(model)

    def cost_of(self, model: ModelIdentifier, usage: TokenUsage) -> float | None:
        """Return the USD cost of ``usage`` on ``model``, or ``None`` when it is unpriced."""
        price = self.price_for(model)
        if price is None:
            return None

        return price.cost_of(usage)

    def cost_of_usage_by_model(
        self, usage_by_model: Mapping[ModelIdentifier, TokenUsage]
    ) -> float | None:
        """Return the summed USD cost, or ``None`` when any model in the mapping is unpriced."""
        total_cost = 0.0

        for model, usage in usage_by_model.items():
            cost = self.cost_of(model, usage)
            if cost is None:
                return None

            total_cost += cost

        return total_cost
