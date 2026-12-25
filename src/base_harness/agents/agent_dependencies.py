"""``AgentDependencies``: the shared collaborators every agent is constructed with.

Contract
--------
Public name:
- ``AgentDependencies``: a frozen, slotted dataclass with
  - ``model_client: ClaudeModelClient``: the one model call wrapper;
  - ``prompts: PromptLibrary``: renders the system, verifier and review prompts;
  - ``tool_registry: ToolRegistry``: the registered tool definitions;
  - ``provided_tool_configurations: Mapping[ToolName, HarnessSettings]``: run-time tool
    configurations built by the composition root;
  - ``skills: Mapping[SkillName, Skill]``: the skills catalogue agents select from;
  - ``events: EventDispatcher``: where every agent event goes;
  - ``git_commit: str | None``: the application's commit, reported with every result.

Inputs and outputs: the composition root builds one value and passes it to every agent
constructor (dependency injection, no globals).

This module does NOT build any collaborator.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from base_harness.config import HarnessSettings
from base_harness.models import ClaudeModelClient
from base_harness.observability import EventDispatcher
from base_harness.prompts import PromptLibrary
from base_harness.skills import Skill
from base_harness.tools import ToolRegistry
from base_harness.types import SkillName, ToolName

# ---- Dependencies ----


@dataclass(frozen=True, slots=True)
class AgentDependencies:
    """The collaborators shared by every agent of an application."""

    model_client: ClaudeModelClient
    prompts: PromptLibrary
    tool_registry: ToolRegistry
    provided_tool_configurations: Mapping[ToolName, HarnessSettings]
    skills: Mapping[SkillName, Skill]
    events: EventDispatcher
    git_commit: str | None
