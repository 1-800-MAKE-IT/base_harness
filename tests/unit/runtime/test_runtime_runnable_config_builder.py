"""Unit tests for building root configs, deriving child configs and asserting one thread.

Functions: ``build_root_runnable_config``, ``derive_child_runnable_config`` and
``assert_same_thread``.

Contract under test
-------------------
- The root config holds the thread id, run settings, run identifier and empty paths in
  ``configurable``, plus ``recursion_limit``, ``tags`` and ``metadata``; a missing run
  identifier becomes a fresh one. An empty id, mistyped run settings, a recursion limit
  that is not an integer of at least 1, a string ``tags`` or non-string metadata values
  raise ``RunContextError``.
- Derivation through three levels appends each agent name and invocation identifier,
  keeps the thread id, sets each child's own ``recursion_limit``, returns new dicts
  (config, ``configurable``, ``tags``, ``metadata``) and never mutates the parent (deep
  equality before and after).
- A differing ``thread_id`` raises ``ThreadIdMutationError``; an invalid parent or a
  child recursion limit below 1 raises ``RunContextError``. ``assert_same_thread``
  raises ``ThreadIdMutationError`` only when the thread ids differ.
"""

import copy
import re

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.errors import RunContextError, ThreadIdMutationError
from base_harness.runtime import (
    AGENT_PATH_KEY,
    INVOCATION_PATH_KEY,
    RUN_IDENTIFIER_KEY,
    RUN_SETTINGS_KEY,
    THREAD_IDENTIFIER_KEY,
    RunSettings,
    assert_same_thread,
    build_root_runnable_config,
    derive_child_runnable_config,
    read_run_context,
)
from base_harness.types import AgentName, InvocationIdentifier, RunIdentifier, ThreadId

RUN_SETTINGS = RunSettings(run_label="test")


def root_config() -> RunnableConfig:
    return build_root_runnable_config(
        thread_id=ThreadId("thread-1"),
        run_settings=RUN_SETTINGS,
        run_identifier=RunIdentifier("run-1"),
        recursion_limit=40,
        tags=("sales",),
        metadata={"origin": "test"},
    )


def child_of(
    parent: RunnableConfig,
    name: str,
    recursion_limit: int = 10,
    thread_id: ThreadId | None = None,
) -> RunnableConfig:
    return derive_child_runnable_config(
        parent,
        child_agent_name=AgentName(name),
        invocation_identifier=InvocationIdentifier(f"{name}-invocation"),
        recursion_limit=recursion_limit,
        thread_id=thread_id,
    )


def test_root_config_holds_the_run_values() -> None:
    assert root_config() == {
        "configurable": {
            THREAD_IDENTIFIER_KEY: "thread-1",
            RUN_SETTINGS_KEY: RUN_SETTINGS,
            RUN_IDENTIFIER_KEY: "run-1",
            AGENT_PATH_KEY: (),
            INVOCATION_PATH_KEY: (),
        },
        "recursion_limit": 40,
        "tags": ["sales"],
        "metadata": {"origin": "test"},
    }


def test_missing_run_identifier_becomes_a_fresh_one() -> None:
    def fresh() -> str:
        config = build_root_runnable_config(
            thread_id=ThreadId("t"), run_settings=RunSettings(), recursion_limit=5
        )
        return str(config["configurable"][RUN_IDENTIFIER_KEY])

    first, second = fresh(), fresh()

    assert re.fullmatch(r"[0-9a-f]{32}", first)
    assert first != second


@pytest.mark.parametrize(
    "invalid_argument",
    [
        {"thread_id": ""},
        {"run_identifier": ""},
        {"run_settings": {"run_label": "test"}},
        {"recursion_limit": 0},
        {"recursion_limit": True},
        {"tags": "sales"},
        {"metadata": {"attempt": 1}},
    ],
)
def test_invalid_root_arguments_raise(invalid_argument: dict[str, object]) -> None:
    arguments: dict[str, object] = {
        "thread_id": "t",
        "run_settings": RunSettings(),
        "recursion_limit": 5,
        **invalid_argument,
    }

    with pytest.raises(RunContextError):
        build_root_runnable_config(**arguments)  # type: ignore[arg-type]  # wrong on purpose


def test_three_levels_extend_both_paths_without_mutating_parents() -> None:
    root = root_config()
    root_before = copy.deepcopy(root)
    supervisor = child_of(root, "supervisor", recursion_limit=30)
    supervisor_before = copy.deepcopy(supervisor)
    analyst = child_of(supervisor, "analyst", recursion_limit=12)
    analyst_before = copy.deepcopy(analyst)
    fact_checker = child_of(analyst, "fact_checker", recursion_limit=6)

    context = read_run_context(fact_checker)
    assert context.thread_id == "thread-1"
    assert context.run_identifier == "run-1"
    assert context.run_settings is RUN_SETTINGS
    assert context.agent_path == ("supervisor", "analyst", "fact_checker")
    assert context.invocation_path == (
        "supervisor-invocation",
        "analyst-invocation",
        "fact_checker-invocation",
    )
    assert [config["recursion_limit"] for config in (supervisor, analyst, fact_checker)] == [
        30,
        12,
        6,
    ]
    assert (root, supervisor, analyst) == (root_before, supervisor_before, analyst_before)


def test_children_get_new_containers() -> None:
    root = root_config()
    child = child_of(root, "analyst")

    child["tags"].append("child-only")
    child["metadata"]["child"] = "only"

    assert child is not root
    assert child["configurable"] is not root["configurable"]
    assert root["tags"] == ["sales"]
    assert root["metadata"] == {"origin": "test"}


def test_a_different_thread_id_raises_and_the_same_passes() -> None:
    root = root_config()

    with pytest.raises(ThreadIdMutationError):
        child_of(root, "analyst", thread_id=ThreadId("thread-2"))

    child = child_of(root, "analyst", thread_id=ThreadId("thread-1"))
    assert read_run_context(child).thread_id == "thread-1"


@pytest.mark.parametrize(
    ("parent", "recursion_limit"),
    [(RunnableConfig(configurable={THREAD_IDENTIFIER_KEY: "t"}), 10), (root_config(), 0)],
    ids=["invalid-parent", "recursion-limit-below-one"],
)
def test_invalid_derivation_raises_run_context_error(
    parent: RunnableConfig, recursion_limit: int
) -> None:
    with pytest.raises(RunContextError):
        child_of(parent, "analyst", recursion_limit=recursion_limit)


def test_assert_same_thread_compares_thread_ids() -> None:
    root = root_config()
    other_thread = build_root_runnable_config(
        thread_id=ThreadId("thread-2"), run_settings=RUN_SETTINGS, recursion_limit=5
    )

    assert_same_thread(root, child_of(root, "analyst"))

    with pytest.raises(ThreadIdMutationError):
        assert_same_thread(root, other_thread)
