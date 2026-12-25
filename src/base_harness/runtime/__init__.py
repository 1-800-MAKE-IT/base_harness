"""Runtime: run settings, the run budget, ``RunContext`` and the RunnableConfig cascade.

Contract
--------
This package re-exports, from its modules:
- ``run_settings.py``: ``AgentRuntimeOverrides`` and ``RunSettings``.
- ``run_budget_settings.py``: ``RunBudgetSettings``.
- ``run_budget_ledger.py``: ``RunBudgetLedger``.
- ``run_context.py``: ``RUN_CONTEXT_KEY``, ``RunContext`` and ``read_run_context``.
- ``runnable_config.py``: ``build_root_runnable_config`` and ``child_runnable_config``.

Invariants (enforced by these modules):
- One frozen ``RunContext`` per agent, carried in ``RunnableConfig["configurable"]``;
  children get it through langchain_core's ``patch_config``, so no code mutates a config.
- ``thread_id`` is identical for every agent of a run, at any depth.
- One ``RunBudgetLedger`` per run: its caps apply to every agent and subagent of the run.

Layering: layer 2. It imports ``errors``, ``types``, ``config``, ``langchain_core``,
``pydantic`` and the standard library only. It never imports ``observability`` or ``providers``.

This package does NOT invoke graphs or call models (``models`` reserves and records each
call in the ledger).
"""

from base_harness.runtime.run_budget_ledger import RunBudgetLedger
from base_harness.runtime.run_budget_settings import RunBudgetSettings
from base_harness.runtime.run_context import RUN_CONTEXT_KEY, RunContext, read_run_context
from base_harness.runtime.run_settings import AgentRuntimeOverrides, RunSettings
from base_harness.runtime.runnable_config import (
    build_root_runnable_config,
    child_runnable_config,
)

__all__ = [
    "RUN_CONTEXT_KEY",
    "AgentRuntimeOverrides",
    "RunBudgetLedger",
    "RunBudgetSettings",
    "RunContext",
    "RunSettings",
    "build_root_runnable_config",
    "child_runnable_config",
    "read_run_context",
]
