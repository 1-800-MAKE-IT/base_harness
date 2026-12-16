"""Builds the root ``RunnableConfig`` of a run and derives child configs without mutation.

Contract
--------
Public names:
- ``build_root_runnable_config(*, thread_id, run_settings, run_identifier=None,
  recursion_limit, tags=(), metadata=None) -> RunnableConfig``: a new dict holding
  ``configurable`` (thread id, run settings, run identifier, and empty agent and
  invocation paths), ``recursion_limit``, ``tags`` (a new list) and ``metadata`` (a new
  dict; ``None`` means none). ``run_settings`` is required (pass ``RunSettings()`` for no
  overrides); ``run_identifier=None`` means a fresh ``new_run_identifier()``.
- ``derive_child_runnable_config(parent, *, child_agent_name, invocation_identifier,
  recursion_limit=None, thread_id=None) -> RunnableConfig``: a **new** dict (with a new
  ``configurable`` and new ``tags`` and ``metadata`` containers) that copies every key
  of ``parent`` (LangGraph's internal keys included), appends ``child_agent_name`` to
  the agent path and ``invocation_identifier`` to the invocation path, and sets
  ``recursion_limit`` when given (otherwise the parent's applies). ``thread_id`` exists
  only to assert the invariant: a differing value raises ``ThreadIdMutationError``.
- ``assert_same_thread(parent, child) -> None``: raises ``ThreadIdMutationError`` when the
  two configs' thread ids differ.

Errors:
- ``RunContextError``: an empty root ``thread_id``; a ``recursion_limit`` below 1; a
  parent (or, in ``assert_same_thread``, either config) that is not a valid run config
  (``read_run_context`` rules).
- ``ThreadIdMutationError``: a caller tried to change the thread id.

Invariants: no function here mutates its arguments; ``thread_id`` is identical for every
agent in a run, at any depth.

This module does NOT invoke graphs and does NOT read agent settings.
"""

from collections.abc import Mapping, Sequence

from langchain_core.runnables import RunnableConfig

from base_harness.errors import RunContextError, ThreadIdMutationError
from base_harness.runtime.run_context import read_run_context
from base_harness.runtime.run_settings import RunSettings
from base_harness.runtime.runnable_config_keys import (
    AGENT_PATH_KEY,
    INVOCATION_PATH_KEY,
    RUN_IDENTIFIER_KEY,
    RUN_SETTINGS_KEY,
    THREAD_IDENTIFIER_KEY,
)
from base_harness.types import (
    AgentName,
    InvocationIdentifier,
    RunIdentifier,
    ThreadId,
    new_run_identifier,
)

# ---- Root config ----


def build_root_runnable_config(
    *,
    thread_id: ThreadId,
    run_settings: RunSettings,
    run_identifier: RunIdentifier | None = None,
    recursion_limit: int,
    tags: Sequence[str] = (),
    metadata: Mapping[str, str] | None = None,
) -> RunnableConfig:
    """Return the root config of a run: the entry point of the config cascade.

    Raises:
        RunContextError: ``thread_id`` is empty or ``recursion_limit`` is below 1.
    """
    if not thread_id:
        raise RunContextError("The thread_id of a run must not be empty.")

    _check_recursion_limit(recursion_limit)

    if run_identifier is None:
        run_identifier = new_run_identifier()

    return RunnableConfig(
        configurable={
            THREAD_IDENTIFIER_KEY: thread_id,
            RUN_SETTINGS_KEY: run_settings,
            RUN_IDENTIFIER_KEY: run_identifier,
            AGENT_PATH_KEY: (),
            INVOCATION_PATH_KEY: (),
        },
        recursion_limit=recursion_limit,
        tags=list(tags),
        metadata=dict(metadata) if metadata is not None else {},
    )


# ---- Child configs ----


def derive_child_runnable_config(
    parent: RunnableConfig,
    *,
    child_agent_name: AgentName,
    invocation_identifier: InvocationIdentifier,
    recursion_limit: int | None = None,
    thread_id: ThreadId | None = None,
) -> RunnableConfig:
    """Return a new config for a nested agent invocation; ``parent`` is never changed.

    Raises:
        RunContextError: ``parent`` is not a valid run config.
        ThreadIdMutationError: ``thread_id`` differs from the parent's.
    """
    parent_context = read_run_context(parent)

    if thread_id is not None and thread_id != parent_context.thread_id:
        raise ThreadIdMutationError(
            "A child config cannot change the thread_id of its run.",
            details={"agent_path": "/".join((*parent_context.agent_path, child_agent_name))},
        )

    child = RunnableConfig(**parent)

    child["configurable"] = {
        **parent["configurable"],
        AGENT_PATH_KEY: (*parent_context.agent_path, child_agent_name),
        INVOCATION_PATH_KEY: (*parent_context.invocation_path, invocation_identifier),
    }

    if "tags" in parent:
        child["tags"] = list(parent["tags"])

    if "metadata" in parent:
        child["metadata"] = dict(parent["metadata"])

    if recursion_limit is not None:
        _check_recursion_limit(recursion_limit)
        child["recursion_limit"] = recursion_limit

    return child


def assert_same_thread(parent: RunnableConfig, child: RunnableConfig) -> None:
    """Raise ``ThreadIdMutationError`` when ``child`` runs on a different thread.

    Raises:
        RunContextError: Either config is not a valid run config.
        ThreadIdMutationError: The thread ids differ.
    """
    parent_thread_id = read_run_context(parent).thread_id
    child_thread_id = read_run_context(child).thread_id

    if child_thread_id != parent_thread_id:
        raise ThreadIdMutationError("A child config runs on a different thread than its parent.")


def _check_recursion_limit(recursion_limit: int) -> None:
    """Raise ``RunContextError`` for a recursion limit below 1."""
    if recursion_limit < 1:
        raise RunContextError(
            f"recursion_limit must be at least 1, not {recursion_limit}.",
            hint="Set the graph's recursion limit (supersteps per invocation) explicitly.",
        )
