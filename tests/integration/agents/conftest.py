"""Fixtures for the agents integration tests: real library dependencies wired to a fake server.

Contract
--------
- ``recorded_events`` -> ``list[HarnessEvent]``: every event the test's dispatcher
  emitted, in order.
- ``open_agent_dependencies`` -> ``(server, *, tool_definitions=(), skills={}) ->
  AbstractAsyncContextManager[AgentDependencies]``: opens a real Anthropic provider on
  the server's anthropic surface (``max_retries=0``, so a refused request fails at once)
  and yields ``AgentDependencies`` with a real ``ClaudeModelClient``, the library's
  default prompt directory, a ``ToolRegistry`` of ``tool_definitions``, no provided
  tool configurations, ``skills``, the commit ``"abc123"``, and a dispatcher whose one
  sink appends to ``recorded_events``.
- ``root_config`` -> ``RunnableConfig``: a fresh run on thread ``"thread-1"`` with the
  default ``RunSettings`` and run budget.
- ``agent_settings`` -> ``(name, **fields) -> AgentSettings``: the model
  ``claude-opus-5-5``, the ``react_agent_system`` prompt, a fixed description, plus
  any other field given.

Test modules declare the callable types locally (conftest names cannot be imported).
Nothing here reaches a real host: the root ``conftest.py`` safety net stays in force.
"""

from collections.abc import AsyncIterator, Callable, Mapping, Sequence
from contextlib import AbstractAsyncContextManager, asynccontextmanager
from typing import Any

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.agents import AgentDependencies, AgentSettings
from base_harness.models import ClaudeModelClient, ModelSettings
from base_harness.observability import EventDispatcher, HarnessEvent
from base_harness.prompts import PromptLibrary, default_prompt_directory
from base_harness.providers import AnthropicProviderSettings, build_model_provider
from base_harness.runtime import RunBudgetSettings, RunSettings, build_root_runnable_config
from base_harness.skills import Skill
from base_harness.testing import ClaudeSurface, FakeClaudeServer
from base_harness.tools import ToolDefinition, ToolRegistry
from base_harness.types import ImmutableMapping, PromptName, SkillName, ThreadId


class _ListSink:
    """An event sink that appends every event to a list."""

    def __init__(self, events: list[HarnessEvent]) -> None:
        self._events = events

    def handle(self, event: HarnessEvent) -> None:
        self._events.append(event)


@pytest.fixture
def recorded_events() -> list[HarnessEvent]:
    return []


@pytest.fixture
def open_agent_dependencies(
    recorded_events: list[HarnessEvent],
) -> Callable[..., AbstractAsyncContextManager[AgentDependencies]]:
    @asynccontextmanager
    async def open_dependencies(
        server: FakeClaudeServer,
        *,
        tool_definitions: Sequence[ToolDefinition[Any, Any]] = (),
        skills: Mapping[SkillName, Skill] = ImmutableMapping(),
    ) -> AsyncIterator[AgentDependencies]:
        provider_settings = AnthropicProviderSettings(
            kind="anthropic",
            base_url=server.base_url_for(ClaudeSurface.ANTHROPIC),
            max_retries=0,
        )

        async with build_model_provider(provider_settings) as provider:
            events = EventDispatcher([_ListSink(recorded_events)], max_preview_characters=200)

            yield AgentDependencies(
                model_client=ClaudeModelClient(provider, events),
                prompts=PromptLibrary([default_prompt_directory()]),
                tool_registry=ToolRegistry(tool_definitions),
                provided_tool_configurations={},
                skills=skills,
                events=events,
                git_commit="abc123",
            )

    return open_dependencies


@pytest.fixture
def root_config() -> RunnableConfig:
    return build_root_runnable_config(
        thread_id=ThreadId("thread-1"),
        run_settings=RunSettings(),
        budget_settings=RunBudgetSettings(),
        recursion_limit=100,
    )


@pytest.fixture
def agent_settings() -> Callable[..., AgentSettings]:
    def settings_for(name: str, **fields: Any) -> AgentSettings:
        return AgentSettings(
            name=name,
            description="Answers questions about apples.",
            model=ModelSettings(model_identifier="claude-opus-5-5"),
            system_prompt=PromptName("react_agent_system"),
            **fields,
        )

    return settings_for
