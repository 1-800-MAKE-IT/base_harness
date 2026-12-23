"""``RunBudgetLedger``: the one object that counts a run's model calls, tokens and cost.

Contract
--------
Public names:
- ``RunBudgetLedger(settings: RunBudgetSettings)``: the running totals of one run, held
  in its ``RunContext`` so that every agent and subagent of the run shares one ledger.
  - ``reserve_model_call(*, is_priced: bool) -> None``: called before each model call.
    When the model has no price and ``max_estimated_cost`` is set, it raises
    ``ConfigurationError``, so no unpriced call is ever paid for. It then raises
    ``ModelBudgetExceededError`` when any cap is already reached, checked in this order:
    1. ``model_call_count >= max_model_calls``;
    2. total input tokens ``>= max_input_tokens``, where the total is
       ``input_tokens + cache_creation_five_minutes_input_tokens +
       cache_creation_one_hour_input_tokens + cache_read_input_tokens``;
    3. ``usage.output_tokens >= max_output_tokens``;
    4. ``estimated_cost >= max_estimated_cost``.
    A cap of ``None`` is never reached. Otherwise it increments the call count.
  - ``record_usage(usage, estimated_cost) -> None``: called after each model call. It
    adds ``usage``, and ``estimated_cost`` when it is not ``None``. It raises nothing.
  - ``model_call_count``, ``usage`` and ``estimated_cost`` (properties): the totals so
    far (``0``, ``TokenUsage.ZERO`` and ``0.0`` for a new ledger).

Errors:
- ``ModelBudgetExceededError`` from ``reserve_model_call``, with details
  ``{"cap": <field name>, "limit": <limit>}`` and the error class's default hint.
- ``ConfigurationError`` from ``reserve_model_call`` when the model has no price while a cost
  cap is set, with the hint ``"Add the model's price to the provider settings."``.

Invariants: there is no lock. One ledger lives in one event loop, and nothing awaits
between a check and its update, so no other coroutine can run in between. The ledger is
the only mutable object in the ``RunContext``.

This module does NOT price model calls (the provider does) and does NOT call models.
"""

from base_harness.errors import ConfigurationError, ModelBudgetExceededError
from base_harness.runtime.run_budget_settings import RunBudgetSettings
from base_harness.types import TokenUsage

# ---- Ledger ----


class RunBudgetLedger:
    """The model calls, token usage and estimated cost of one run, checked against its caps."""

    def __init__(self, settings: RunBudgetSettings) -> None:
        self._settings = settings
        self._model_call_count = 0
        self._usage = TokenUsage.ZERO
        self._estimated_cost = 0.0

    # ---- Before a model call ----

    def reserve_model_call(self, *, is_priced: bool) -> None:
        """Count one more model call, unless a cap is reached or cannot be enforced."""
        if not is_priced and self._settings.max_estimated_cost is not None:
            raise ConfigurationError(
                "No price for this model, so the cost cap cannot be enforced.",
                hint="Add the model's price to the provider settings.",
            )

        caps_in_check_order: tuple[tuple[str, float, float | None], ...] = (
            ("max_model_calls", self._model_call_count, self._settings.max_model_calls),
            ("max_input_tokens", self._usage.total_input_tokens, self._settings.max_input_tokens),
            ("max_output_tokens", self._usage.output_tokens, self._settings.max_output_tokens),
            ("max_estimated_cost", self._estimated_cost, self._settings.max_estimated_cost),
        )

        for cap_name, current_total, limit in caps_in_check_order:
            if limit is not None and current_total >= limit:
                raise ModelBudgetExceededError(
                    f"The run budget cap {cap_name} ({limit}) is reached.",
                    details={"cap": cap_name, "limit": limit},
                )

        self._model_call_count += 1

    # ---- After a model call ----

    def record_usage(self, usage: TokenUsage, estimated_cost: float | None) -> None:
        """Add one model call's usage and estimated cost to the run totals."""
        self._usage = self._usage + usage

        if estimated_cost is not None:
            self._estimated_cost += estimated_cost

    # ---- Totals ----

    @property
    def model_call_count(self) -> int:
        """The model calls reserved so far."""
        return self._model_call_count

    @property
    def usage(self) -> TokenUsage:
        """The token usage recorded so far."""
        return self._usage

    @property
    def estimated_cost(self) -> float:
        """The estimated cost recorded so far."""
        return self._estimated_cost
