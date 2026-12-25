"""Unit tests for ``execute_tool_calls``.

Contract under test
-------------------
- Two calls give two ``tool_result`` blocks in call order, and each call emits
  ``ToolCallStarted`` (arguments preview) then ``ToolCallCompleted`` (``succeeded``,
  output preview), with ``occurred_at`` from ``time.time()`` and ``duration_seconds``
  from two ``time.perf_counter()`` readings.
- A call naming an unknown tool gives an error block listing the available tools, sorted,
  and its events report the failure.

The tool is a real ``BoundTool`` over an ``async def`` echo that awaits
``asyncio.sleep(0)``, so concurrent execution would interleave the events, and the calls'
arguments arrive as the ``ImmutableMapping`` that ``ToolCall`` stores. The executor's
clock is stubbed (a fixed ``time``, distinct ``perf_counter`` readings) so the events
compare exactly.
"""

import asyncio
from types import SimpleNamespace

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.observability import (
    EventDispatcher,
    EventScope,
    HarnessEvent,
    ToolCallCompleted,
    ToolCallStarted,
)
from base_harness.tools import (
    BoundTool,
    NoConfiguration,
    ToolDefinition,
    execute_tool_calls,
    tool_executor,
)
from base_harness.types import (
    AgentName,
    RunIdentifier,
    ThreadId,
    ToolCall,
    ToolCallIdentifier,
    ToolName,
)

SCOPE = EventScope(ThreadId("thread-1"), RunIdentifier("run-1"), (AgentName("analyst"),))
ECHO = ToolName("echo")
FIRST = ToolCallIdentifier("toolu_1")
SECOND = ToolCallIdentifier("toolu_2")


# ---- Test tool and sink ----


class EchoArguments(HarnessDataModel):
    text: str = Field(description="The text to echo.")


async def echo(arguments: EchoArguments, configuration: NoConfiguration) -> str:
    await asyncio.sleep(0)
    return arguments.text


def echo_tool(name: str) -> BoundTool:
    definition = ToolDefinition(
        ToolName(name), "Echo the text.", EchoArguments, NoConfiguration, echo
    )
    return BoundTool(definition, NoConfiguration())


class RecordingSink:
    def __init__(self) -> None:
        self.events: list[HarnessEvent] = []

    def handle(self, event: HarnessEvent) -> None:
        self.events.append(event)


@pytest.fixture
def frozen_clock(monkeypatch: pytest.MonkeyPatch) -> None:
    clock = SimpleNamespace(time=lambda: 100.0, perf_counter=iter([5.0, 5.25, 7.0, 7.5]).__next__)
    monkeypatch.setattr(tool_executor, "time", clock)


# ---- Tests ----


@pytest.mark.usefixtures("frozen_clock")
async def test_two_calls_give_two_blocks_in_order_with_their_events() -> None:
    sink = RecordingSink()
    calls = [
        ToolCall(FIRST, ECHO, {"text": "first"}),
        ToolCall(SECOND, ECHO, {"text": "second"}),
    ]

    blocks = await execute_tool_calls(
        calls,
        {ECHO: echo_tool("echo")},
        config=RunnableConfig(),
        events=EventDispatcher([sink], max_preview_characters=400),
        scope=SCOPE,
    )

    assert blocks == [
        {"type": "tool_result", "tool_use_id": FIRST, "content": "first", "is_error": False},
        {"type": "tool_result", "tool_use_id": SECOND, "content": "second", "is_error": False},
    ]
    assert sink.events == [
        ToolCallStarted(SCOPE, 100.0, ECHO, FIRST, '{"text": "first"}'),
        ToolCallCompleted(SCOPE, 100.0, ECHO, FIRST, True, 0.25, "first"),
        ToolCallStarted(SCOPE, 100.0, ECHO, SECOND, '{"text": "second"}'),
        ToolCallCompleted(SCOPE, 100.0, ECHO, SECOND, True, 0.5, "second"),
    ]


async def test_unknown_tool_gives_an_error_block() -> None:
    sink = RecordingSink()

    blocks = await execute_tool_calls(
        [ToolCall(FIRST, ToolName("missing"), {})],
        {ECHO: echo_tool("echo"), ToolName("add"): echo_tool("add")},
        config=RunnableConfig(),
        events=EventDispatcher([sink], max_preview_characters=400),
        scope=SCOPE,
    )

    assert blocks == [
        {
            "type": "tool_result",
            "tool_use_id": FIRST,
            "content": "Unknown tool 'missing'. Available tools: add, echo.",
            "is_error": True,
        }
    ]
    [_, completed] = sink.events
    assert isinstance(completed, ToolCallCompleted)
    assert not completed.succeeded
