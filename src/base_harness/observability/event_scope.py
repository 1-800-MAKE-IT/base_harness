"""``EventScope``: which thread, run and agent path an observability event belongs to.

Contract
--------
Public names:
- ``EventScope``: a frozen, slotted dataclass with three required fields:
  - ``thread_id: ThreadId``: the LangGraph thread of the run (the same for every agent
    in a run);
  - ``run_identifier: RunIdentifier``: the run;
  - ``agent_path: tuple[AgentName, ...]``: the nested agents, outermost first; never
    empty, because only agents emit events.

Inputs and outputs: emitters build a scope for every event (``agent_events.py`` and
``call_events.py``); sinks read it.

Invariants: instances are immutable and hashable; the path is a tuple, never a list.
It lives in its own module because the event modules import it and ``events.py``
imports the event modules, so placing it in ``events.py`` would form an import cycle.

This module does NOT read ``RunnableConfig`` and does NOT know about events or sinks;
it raises nothing.
"""

from dataclasses import dataclass

from base_harness.types import AgentName, RunIdentifier, ThreadId


@dataclass(frozen=True, slots=True)
class EventScope:
    """The thread, run and agent path that an event belongs to."""

    thread_id: ThreadId
    run_identifier: RunIdentifier
    agent_path: tuple[AgentName, ...]
