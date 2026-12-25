"""``RunContext``: the run's frozen context, carried in ``RunnableConfig["configurable"]``.

Contract
--------
Public names:
- ``RUN_CONTEXT_KEY``: ``"base_harness_run_context"``, the ``configurable`` key that holds
  the context.
- ``RunContext``: a frozen, slotted dataclass with ``thread_id: ThreadId``,
  ``run_identifier: RunIdentifier``, ``agent_path: tuple[AgentName, ...]``,
  ``run_settings: RunSettings`` and ``budget: RunBudgetLedger``. Every agent and
  subagent of a run shares the same ``run_settings`` and the same ``budget`` object.
- ``read_run_context(config: RunnableConfig) -> RunContext``: reads
  ``config["configurable"][RUN_CONTEXT_KEY]``.

Errors: ``read_run_context`` raises ``ConfigurationError``:
- when the context is missing or not a ``RunContext`` ("This RunnableConfig carries no
  base_harness run context.");
- when ``config["configurable"]["thread_id"]`` differs from the context's ``thread_id``
  ("thread_id was changed below the root config.").

Invariants: the context itself is immutable; only its ``budget`` ledger changes as the
run goes. Reading never changes the config.

This module does NOT build or derive configs (``runnable_config.py`` does).
"""

from dataclasses import dataclass
from typing import Final

from langchain_core.runnables import RunnableConfig

from base_harness.errors import ConfigurationError
from base_harness.runtime.run_budget_ledger import RunBudgetLedger
from base_harness.runtime.run_settings import RunSettings
from base_harness.types import AgentName, RunIdentifier, ThreadId

RUN_CONTEXT_KEY: Final = "base_harness_run_context"

# ---- Run context ----


@dataclass(frozen=True, slots=True)
class RunContext:
    """The run-scoped values every agent of a run reads from its ``RunnableConfig``."""

    thread_id: ThreadId
    run_identifier: RunIdentifier
    agent_path: tuple[AgentName, ...]
    run_settings: RunSettings
    budget: RunBudgetLedger


# ---- Reading a config ----


def read_run_context(config: RunnableConfig) -> RunContext:
    """Return the run context in ``config["configurable"]``."""
    configurable = config.get("configurable", {})
    context = configurable.get(RUN_CONTEXT_KEY)

    if not isinstance(context, RunContext):
        raise ConfigurationError(
            "This RunnableConfig carries no base_harness run context.",
            hint="Build the config with build_root_runnable_config and pass it down unchanged.",
        )

    if configurable.get("thread_id") != context.thread_id:
        raise ConfigurationError(
            "thread_id was changed below the root config.",
            hint="Never change thread_id; derive child configs with child_runnable_config.",
        )

    return context
