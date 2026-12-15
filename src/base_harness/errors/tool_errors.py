"""Errors raised by the tool system: registry, binding, configuration and execution.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``ToolError``: the base of this area (code ``tool.error``).
- ``ToolNotRegisteredError``: no registered tool has the requested name.
- ``DuplicateToolError``: two tools share one name in a registry or toolset.
- ``ToolDefinitionError``: a tool specification is bad (signature, name or schema).
- ``ToolConfigurationError``: a tool's configuration fails validation.
- ``ToolExecutionError``: a tool function raised (used internally and in events).
- ``ToolTimeoutError``: a tool call exceeded its timeout (code ``tool.timeout``).
- ``ToolFailureLimitExceededError``: too many consecutive failed tool calls in one turn.

The raisers live in ``base_harness.tools``. ``ToolExecutionError``, ``ToolTimeoutError``
and ``ToolFailureLimitExceededError`` are ``recoverable_by_model``: inside a subagent they
become error tool results for the supervisor instead of ending the run.

This module does NOT register, bind or run tools.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class ToolError(HarnessError):
    """A tool could not be used."""

    error_code = ErrorCode.TOOL_ERROR
    default_hint = "Check the tool name and its entry in the agent's tools list."


# ---- Registration, definition and configuration ----


class ToolNotRegisteredError(ToolError):
    """No registered tool has the requested name."""

    error_code = ErrorCode.TOOL_NOT_REGISTERED
    default_hint = "Check the tool name against the registered tools, or register its module."


class DuplicateToolError(ToolError):
    """Two tools share one name in a registry or toolset."""

    error_code = ErrorCode.TOOL_DUPLICATE
    default_hint = "Give every tool a unique name; a registry or toolset holds each name once."


class ToolDefinitionError(ToolError):
    """A tool specification is bad (function signature, name or schema)."""

    error_code = ErrorCode.TOOL_DEFINITION_INVALID
    default_hint = (
        "A tool needs a valid name, a non-empty description and a function with the "
        "signature (arguments, configuration[, context])."
    )


class ToolConfigurationError(ToolError):
    """A tool's configuration fails validation against its configuration model."""

    error_code = ErrorCode.TOOL_CONFIGURATION_INVALID
    default_hint = "Fix the listed fields in the tool's `configuration` mapping in the agent YAML."


# ---- Execution (recoverable by the model) ----


class ToolExecutionError(ToolError):
    """A tool function raised an exception."""

    error_code = ErrorCode.TOOL_EXECUTION_FAILED
    recoverable_by_model = True
    default_hint = "Read the tool's exception in the details and the trace log."


class ToolTimeoutError(ToolError):
    """A tool call exceeded its timeout."""

    error_code = ErrorCode.TOOL_TIMEOUT
    recoverable_by_model = True
    default_hint = (
        "Raise `timeout_seconds` in the tool execution settings, or make the tool faster."
    )


class ToolFailureLimitExceededError(ToolError):
    """Too many consecutive tool calls failed in one turn."""

    error_code = ErrorCode.TOOL_FAILURE_LIMIT_EXCEEDED
    recoverable_by_model = True
    default_hint = (
        "Read the repeated tool failures in the trace log; fix the tool or prompt, or "
        "raise `max_consecutive_failures`."
    )
