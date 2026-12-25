"""Unit tests for ``BoundTool.invoke`` and the argument feedback it returns.

Contract under test
-------------------
- Invalid arguments give ``ToolOutcome(<feedback>, is_error=True)``: the header, one
  ``- <loc>: <msg>`` line per error, then the footer.
- A plain function runs in a worker thread (``asyncio.to_thread``) and an ``async def``
  function is awaited on the event loop's thread; success gives
  ``ToolOutcome(<text>, is_error=False)``. The arguments are an ``ImmutableMapping``,
  as ``ToolCall.arguments`` always is.
- A ``ToolExecutionError`` gives an error outcome holding its message and hint.
- A non-recoverable error propagates: a ``ValueError`` and a ``ConfigurationError`` (a
  ``HarnessError`` that is not ``recoverable_by_model``).

The test tools report which thread they ran on; pytest runs the event loop on the main
thread.
"""

import threading
from collections.abc import Awaitable, Callable

import pytest
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from base_harness.config import HarnessDataModel
from base_harness.errors import ConfigurationError, ToolExecutionError
from base_harness.tools import BoundTool, NoConfiguration, ToolDefinition, ToolOutcome
from base_harness.types import ImmutableMapping, ToolName

CONFIG = RunnableConfig()


# ---- Test tools ----


class NameArguments(HarnessDataModel):
    name: str = Field(description="A name.")


type ProbeFunction = Callable[[NameArguments, NoConfiguration], str | Awaitable[str]]


def bound(function: ProbeFunction) -> BoundTool:
    definition = ToolDefinition(
        name=ToolName("probe"),
        description="A probe.",
        arguments_model=NameArguments,
        configuration_model=NoConfiguration,
        function=function,
    )
    return BoundTool(definition, NoConfiguration())


def thread_kind() -> str:
    return "main" if threading.current_thread() is threading.main_thread() else "worker"


def sync_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
    return f"{arguments.name} ran in the {thread_kind()} thread"


async def async_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
    return f"{arguments.name} ran in the {thread_kind()} thread"


def failing_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
    raise ToolExecutionError("The service is down.", hint="Try again in a minute.")


# ---- Tests ----


async def test_invalid_arguments_give_the_feedback_outcome() -> None:
    outcome = await bound(sync_probe).invoke({"name": 5, "nickname": "Ada"}, CONFIG)

    assert outcome == ToolOutcome(
        "The arguments are invalid:\n"
        "- name: Input should be a valid string\n"
        "- nickname: Extra inputs are not permitted\n"
        "Fix them and call the tool again.",
        is_error=True,
    )


@pytest.mark.parametrize(
    ("function", "thread"),
    [(sync_probe, "worker"), (async_probe, "main")],
    ids=["sync", "async"],
)
async def test_sync_function_runs_in_a_thread_and_async_one_is_awaited(
    function: ProbeFunction, thread: str
) -> None:
    outcome = await bound(function).invoke(ImmutableMapping({"name": "Ada"}), CONFIG)

    assert outcome == ToolOutcome(f"Ada ran in the {thread} thread", is_error=False)


async def test_tool_execution_error_gives_an_error_outcome_with_its_hint() -> None:
    outcome = await bound(failing_probe).invoke({"name": "Ada"}, CONFIG)

    assert outcome == ToolOutcome(
        "The service is down. Hint: Try again in a minute.", is_error=True
    )


@pytest.mark.parametrize(
    "error",
    [ValueError("a bug in the tool"), ConfigurationError("The tool is set up wrong.")],
    ids=["value_error", "configuration_error"],
)
async def test_non_recoverable_error_propagates(error: Exception) -> None:
    def broken_probe(arguments: NameArguments, configuration: NoConfiguration) -> str:
        raise error

    with pytest.raises(type(error)) as raised:
        await bound(broken_probe).invoke({"name": "Ada"}, CONFIG)

    assert raised.value is error
