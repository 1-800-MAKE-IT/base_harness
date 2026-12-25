"""Tools: pure functions registered once, bound to agents by name, and run by the executor.

Contract
--------
The brief's rule: a tool is a pure function. It is registered once, bound to an agent by
name from the agent's YAML, and gets its own configuration object from that YAML (or
from the composition root for run-time values). Tool arguments are validated strictly,
and invalid arguments go back to the model as feedback (the one self-healing rule);
recoverable tool failures also go back to the model, and everything else crashes.

This package re-exports exactly, from its modules:
- ``tool_definition.py``: ``NoConfiguration``, ``ToolDefinition`` and
  ``tool_parameter_for``.
- ``tool_registry.py``: ``ToolRegistry``.
- ``agent_tool.py``: ``ToolOutcome``, ``AgentTool`` (Protocol), ``BoundTool`` and
  ``outcome_for_recoverable_error``.
- ``validation_feedback.py``: ``validate_tool_arguments``.
- ``tool_binding.py``: ``ToolBindingSettings`` and ``bind_tools``.
- ``tool_executor.py``: ``execute_tool_calls``.

Layering: layer 3. It imports ``errors``, ``types``, ``config``, ``observability``,
``langchain_core`` (``RunnableConfig``), ``anthropic.types`` and ``pydantic``.

This package does NOT ship tools (``tool_library`` does) and does NOT build messages or
run the agent loop (``agents`` does).
"""

from base_harness.tools.agent_tool import (
    AgentTool,
    BoundTool,
    ToolOutcome,
    outcome_for_recoverable_error,
)
from base_harness.tools.tool_binding import ToolBindingSettings, bind_tools
from base_harness.tools.tool_definition import NoConfiguration, ToolDefinition, tool_parameter_for
from base_harness.tools.tool_executor import execute_tool_calls
from base_harness.tools.tool_registry import ToolRegistry
from base_harness.tools.validation_feedback import validate_tool_arguments

__all__ = [
    "AgentTool",
    "BoundTool",
    "NoConfiguration",
    "ToolBindingSettings",
    "ToolDefinition",
    "ToolOutcome",
    "ToolRegistry",
    "bind_tools",
    "execute_tool_calls",
    "outcome_for_recoverable_error",
    "tool_parameter_for",
    "validate_tool_arguments",
]
