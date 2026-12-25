"""Errors raised by agents.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``AgentError``: the base of this area (code ``agent.error``).
- ``AgentIterationLimitError``: the agent reached its ``max_model_calls``. It is
  ``recoverable_by_model``: a supervisor can retry with a smaller task, so its hint
  speaks to the supervisor first and to the developer second.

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
    """The agent reached its ``max_model_calls`` before it handed in an answer."""

    error_code = ErrorCode.AGENT_ITERATION_LIMIT_EXCEEDED
    recoverable_by_model = True
    default_hint = "Give a smaller task, or raise `max_model_calls` in the agent's settings."
