"""Unit tests for the root and child configs and for ``read_run_context``.

Contract under test
-------------------
- The root config holds ``thread_id``, a fresh ``RunContext`` (a new run identifier, an
  empty agent path, the given run settings and a new ledger built from the given budget
  settings) and the recursion limit.
- A child config extends the agent path, keeps the same ``thread_id`` and the same
  ledger object, sets its own recursion limit, and leaves its input config unchanged.
- ``read_run_context`` raises ``ConfigurationError`` when the context is missing, and
  when ``thread_id`` was changed below the root.
"""

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.errors import ConfigurationError, ModelBudgetExceededError
from base_harness.runtime import (
    RUN_CONTEXT_KEY,
    RunBudgetSettings,
    RunSettings,
    build_root_runnable_config,
    child_runnable_config,
    read_run_context,
)
from base_harness.types import AgentName, ThreadId

THREAD = ThreadId("thread-config")
RUN_SETTINGS = RunSettings(run_label="nightly")


def root_config() -> RunnableConfig:
    return build_root_runnable_config(
        thread_id=THREAD,
        run_settings=RUN_SETTINGS,
        budget_settings=RunBudgetSettings(max_model_calls=1),
        recursion_limit=10,
    )


# ---- Root and child configs ----


def test_root_config_holds_the_thread_and_a_fresh_context() -> None:
    first_root = root_config()
    second_root = root_config()
    context = read_run_context(first_root)
    other_context = read_run_context(second_root)

    assert first_root == {
        "configurable": {"thread_id": THREAD, RUN_CONTEXT_KEY: context},
        "recursion_limit": 10,
    }
    assert context.thread_id == THREAD
    assert context.agent_path == ()
    assert context.run_settings is RUN_SETTINGS
    assert other_context.run_identifier != context.run_identifier
    assert other_context.budget is not context.budget

    context.budget.reserve_model_call(is_priced=True)
    with pytest.raises(ModelBudgetExceededError):
        context.budget.reserve_model_call(is_priced=True)


def test_child_extends_the_path_and_keeps_thread_and_ledger() -> None:
    root = root_config()
    child = child_runnable_config(root, agent_name=AgentName("supervisor"), recursion_limit=7)
    child_before: RunnableConfig = {**child, "configurable": dict(child["configurable"])}

    grandchild = child_runnable_config(child, agent_name=AgentName("analyst"), recursion_limit=5)
    grandchild_context = read_run_context(grandchild)

    assert grandchild_context.agent_path == ("supervisor", "analyst")
    assert grandchild["configurable"]["thread_id"] == THREAD
    assert grandchild_context.thread_id == THREAD
    assert grandchild_context.budget is read_run_context(root).budget
    assert grandchild["recursion_limit"] == 5
    assert child == child_before


# ---- Invalid configs ----


def test_missing_context_raises() -> None:
    with pytest.raises(ConfigurationError, match="carries no base_harness run context"):
        read_run_context(RunnableConfig(configurable={"thread_id": THREAD}))


def test_changed_thread_id_raises() -> None:
    root = root_config()
    changed = RunnableConfig(
        configurable={**root["configurable"], "thread_id": ThreadId("thread-other")}
    )

    with pytest.raises(ConfigurationError, match="thread_id was changed"):
        read_run_context(changed)
