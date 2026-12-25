"""The definition of a tool: a pure function with its arguments and configuration models.

Contract
--------
The brief's rule: a tool is a pure function. It is registered once, bound to an agent by
name from the agent's YAML, and gets its own configuration object from that YAML (or
from the composition root for run-time values such as a database path).

Public names:
- ``NoConfiguration(HarnessSettings)``: the configuration model of a tool that needs
  none. It has no fields.
- ``ToolDefinition[ArgumentsT: HarnessDataModel, ConfigurationT: HarnessSettings]``: a frozen,
  slotted dataclass ``{name, description, arguments_model, configuration_model,
  function}``. A name that breaks the tool-name rule raises ``ConfigurationError``.
  - ``function`` has the signature ``(arguments, configuration)``, always. A tool
    without configuration declares ``configuration_model=NoConfiguration`` and ignores
    the argument.
  - ``function`` returns the text for the model, directly or as an awaitable (an
    ``async def`` function). It raises ``ToolExecutionError`` (which is recoverable)
    for failures the model can act on; any other exception ends the run.
- ``tool_parameter_for(name, description, arguments_model) -> ToolParam``: the tool's
  entry in the API's ``tools`` list, ``{"name", "description", "input_schema"}``, with
  ``input_schema = arguments_model.model_json_schema()`` (L7: Pydantic writes the
  schema).

Invariants:
- A definition is an immutable value; registering it (``tool_registry.py``) and binding
  it to a configuration (``tool_binding.py``) never change it.

This module does NOT validate arguments (``validation_feedback.py``), register tools
(``tool_registry.py``), bind configurations (``tool_binding.py``) or run functions
(``agent_tool.py``).
"""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from anthropic.types import ToolParam
from pydantic import BaseModel

from base_harness.config import HarnessDataModel, HarnessSettings
from base_harness.types import ToolName, validate_tool_name

# ---- Configuration of a tool that needs none ----


class NoConfiguration(HarnessSettings):
    """The configuration model of a tool that needs none."""


# ---- Definition ----


@dataclass(frozen=True, slots=True)
class ToolDefinition[ArgumentsT: HarnessDataModel, ConfigurationT: HarnessSettings]:
    """A registered pure function, with the models of its arguments and configuration."""

    name: ToolName
    description: str
    arguments_model: type[ArgumentsT]
    configuration_model: type[ConfigurationT]
    function: Callable[[ArgumentsT, ConfigurationT], str | Awaitable[str]]

    def __post_init__(self) -> None:
        """Check the name where it is written, not in the YAML that uses it."""
        validate_tool_name(self.name)


# ---- API tool parameter ----


def tool_parameter_for(
    name: ToolName,
    description: str,
    arguments_model: type[BaseModel],
) -> ToolParam:
    """Return the tool's entry in the API's ``tools`` list, its schema written by Pydantic."""
    return {
        "name": name,
        "description": description,
        "input_schema": arguments_model.model_json_schema(),
    }
