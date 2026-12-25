"""Unit tests for ``RunBudgetLedger``.

Contract under test
-------------------
- ``reserve_model_call`` raises ``ModelBudgetExceededError`` once a cap is reached, for
  each of the four caps, with details ``{"cap": <field name>, "limit": <limit>}``. The
  input-token total sums the plain, both cache-creation and the cache-read counts.
- ``record_usage`` adds each call's usage, and its cost when the cost is not ``None``.
- ``reserve_model_call(is_priced=False)`` while a cost cap is set raises
  ``ConfigurationError`` and counts nothing.
"""

import pytest

from base_harness.errors import ConfigurationError, ModelBudgetExceededError
from base_harness.runtime import RunBudgetLedger, RunBudgetSettings
from base_harness.types import TokenUsage

# ---- Caps ----


@pytest.mark.parametrize(
    ("settings", "usage", "estimated_cost", "cap_name", "limit"),
    [
        (RunBudgetSettings(max_model_calls=1), TokenUsage.ZERO, None, "max_model_calls", 1),
        (
            RunBudgetSettings(max_input_tokens=10),
            TokenUsage(
                input_tokens=1,
                cache_creation_five_minutes_input_tokens=2,
                cache_creation_one_hour_input_tokens=3,
                cache_read_input_tokens=4,
            ),
            None,
            "max_input_tokens",
            10,
        ),
        (
            RunBudgetSettings(max_output_tokens=10),
            TokenUsage(output_tokens=10),
            None,
            "max_output_tokens",
            10,
        ),
        (
            RunBudgetSettings(max_estimated_cost=0.5),
            TokenUsage.ZERO,
            0.5,
            "max_estimated_cost",
            0.5,
        ),
    ],
)
def test_each_cap_raises_when_reached(
    settings: RunBudgetSettings,
    usage: TokenUsage,
    estimated_cost: float | None,
    cap_name: str,
    limit: float,
) -> None:
    ledger = RunBudgetLedger(settings)
    ledger.reserve_model_call(is_priced=True)
    ledger.record_usage(usage, estimated_cost)

    with pytest.raises(ModelBudgetExceededError) as caught:
        ledger.reserve_model_call(is_priced=True)

    assert caught.value.details == {"cap": cap_name, "limit": limit}


# ---- Totals ----


def test_usage_and_cost_accumulate() -> None:
    ledger = RunBudgetLedger(RunBudgetSettings())

    ledger.record_usage(TokenUsage(input_tokens=3, output_tokens=1), 0.25)
    ledger.record_usage(TokenUsage(input_tokens=4, cache_read_input_tokens=5), None)
    ledger.record_usage(TokenUsage(output_tokens=2), 0.5)

    assert ledger.usage == TokenUsage(input_tokens=7, output_tokens=3, cache_read_input_tokens=5)
    assert ledger.estimated_cost == 0.75


def test_an_unpriced_call_under_a_cost_cap_is_refused_before_it_is_made() -> None:
    ledger = RunBudgetLedger(RunBudgetSettings(max_estimated_cost=1.0))

    with pytest.raises(ConfigurationError, match="cost cap cannot be enforced"):
        ledger.reserve_model_call(is_priced=False)

    assert ledger.model_call_count == 0
