"""``RunContext``: the run's thread, identifiers, agent paths and settings, read from a config.

Contract
--------
Public names:
- ``RunContext``: a frozen, slotted dataclass with ``thread_id: ThreadId``,
  ``run_identifier: RunIdentifier``, ``agent_path: tuple[AgentName, ...]``,
  ``invocation_path: tuple[InvocationIdentifier, ...]`` and ``run_settings:
  RunSettings``.
  - ``current_agent_name`` (property): the last entry of ``agent_path``;
    ``RunContextError`` when the path is empty (the config belongs to no agent yet).
  - ``event_scope() -> EventScope``: all four scope fields, for every emitted event.
- ``read_run_context(config: RunnableConfig) -> RunContext`` reads the values that
  ``build_root_runnable_config`` and ``derive_child_runnable_config`` place in
  ``config["configurable"]``.

Errors: ``read_run_context`` raises ``RunContextError``, with a hint showing how to build
a config, when ``configurable`` is missing or not a mapping; when ``thread_id`` or the
run identifier is missing or not a non-empty string; when the run settings are missing
or not a ``RunSettings``; when a path is missing or not a tuple of strings; or when the
two paths differ in length.

Invariants: a ``RunContext`` is immutable; reading never changes the config.

This module does NOT build or derive configs (``runnable_config_builder.py`` does).
"""

from collections.abc import Mapping
from dataclasses import dataclass

from langchain_core.runnables import RunnableConfig

from base_harness.errors import RunContextError
from base_harness.observability import EventScope
from base_harness.runtime.run_settings import RunSettings
from base_harness.runtime.runnable_config_keys import (
    AGENT_PATH_KEY,
    INVOCATION_PATH_KEY,
    RUN_IDENTIFIER_KEY,
    RUN_SETTINGS_KEY,
    THREAD_IDENTIFIER_KEY,
)
from base_harness.types import AgentName, InvocationIdentifier, RunIdentifier, ThreadId

_BUILD_HINT = (
    "Build the root config with `build_root_runnable_config(thread_id=..., "
    "run_settings=RunSettings(), recursion_limit=...)` and give each nested agent "
    "`derive_child_runnable_config(parent, child_agent_name=..., invocation_identifier=..., "
    "recursion_limit=...)`."
)

# ---- Run context ----


@dataclass(frozen=True, slots=True)
class RunContext:
    """The run-scoped values an agent reads from its ``RunnableConfig``."""

    thread_id: ThreadId
    run_identifier: RunIdentifier
    agent_path: tuple[AgentName, ...]
    invocation_path: tuple[InvocationIdentifier, ...]
    run_settings: RunSettings

    @property
    def current_agent_name(self) -> AgentName:
        """The innermost agent of the path.

        Raises:
            RunContextError: The agent path is empty.
        """
        if not self.agent_path:
            raise RunContextError(
                "The run context has an empty agent path, so there is no current agent.",
                hint="Read the run context from the config the agent's runner derived.",
            )

        return self.agent_path[-1]

    def event_scope(self) -> EventScope:
        """Return the scope that every event emitted in this context carries."""
        return EventScope(
            thread_id=self.thread_id,
            run_identifier=self.run_identifier,
            agent_path=self.agent_path,
            invocation_path=self.invocation_path,
        )


# ---- Reading a config ----


def read_run_context(config: RunnableConfig) -> RunContext:
    """Read and check the run context in ``config["configurable"]``.

    Raises:
        RunContextError: A value is missing or mistyped, or the paths differ in length.
    """
    configurable = config.get("configurable")
    if not isinstance(configurable, Mapping):
        raise _context_error("The config has no `configurable` mapping.")

    thread_id = _non_empty_string(configurable, THREAD_IDENTIFIER_KEY)
    run_identifier = _non_empty_string(configurable, RUN_IDENTIFIER_KEY)

    run_settings = configurable.get(RUN_SETTINGS_KEY)
    if not isinstance(run_settings, RunSettings):
        raise _context_error(f"`configurable[{RUN_SETTINGS_KEY!r}]` is not a RunSettings.")

    agent_path = _string_tuple(configurable, AGENT_PATH_KEY)
    invocation_path = _string_tuple(configurable, INVOCATION_PATH_KEY)
    if len(agent_path) != len(invocation_path):
        raise _context_error("The agent path and the invocation path differ in length.")

    return RunContext(
        thread_id=ThreadId(thread_id),
        run_identifier=RunIdentifier(run_identifier),
        agent_path=tuple(AgentName(name) for name in agent_path),
        invocation_path=tuple(InvocationIdentifier(entry) for entry in invocation_path),
        run_settings=run_settings,
    )


def _non_empty_string(configurable: Mapping[str, object], key: str) -> str:
    """The value under ``key`` when it is a non-empty string."""
    value = configurable.get(key)

    if not isinstance(value, str) or not value:
        raise _context_error(f"`configurable[{key!r}]` is missing or not a non-empty string.")

    return value


def _string_tuple(configurable: Mapping[str, object], key: str) -> tuple[str, ...]:
    """The value under ``key`` when it is a tuple of strings."""
    value = configurable.get(key)

    if not isinstance(value, tuple) or not all(isinstance(entry, str) for entry in value):
        raise _context_error(f"`configurable[{key!r}]` is missing or not a tuple of strings.")

    return value


def _context_error(problem: str) -> RunContextError:
    """A ``RunContextError`` for ``problem`` with the config-building hint."""
    return RunContextError(f"Invalid run context: {problem}", hint=_BUILD_HINT)
