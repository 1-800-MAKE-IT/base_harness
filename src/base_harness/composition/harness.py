"""``open_harness``: builds every shared collaborator from settings and closes it at the end.

Contract
--------
Public names:
- ``Harness``: a frozen, slotted dataclass of the opened collaborators: ``settings``,
  ``metrics``, ``checkpointer`` (``None`` for kind ``none``) and
  ``agent_dependencies`` (what every agent is constructed with).
  - ``root_config(*, thread_id, run_settings) -> RunnableConfig``: the root config of a
    new run, with a fresh run identifier and a fresh budget from ``settings.run_budget``.
- ``open_harness(settings, provider_settings, *, tool_definitions,
  provided_tool_configurations, prompt_directories, skills_directory, git_commit)``: an
  async context manager. In order, inside one ``AsyncExitStack``, it configures process
  logging (until the block ends), loads the prompts, the tools and the skills (so a wrong
  directory fails before anything is opened), builds the metrics registry, the event sinks
  (trace, metrics, and JSONL when a path is set) and the dispatcher, opens the provider, then
  the checkpointer, and yields the ``Harness``.
  - ``tool_definitions`` are added to the library's own ``LIBRARY_TOOLS``;
  - ``prompt_directories`` are searched before the library's default directory;
  - ``skills_directory`` of ``None`` means no skills;
  - ``git_commit`` is the application's commit (``prompts.git_commit_of``), or ``None``.

Invariants: everything opened is closed in reverse order, also when a later step or the
body raises. Errors of the pieces propagate unchanged.

This module does NOT construct agents or workflows: the application does, in code.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import AsyncExitStack, asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.base import BaseCheckpointSaver

from base_harness.agents import AgentDependencies
from base_harness.checkpointing import open_checkpointer
from base_harness.composition.runtime_settings import RuntimeSettings
from base_harness.config import HarnessSettings
from base_harness.models import ClaudeModelClient
from base_harness.observability import (
    EventDispatcher,
    EventSink,
    JsonlEventSink,
    MetricsRegistry,
    MetricsSink,
    TraceLoggingSink,
    configured_logging,
)
from base_harness.prompts import PromptLibrary, default_prompt_directory
from base_harness.providers import ProviderSettings, build_model_provider
from base_harness.runtime import RunSettings, build_root_runnable_config
from base_harness.skills import Skill, load_skill_catalogue
from base_harness.tool_library import LIBRARY_TOOLS
from base_harness.tools import ToolDefinition, ToolRegistry
from base_harness.types import SkillName, ThreadId, ToolName

# ---- The opened collaborators ----


@dataclass(frozen=True, slots=True)
class Harness:
    """Everything an application needs to construct agents and start runs."""

    settings: RuntimeSettings
    metrics: MetricsRegistry
    checkpointer: BaseCheckpointSaver[str] | None
    agent_dependencies: AgentDependencies

    def root_config(self, *, thread_id: ThreadId, run_settings: RunSettings) -> RunnableConfig:
        """Return the root config of a new run on ``thread_id``."""
        return build_root_runnable_config(
            thread_id=thread_id,
            run_settings=run_settings,
            budget_settings=self.settings.run_budget,
            recursion_limit=self.settings.recursion_limit,
        )


# ---- Opening ----


@asynccontextmanager
async def open_harness(
    settings: RuntimeSettings,
    provider_settings: ProviderSettings,
    *,
    tool_definitions: Sequence[ToolDefinition[Any, Any]],
    provided_tool_configurations: Mapping[ToolName, HarnessSettings],
    prompt_directories: Sequence[Path],
    skills_directory: Path | None,
    git_commit: str | None,
) -> AsyncIterator[Harness]:
    """Open every collaborator, yield the ``Harness``, and close them in reverse order."""
    async with AsyncExitStack() as stack:
        # ---- 1. Logging, then what is only read ----
        stack.enter_context(configured_logging(settings.logging))

        prompts = PromptLibrary([*prompt_directories, default_prompt_directory()])
        tool_registry = ToolRegistry([*LIBRARY_TOOLS, *tool_definitions])
        skills: Mapping[SkillName, Skill] = (
            {} if skills_directory is None else load_skill_catalogue(skills_directory)
        )

        # ---- 2. The metrics, the event sinks and their dispatcher ----
        metrics = MetricsRegistry()
        observability = settings.observability
        sinks: list[EventSink] = [
            TraceLoggingSink(observability.trace_verbosity),
            MetricsSink(metrics),
        ]

        if observability.jsonl_event_path is not None:
            jsonl_sink = JsonlEventSink(observability.jsonl_event_path)
            stack.callback(jsonl_sink.close)
            sinks.append(jsonl_sink)

        events = EventDispatcher(sinks, max_preview_characters=observability.max_preview_characters)

        # ---- 3. The provider and the checkpointer ----
        provider = await stack.enter_async_context(build_model_provider(provider_settings))
        checkpointer = await stack.enter_async_context(open_checkpointer(settings.checkpointer))

        # ---- 4. What every agent is constructed with ----
        agent_dependencies = AgentDependencies(
            model_client=ClaudeModelClient(provider, events),
            prompts=prompts,
            tool_registry=tool_registry,
            provided_tool_configurations=provided_tool_configurations,
            skills=skills,
            events=events,
            git_commit=git_commit,
        )

        yield Harness(settings, metrics, checkpointer, agent_dependencies)
