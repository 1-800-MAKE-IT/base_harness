"""Errors raised by agents.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``AgentError``: the base of this area (code ``agent.error``).
- ``AgentIterationLimitError``: ``max_model_calls`` or the LangGraph recursion limit
  was exceeded. It is ``recoverable_by_model``: a supervisor can retry with a smaller
  task.

This module does NOT run agents. The raisers live in ``base_harness.agents``.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class AgentError(HarnessError):
    """An agent could not complete its run."""

    error_code = ErrorCode.AGENT_ERROR
    default_hint = "Check the agent settings and the trace log."


# ---- Run limits ----


class AgentIterationLimitError(AgentError):
    """The agent exceeded ``max_model_calls`` or the LangGraph recursion limit."""

    error_code = ErrorCode.AGENT_ITERATION_LIMIT_EXCEEDED
    recoverable_by_model = True
    default_hint = (
        "Raise `max_model_calls` (or the recursion limit), or split the task into smaller tasks."
    )
