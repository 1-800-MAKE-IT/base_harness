"""Agent and gate settings: the flat, strict configuration of one agent and of its gate.

Contract
--------
Public names (both ``HarnessSettings``: strict, frozen, unknown keys rejected):
- ``AgentSettings``: one agent's configuration.
  - ``name`` (required, ``AgentNameField``): the unique agent name, also the key of its
    ``RunSettings`` overrides and the agent's entry in every event's agent path;
  - ``description`` (required, non-empty): what the agent does, used in its system
    prompt and in a supervisor's delegation tool text;
  - ``model`` (required): the agent's ``ModelSettings``;
  - ``system_prompt`` (required): the template name of the system prompt;
  - ``prompt_variables`` (default empty): extra static template variables;
  - ``tools`` (default ``()``): the registered tools bound to this agent;
  - ``skills`` (default ``()``): the skills selected from the skills directory;
  - ``max_model_calls`` (default 20, at least 1): model calls per invocation, which also
    bounds every self-healing retry (L5).
- ``GateSettings``: the single verifier call of a gated agent (L10).
  - ``model`` (required): the verifier call's ``ModelSettings``;
  - ``system_prompt`` (required) and ``review_prompt`` (required): the template names
    of the verifier's system prompt and of its one user message;
  - ``transcript_max_characters`` (default 40000, at least 1000): how much of the
    transcript the verifier sees.

Settings are flat (L9): no agent unions, no subagent lists and no output model
references. The composition root injects those in code.

This module does NOT build agents or render prompts.
"""

from pydantic import Field

from base_harness.config import FrozenMapping, HarnessSettings, ImmutableMapping
from base_harness.models import ModelSettings
from base_harness.tools import ToolBindingSettings
from base_harness.types import AgentNameField, PromptName, SkillName

# ---- Agent ----


class AgentSettings(HarnessSettings):
    """The flat configuration of one agent."""

    name: AgentNameField = Field(
        description="Unique agent name; also the RunSettings override key."
    )
    description: str = Field(
        min_length=1,
        description="What the agent does; used in its prompt and in delegation tool text.",
    )
    model: ModelSettings = Field(description="The agent's model settings.")
    system_prompt: PromptName = Field(description="Template name of the system prompt.")
    prompt_variables: FrozenMapping[str, str] = Field(
        default_factory=ImmutableMapping, description="Extra static template variables."
    )
    tools: tuple[ToolBindingSettings, ...] = Field(
        default=(), description="Registered tools bound to this agent."
    )
    skills: tuple[SkillName, ...] = Field(
        default=(), description="Skills selected from the skills directory."
    )
    max_model_calls: int = Field(
        default=20, ge=1, description="Model calls per invocation; bounds self-healing too."
    )


# ---- Gate ----


class GateSettings(HarnessSettings):
    """The configuration of a gated agent's single verifier call."""

    model: ModelSettings = Field(description="The model settings of the single verifier call.")
    system_prompt: PromptName = Field(description="Template of the verifier's system prompt.")
    review_prompt: PromptName = Field(description="Template of the verifier's one user message.")
    transcript_max_characters: int = Field(
        default=40000, ge=1000, description="Transcript length shown to the verifier."
    )
