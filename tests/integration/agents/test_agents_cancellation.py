"""Integration test: a cancelled agent run still ends with a truthful event.

Contract under test (``agents/agent_loop.py``)
----------------------------------------------
Cancelling a run while its second model call is in flight re-raises ``CancelledError`` and
emits one ``AgentRunFinished`` with ``outcome="failed"``, that error's name, and the calls
and usage of the first call.

The fake server's policy cancels the run itself, so the moment is exact, with no sleeps.
"""

import asyncio
from collections.abc import Callable
from contextlib import AbstractAsyncContextManager

import pytest
from langchain_core.runnables import RunnableConfig

from base_harness.agents import AgentDependencies, AgentSettings, ReactAgent
from base_harness.config import HarnessDataModel
from base_harness.observability import AgentRunFinished, HarnessEvent
from base_harness.testing import FakeClaudeServer, RecordedRequest, SimulatedReply, text_reply
from base_harness.types import TokenUsage

type DependenciesOpener = Callable[..., AbstractAsyncContextManager[AgentDependencies]]
type SettingsFactory = Callable[..., AgentSettings]


class Answer(HarnessDataModel):
    total: int


async def test_a_cancelled_run_finishes_as_failed_with_the_usage_so_far(
    open_agent_dependencies: DependenciesOpener,
    root_config: RunnableConfig,
    agent_settings: SettingsFactory,
    recorded_events: list[HarnessEvent],
) -> None:
    event_loop = asyncio.get_running_loop()

    class CancelOnSecondCall:
        """Answers the first call, and cancels the run while the second is in flight."""

        call_count = 0

        def respond(self, request: RecordedRequest) -> SimulatedReply:  # noqa: ARG002
            self.call_count += 1
            if self.call_count == 2:
                event_loop.call_soon_threadsafe(run.cancel)
            return text_reply("One.")

    with FakeClaudeServer(CancelOnSecondCall()) as server:
        async with open_agent_dependencies(server) as dependencies:
            agent = ReactAgent(
                agent_settings("counter"), output_model=Answer, dependencies=dependencies
            )
            run = asyncio.create_task(agent.run("Count the apples.", root_config))

            with pytest.raises(asyncio.CancelledError):
                await run

    finished = recorded_events[-1]
    assert isinstance(finished, AgentRunFinished)
    assert (finished.outcome, finished.error_code) == ("failed", "CancelledError")
    assert finished.model_call_count == 1
    assert finished.usage == TokenUsage(input_tokens=10, output_tokens=5)
