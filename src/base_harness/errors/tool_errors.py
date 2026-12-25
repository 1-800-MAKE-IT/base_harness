"""Errors raised by the tool system: registry and execution.

Contract
--------
Public names (all ``HarnessError`` subclasses; each sets only ``error_code``,
``default_hint`` and, when True, ``recoverable_by_model``):
- ``ToolError``: the base of this area (code ``tool.error``), raised itself when a tool
  function returns something other than text.
- ``ToolNotRegisteredError``: no registered tool has the requested name.
- ``DuplicateToolError``: two tools of a registry or an agent share one name.
- ``ToolExecutionError``: a tool function raised.

The raisers live in ``base_harness.tools``. ``ToolExecutionError`` is
``recoverable_by_model``: it becomes an error tool result instead of ending the run.

This module does NOT register, bind or run tools.
"""

from base_harness.errors.base_error import HarnessError
from base_harness.errors.error_codes import ErrorCode

# ---- Area base ----


class ToolError(HarnessError):
    """A tool could not be used."""

    error_code = ErrorCode.TOOL_ERROR
    default_hint = "Check the tool name and its entry in the agent's tools list."


# ---- Registration ----


class ToolNotRegisteredError(ToolError):
    """No registered tool has the requested name."""

    error_code = ErrorCode.TOOL_NOT_REGISTERED
    default_hint = (
        "Check the tool name, or pass its definition to `open_harness(tool_definitions=...)`."
    )


class DuplicateToolError(ToolError):
    """Two tools of a registry or an agent share one name."""

    error_code = ErrorCode.TOOL_DUPLICATE
    default_hint = "Give every tool a unique name."


# ---- Execution (recoverable by the model) ----


class ToolExecutionError(ToolError):
    """A tool function raised an exception."""

    error_code = ErrorCode.TOOL_EXECUTION_FAILED
    recoverable_by_model = True
    default_hint = "Fix the arguments or try another approach, then call the tool again."
