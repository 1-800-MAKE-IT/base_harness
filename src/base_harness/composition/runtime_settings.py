"""``RuntimeSettings``: the process-level settings of an application built on the library.

Contract
--------
Public name:
- ``RuntimeSettings(HarnessSettings)``, strict and frozen, with:
  - ``observability: ObservabilitySettings`` (default: its own defaults);
  - ``logging: LoggingSettings`` (default: its own defaults);
  - ``checkpointer: CheckpointerSettings``: required, no universally right saver exists;
  - ``run_budget: RunBudgetSettings``: required, so the cost caps are always a choice;
  - ``recursion_limit: int`` (default 200, at least 1): the root graph's LangGraph limit.
    Each agent derives its own nested limit from its call cap.

Inputs and outputs: an application's workflow settings hold one ``RuntimeSettings``, and
``open_harness`` reads it. The provider's settings are a separate document, so the same
workflow runs on either provider.

This module does NOT open anything (``harness.py`` does).
"""

from pydantic import Field

from base_harness.checkpointing import CheckpointerSettings
from base_harness.config import HarnessSettings
from base_harness.observability import LoggingSettings, ObservabilitySettings
from base_harness.runtime import RunBudgetSettings


class RuntimeSettings(HarnessSettings):
    """Observability, logging, checkpointing and the per-run budget of one process."""

    observability: ObservabilitySettings = Field(
        default_factory=ObservabilitySettings, description="Trace and export settings."
    )
    logging: LoggingSettings = Field(
        default_factory=LoggingSettings, description="Process logging."
    )
    checkpointer: CheckpointerSettings = Field(description="Which saver the workflow uses.")
    run_budget: RunBudgetSettings = Field(description="Per-run caps (cost safety).")
    recursion_limit: int = Field(default=200, ge=1, description="Root graph recursion limit.")
