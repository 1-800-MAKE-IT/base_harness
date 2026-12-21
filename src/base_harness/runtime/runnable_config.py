"""Builds a run's root ``RunnableConfig`` and derives each agent's child config from it.

Contract
--------
Public names:
- ``build_root_runnable_config(*, thread_id, run_settings, budget_settings,
  recursion_limit) -> RunnableConfig``: a new config holding ``thread_id``, the
  recursion limit and a fresh ``RunContext`` (a new run identifier, an empty agent path,
  ``run_settings`` and a new ``RunBudgetLedger(budget_settings)``: one ledger per run).
- ``child_runnable_config(config, *, agent_name, recursion_limit) -> RunnableConfig``:
  ``patch_config(config, configurable={RUN_CONTEXT_KEY: <context with agent_name
  appended to agent_path>}, recursion_limit=recursion_limit)``. ``patch_config``
  (langchain_core) returns a new dict and never mutates its input. The child keeps the
  same ``thread_id``, run identifier, run settings and ledger object.

Errors: ``child_runnable_config`` raises ``ConfigurationError`` through
``read_run_context`` when ``config`` carries no run context or its ``thread_id`` was
changed.

Invariants: no function here mutates its arguments; ``thread_id`` is never touched, so
it is identical for every agent of a run, at any depth.

This module does NOT invoke graphs and does NOT read agent settings.
"""

from dataclasses import replace

from langchain_core.runnables import RunnableConfig
from langchain_core.runnables.config import patch_config

from base_harness.runtime.run_budget_ledger import RunBudgetLedger
from base_harness.runtime.run_budget_settings import RunBudgetSettings
from base_harness.runtime.run_context import RUN_CONTEXT_KEY, RunContext, read_run_context
from base_harness.runtime.run_settings import RunSettings
from base_harness.types import AgentName, ThreadId, new_run_identifier

# ---- Root config ----


def build_root_runnable_config(
    *,
    thread_id: ThreadId,
    run_settings: RunSettings,
    budget_settings: RunBudgetSettings,
    recursion_limit: int,
) -> RunnableConfig:
    """Return the root config of a new run: a fresh run identifier and a fresh ledger."""
    ledger = RunBudgetLedger(budget_settings)
    context = RunContext(thread_id, new_run_identifier(), (), run_settings, ledger)

    return {
        "configurable": {"thread_id": thread_id, RUN_CONTEXT_KEY: context},
        "recursion_limit": recursion_limit,
    }


# ---- Child configs ----


def child_runnable_config(
    config: RunnableConfig,
    *,
    agent_name: AgentName,
    recursion_limit: int,
) -> RunnableConfig:
    """Return a new config for ``agent_name``, nested under ``config``; ``config`` is unchanged."""
    context = read_run_context(config)
    child_context = replace(context, agent_path=(*context.agent_path, agent_name))

    return patch_config(
        config,
        configurable={RUN_CONTEXT_KEY: child_context},
        recursion_limit=recursion_limit,
    )
