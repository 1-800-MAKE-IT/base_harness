"""The ``emit_output`` tool: how every agent hands in its final, Pydantic-validated answer.

Contract
--------
Public names:
- ``EMIT_OUTPUT_TOOL_NAME``: ``ToolName("emit_output")``, the one spelling of the name;
  no other tool of an agent may use it.
- ``EMIT_OUTPUT_DESCRIPTION``: the tool's fixed description, telling the model to call
  it alone, exactly once, with arguments that match the schema exactly.
- ``emit_output_tool_parameter(output_model) -> ToolParam``:
  ``tool_parameter_for(EMIT_OUTPUT_TOOL_NAME, EMIT_OUTPUT_DESCRIPTION, output_model)``,
  so the input schema is the output model's JSON schema.

Inputs and outputs: ``AgentLoop`` puts this parameter last in the agent's tool list; the
tools node validates the call's arguments against the same ``output_model``.

This module does NOT validate outputs (``tools_node.py`` does, with
``validate_tool_arguments``).
"""

from typing import Final

from anthropic.types import ToolParam
from pydantic import BaseModel

from base_harness.tools import tool_parameter_for
from base_harness.types import ToolName

EMIT_OUTPUT_TOOL_NAME: Final = ToolName("emit_output")

EMIT_OUTPUT_DESCRIPTION: Final = (
    "Submit your final answer. Call this alone, exactly once, when the task is complete. "
    "The arguments must match the schema exactly."
)

# ---- Tool parameter ----


def emit_output_tool_parameter(output_model: type[BaseModel]) -> ToolParam:
    """Return the ``emit_output`` entry of the API's ``tools`` list for ``output_model``."""
    return tool_parameter_for(EMIT_OUTPUT_TOOL_NAME, EMIT_OUTPUT_DESCRIPTION, output_model)
