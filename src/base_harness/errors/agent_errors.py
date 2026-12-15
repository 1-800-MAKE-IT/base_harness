"""Errors raised by agents, the gate, delegation and the run-context cascade.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``AgentError``: the base of this area (code ``agent.error``).
- ``AgentIterationLimitError``: ``max_model_calls`` or the LangGraph recursion limit
  was exceeded. It is ``recoverable_by_model``: a supervisor can retry with a smaller
  task.
- ``AgentConfigurationError``: the agent settings are inconsistent, for example a gate on
  a non-gated agent or an unknown output model name.
- ``GateError``: the gate verifier failed fatally.
- ``DelegationError``: a subagent failed in a way that must not be shown to the model.
- ``ThreadIdMutationError``: a caller tried to change the ``thread_id`` of a run.
- ``RunContextError``: the ``RunnableConfig`` lacks a ``thread_id`` or holds malformed
  run settings.

Every other class here is a setup or programming error (``recoverable_by_model`` is
False), so it propagates instead of becoming an error tool result.

This module does NOT run agents. The raisers live in ``base_harness.agents`` and
``base_harness.runtime``.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class AgentError(HarnessError):
    """An agent could not complete its run."""

    error_code = ErrorCode.AGENT_ERROR
    default_hint = "Check the agent settings and the trace log."


# ---- Run limits and agent settings ----


class AgentIterationLimitError(AgentError):
    """The agent exceeded ``max_model_calls`` or the LangGraph recursion limit."""

    error_code = ErrorCode.AGENT_ITERATION_LIMIT_EXCEEDED
    recoverable_by_model = True
    default_hint = (
        "Raise `max_model_calls` (or the recursion limit), or split the task into smaller tasks."
    )


class AgentConfigurationError(AgentError):
    """The agent settings are inconsistent (for example a gate on a non-gated agent)."""

    error_code = ErrorCode.AGENT_CONFIGURATION_INVALID
    default_hint = "Fix the agent settings named in the message."


# ---- Gates and delegation ----


class GateError(AgentError):
    """The gate verifier failed fatally."""

    error_code = ErrorCode.AGENT_GATE_FAILED
    default_hint = (
        "Check the verifier model settings and the gate prompt; the details name the cause."
    )


class DelegationError(AgentError):
    """A subagent failed in a way that must not be shown to the model."""

    error_code = ErrorCode.AGENT_DELEGATION_FAILED
    default_hint = "Check the subagent's settings and its entries in the trace log."


# ---- Run context ----


class ThreadIdMutationError(AgentError):
    """A caller tried to change the ``thread_id`` of a run."""

    error_code = ErrorCode.AGENT_THREAD_ID_MUTATION
    default_hint = (
        "Derive child configs with `derive_child_runnable_config` and never pass a "
        "different thread_id; every agent in a run shares one thread_id."
    )


class RunContextError(AgentError):
    """The ``RunnableConfig`` lacks a ``thread_id`` or holds malformed run settings."""

    error_code = ErrorCode.AGENT_RUN_CONTEXT_INVALID
    default_hint = (
        "Build the root config with `build_root_runnable_config`, which sets the "
        "thread_id and the run settings."
    )
