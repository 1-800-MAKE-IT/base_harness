"""``EventScope``: which run, thread, agent and invocation an observability event belongs to.

Contract
--------
Public names:
- ``EventScope``: a frozen, slotted dataclass with four fields:
  - ``thread_id: ThreadId | None``: the LangGraph thread of the run (constant for every
    agent in a run); ``None`` outside a run.
  - ``run_identifier: RunIdentifier | None``: the run; ``None`` outside a run.
  - ``agent_path: tuple[AgentName, ...]``: the nested agents, outermost first.
  - ``invocation_path: tuple[InvocationIdentifier, ...]``: one invocation identifier per
    entry of ``agent_path`` (the same length), so two runs of the same agent in one run
    have distinct invocation paths even though their agent paths are equal.
- ``EventScope.unscoped() -> EventScope`` (classmethod): ``None`` ids and empty paths,
  for work outside any run (unit tests and other code that emits no run events).

Inputs and outputs: scopes are built inside runs by ``runtime.RunContext.event_scope()``
and attached to every event (``events.py``); sinks read them.

Errors: ``__post_init__`` raises ``ValueError`` when the two paths differ in length (a
programming error in the code that built the scope; the contract names ``ValueError``).

Invariants:
- Instances are immutable and hashable; the paths are tuples, never lists.

This module does NOT read ``RunnableConfig`` (``runtime.run_context`` does) and does
NOT know about events or sinks.
"""

from dataclasses import dataclass

from base_harness.types import AgentName, InvocationIdentifier, RunIdentifier, ThreadId


@dataclass(frozen=True, slots=True)
class EventScope:
    """The run, thread, agent path and invocation path that an event belongs to."""

    thread_id: ThreadId | None
    run_identifier: RunIdentifier | None
    agent_path: tuple[AgentName, ...]
    invocation_path: tuple[InvocationIdentifier, ...]

    def __post_init__(self) -> None:
        if len(self.invocation_path) != len(self.agent_path):
            raise ValueError(
                "EventScope.invocation_path must have one entry per agent_path entry "
                f"(agent_path has {len(self.agent_path)}, invocation_path has "
                f"{len(self.invocation_path)}); build scopes with RunContext.event_scope()."
            )

    # ---- Construction outside a run ----

    @classmethod
    def unscoped(cls) -> "EventScope":
        """Return a scope with no thread, no run and empty paths (work outside a run)."""
        return cls(thread_id=None, run_identifier=None, agent_path=(), invocation_path=())
