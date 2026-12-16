"""The run budget: caps on model calls, tokens and estimated cost for one run.

Contract
--------
Public names:
- ``RunBudgetSettings(HarnessSettings)``, strict and frozen, with four optional caps,
  each defaulting to ``None`` (no cap on that dimension):
  - ``max_model_calls: int | None`` (at least 1);
  - ``max_input_tokens: int | None`` (at least 1; total input, cache included);
  - ``max_output_tokens: int | None`` (at least 1);
  - ``max_estimated_cost: float | None`` (greater than 0; estimated with the injected
    provider's price table).

Inputs and outputs: it is runtime configuration (``HarnessRuntimeSettings.run_budget``
in ``composition``), held by ``models.RunBudgetLedger``, which enforces it per run
identifier. Every model call of the run counts: subagents, gates, retries and refusal
fallbacks included.

Errors: invalid data fails validation through ``base_harness.config`` (a cap below its
minimum, a wrong type, an unknown key).

Invariants: these fields are the only definition of the budget defaults; the runtime's
own default budget is set on ``HarnessRuntimeSettings.run_budget``, not here.

This module does NOT enforce the budget (``models.RunBudgetLedger`` does) and does NOT
know prices.
"""

from pydantic import Field

from base_harness.config import HarnessSettings


class RunBudgetSettings(HarnessSettings):
    """Per-run caps; ``None`` on a field means no cap on that dimension."""

    max_model_calls: int | None = Field(
        default=None,
        ge=1,
        description="Most model calls per run (every attempt counts); None means no cap.",
    )
    max_input_tokens: int | None = Field(
        default=None,
        ge=1,
        description="Most total input tokens per run, cache included; None means no cap.",
    )
    max_output_tokens: int | None = Field(
        default=None,
        ge=1,
        description="Most output tokens per run; None means no cap.",
    )
    max_estimated_cost: float | None = Field(
        default=None,
        gt=0,
        description="Most estimated cost per run, from the provider's prices; None means no cap.",
    )
