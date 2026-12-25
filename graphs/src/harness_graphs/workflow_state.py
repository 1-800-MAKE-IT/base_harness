"""``SalesAnalysisState``: what the three stages of the workflow pass to each other.

Contract
--------
Public names:
- ``SalesAnalysisState``: the user's ``question``, then one key per stage (``plan``,
  ``analysis``, ``report``), each ``None`` until its stage has run and then the stage
  agent's output as plain JSON, so any checkpointer can store it.
- ``initial_state(question) -> SalesAnalysisState``: the input of a new run.

Each agent keeps its own messages in its own graph state; none of them reach this one.
"""

from typing import TypedDict


class SalesAnalysisState(TypedDict):
    """The parent graph's state: the question and each stage's output."""

    question: str
    plan: dict[str, object] | None
    analysis: dict[str, object] | None
    report: dict[str, object] | None


def initial_state(question: str) -> SalesAnalysisState:
    """Return the state a run starts from."""
    return SalesAnalysisState(question=question, plan=None, analysis=None, report=None)
