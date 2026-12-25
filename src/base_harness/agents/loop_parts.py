"""``LoopParts``: everything the loop's nodes need, built once by ``AgentLoop``; and two helpers.

Contract
--------
Public names:
- ``LoopParts``: a frozen, slotted dataclass with
  - ``settings: AgentSettings``: the agent's settings;
  - ``output_model: type[BaseModel]``: validates ``emit_output`` and the final output;
  - ``system_prompt: RenderedPrompt``: the agent's rendered system prompt;
  - ``tools: Mapping[ToolName, AgentTool]``: the agent's tools by name (``emit_output``
    is not a tool here: the tools node handles it);
  - ``tool_parameters: tuple[ToolParam, ...]``: the API ``tools`` list, sorted by name,
    with ``emit_output`` last;
  - ``gate: Gate | None``: the verifier of a gated agent, otherwise ``None``;
  - ``dependencies: AgentDependencies``: the shared collaborators.
- ``scope_of(context: RunContext) -> EventScope``: the event scope of a run context,
  ``EventScope(context.thread_id, context.run_identifier, context.agent_path)``; every
  agent event uses it.
- ``effective_max_model_calls(settings, context) -> int``: the run's override of the
  agent's call cap when there is one, otherwise ``settings.max_model_calls``.

Invariants: immutable after construction; the nodes only read it.

This module does NOT build the parts (``agent_loop.py`` does) or define nodes.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from anthropic.types import ToolParam
from pydantic import BaseModel

from base_harness.agents.agent_dependencies import AgentDependencies
from base_harness.agents.agent_settings import AgentSettings
from base_harness.agents.gate import Gate
from base_harness.observability import EventScope
from base_harness.prompts import RenderedPrompt
from base_harness.runtime import RunContext
from base_harness.tools import AgentTool
from base_harness.types import AgentName, ToolName

# ---- Parts ----


@dataclass(frozen=True, slots=True)
class LoopParts:
    """What the loop's nodes read: settings, output model, prompt, tools, gate, collaborators."""

    settings: AgentSettings
    output_model: type[BaseModel]
    system_prompt: RenderedPrompt
    tools: Mapping[ToolName, AgentTool]
    tool_parameters: tuple[ToolParam, ...]
    gate: Gate | None
    dependencies: AgentDependencies


# ---- Event scope ----


def scope_of(context: RunContext) -> EventScope:
    """Return the event scope of ``context``: its thread, run and agent path."""
    return EventScope(context.thread_id, context.run_identifier, context.agent_path)


# ---- Call cap ----


def effective_max_model_calls(settings: AgentSettings, context: RunContext) -> int:
    """Return the agent's call cap for this run: the run's override, else its setting."""
    override = context.run_settings.overrides_for(AgentName(settings.name)).max_model_calls

    return override if override is not None else settings.max_model_calls
