"""Unit tests for ``RunContext`` and ``read_run_context``.

Contract under test
-------------------
- ``read_run_context`` reads the thread id, run identifier, run settings and both paths
  from ``configurable``; ``event_scope()`` carries all four scope fields and
  ``current_agent_name`` is the innermost agent.
- ``current_agent_name`` raises ``RunContextError`` for an empty agent path.
- Every invalid config raises ``RunContextError`` with a hint showing how to build one:
  no (or a non-mapping) ``configurable``; a missing, empty or mistyped thread id or run
  identifier; missing or mistyped run settings; a missing or mistyped path; paths of
  different lengths.
"""

from collections.abc import Callable
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.errors import RunContextError
from base_harness.observability import EventScope
from base_harness.runtime import (
    AGENT_PATH_KEY,
    INVOCATION_PATH_KEY,
    RUN_IDENTIFIER_KEY,
    RUN_SETTINGS_KEY,
    THREAD_IDENTIFIER_KEY,
    RunSettings,
    read_run_context,
)
from base_harness.types import AgentName, InvocationIdentifier, RunIdentifier, ThreadId

RUN_SETTINGS = RunSettings(run_label="test")


def valid_configurable() -> dict[str, Any]:
    return {
        THREAD_IDENTIFIER_KEY: "thread-1",
        RUN_IDENTIFIER_KEY: "run-1",
        RUN_SETTINGS_KEY: RUN_SETTINGS,
        AGENT_PATH_KEY: ("supervisor", "analyst"),
        INVOCATION_PATH_KEY: ("s1", "a1"),
    }


def test_reads_the_context_and_builds_the_event_scope() -> None:
    context = read_run_context(RunnableConfig(configurable=valid_configurable()))

    assert context.run_settings is RUN_SETTINGS
    assert context.current_agent_name == "analyst"
    assert context.event_scope() == EventScope(
        thread_id=ThreadId("thread-1"),
        run_identifier=RunIdentifier("run-1"),
        agent_path=(AgentName("supervisor"), AgentName("analyst")),
        invocation_path=(InvocationIdentifier("s1"), InvocationIdentifier("a1")),
    )


def test_empty_agent_path_has_no_current_agent() -> None:
    configurable = valid_configurable() | {AGENT_PATH_KEY: (), INVOCATION_PATH_KEY: ()}
    context = read_run_context(RunnableConfig(configurable=configurable))

    with pytest.raises(RunContextError, match="empty agent path"):
        _ = context.current_agent_name


def replaced(key: str, value: object) -> Callable[[dict[str, Any]], None]:
    def change(configurable: dict[str, Any]) -> None:
        configurable[key] = value

    return change


def removed(key: str) -> Callable[[dict[str, Any]], None]:
    def change(configurable: dict[str, Any]) -> None:
        del configurable[key]

    return change


@pytest.mark.parametrize(
    "change",
    [
        removed(THREAD_IDENTIFIER_KEY),
        replaced(THREAD_IDENTIFIER_KEY, ""),
        replaced(THREAD_IDENTIFIER_KEY, 7),
        removed(RUN_IDENTIFIER_KEY),
        replaced(RUN_IDENTIFIER_KEY, 7),
        removed(RUN_SETTINGS_KEY),
        replaced(RUN_SETTINGS_KEY, {"run_label": "test"}),
        removed(AGENT_PATH_KEY),
        replaced(AGENT_PATH_KEY, ["supervisor", "analyst"]),
        replaced(INVOCATION_PATH_KEY, ("s1", 2)),
        replaced(INVOCATION_PATH_KEY, ("s1",)),
    ],
)
def test_invalid_configurable_raises_with_a_building_hint(
    change: Callable[[dict[str, Any]], None],
) -> None:
    configurable = valid_configurable()
    change(configurable)

    with pytest.raises(RunContextError) as raised:
        read_run_context(RunnableConfig(configurable=configurable))

    assert raised.value.hint is not None
    assert "build_root_runnable_config" in raised.value.hint


@pytest.mark.parametrize("config", [{}, {"configurable": "not a mapping"}])
def test_missing_configurable_raises(config: dict[str, object]) -> None:
    with pytest.raises(RunContextError, match="configurable"):
        read_run_context(config)  # type: ignore[arg-type]  # malformed on purpose
