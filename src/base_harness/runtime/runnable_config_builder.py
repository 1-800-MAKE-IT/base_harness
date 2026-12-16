"""Builds the root ``RunnableConfig`` of a run and derives child configs without mutation.

Contract
--------
Public names:
- ``build_root_runnable_config(*, thread_id, run_settings, run_identifier=None,
  recursion_limit, tags=(), metadata=None) -> RunnableConfig``: a new dict holding
  ``configurable`` (thread id, run settings, run identifier, and empty agent and
  invocation paths), ``recursion_limit``, ``tags`` (a new list) and ``metadata`` (a new
  dict; ``None`` means none). ``run_settings`` is required (pass ``RunSettings()`` for no
  overrides); ``run_identifier=None`` means a fresh ``new_run_identifier()``. The result
  is checked with ``read_run_context``, so the root follows the same rules as every
  reader.
- ``derive_child_runnable_config(parent, *, child_agent_name, invocation_identifier,
  recursion_limit, thread_id=None) -> RunnableConfig``: a **new** dict (with a new
  ``configurable`` and new ``tags`` and ``metadata`` containers) that copies every key
  of ``parent`` (LangGraph's internal keys included), appends ``child_agent_name`` to
  the agent path and ``invocation_identifier`` to the invocation path, and sets the
  child graph's own ``recursion_limit`` (required: each graph has its own budget, never
  the parent's). ``thread_id`` exists only to assert the invariant: a differing value
  raises ``ThreadIdMutationError``.
- ``assert_same_thread(parent, child) -> None``: raises ``ThreadIdMutationError`` when the
  two configs' thread ids differ.

Errors:
- ``RunContextError``: a ``recursion_limit`` that is not an integer of at least 1;
  ``tags`` that is not a tuple of strings; ``metadata`` that is not a mapping of strings
  to strings; an empty or mistyped id or run settings (``read_run_context`` rules); a
  parent (or, in ``assert_same_thread``, either config) that is not a valid run config.
- ``ThreadIdMutationError``: a caller tried to change the thread id.

Invariants: no function here mutates its arguments; ``thread_id`` is identical for every
agent in a run, at any depth.

This module does NOT invoke graphs and does NOT read agent settings.
"""

from collections.abc import Mapping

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
    tags: tuple[str, ...] = (),
    metadata: Mapping[str, str] | None = None,
) -> RunnableConfig:
    """Return the root config of a run: the entry point of the config cascade.

    Raises:
        RunContextError: An argument is empty or mistyped (see the module contract).
    """
    _check_recursion_limit(recursion_limit)
    _check_tags(tags)
    _check_metadata(metadata)

    if run_identifier is None:
        run_identifier = new_run_identifier()

    root = RunnableConfig(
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

    read_run_context(root)

    return root


# ---- Child configs ----


def derive_child_runnable_config(
    parent: RunnableConfig,
    *,
    child_agent_name: AgentName,
    invocation_identifier: InvocationIdentifier,
    recursion_limit: int,
    thread_id: ThreadId | None = None,
) -> RunnableConfig:
    """Return a new config for a nested agent invocation; ``parent`` is never changed.

    Raises:
        RunContextError: ``parent`` is not a valid run config, or ``recursion_limit`` is
            not an integer of at least 1.
        ThreadIdMutationError: ``thread_id`` differs from the parent's.
    """
    parent_context = read_run_context(parent)
    _check_recursion_limit(recursion_limit)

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
    child["recursion_limit"] = recursion_limit

    if "tags" in parent:
        child["tags"] = list(parent["tags"])

    if "metadata" in parent:
        child["metadata"] = dict(parent["metadata"])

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


# ---- Argument checks ----


def _check_recursion_limit(recursion_limit: object) -> None:
    """Raise ``RunContextError`` unless the recursion limit is an integer of at least 1."""
    if (
        isinstance(recursion_limit, bool)
        or not isinstance(recursion_limit, int)
        or recursion_limit < 1
    ):
        raise RunContextError(
            f"recursion_limit must be an integer of at least 1, not {recursion_limit!r}.",
            hint="Set each graph's recursion limit (supersteps per invocation) explicitly.",
        )


def _check_tags(tags: object) -> None:
    """Raise ``RunContextError`` unless ``tags`` is a tuple of strings."""
    if not isinstance(tags, tuple) or not all(isinstance(tag, str) for tag in tags):
        raise RunContextError(
            f"tags must be a tuple of strings, not {tags!r}.",
            hint='Pass tags as a tuple, for example `tags=("sales",)`.',
        )


def _check_metadata(metadata: object) -> None:
    """Raise ``RunContextError`` unless ``metadata`` is ``None`` or maps strings to strings."""
    if metadata is None:
        return

    is_string_mapping = isinstance(metadata, Mapping) and all(
        isinstance(key, str) and isinstance(value, str) for key, value in metadata.items()
    )

    if not is_string_mapping:
        raise RunContextError(
            f"metadata must map strings to strings, not {metadata!r}.",
            hint="Pass string values only: LangGraph copies metadata into checkpoints.",
        )
