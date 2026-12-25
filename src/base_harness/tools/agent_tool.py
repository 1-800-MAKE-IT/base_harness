"""The tool an agent calls: the ``AgentTool`` protocol, and ``BoundTool`` for pure functions.

Contract
--------
Public names:
- ``ToolOutcome``: a frozen, slotted dataclass ``{content: str, is_error: bool}``, the
  text of one ``tool_result`` and whether it reports an error.
- ``AgentTool`` (``Protocol``): ``name -> ToolName`` and ``tool_parameter -> ToolParam``
  (properties), and ``async invoke(arguments, config) -> ToolOutcome``. Its
  implementations are ``BoundTool`` (here), ``LoadSkillTool`` (skills) and
  ``DelegationTool`` (agents).
- ``BoundTool(definition, configuration)``: a registered pure function bound to its
  configuration object. ``name`` is ``definition.name``; ``tool_parameter`` is
  ``tool_parameter_for(...)`` of the definition, built once in ``__init__``.
  ``invoke`` does these steps in order:
  1. ``validate_tool_arguments(arguments, definition.arguments_model)``; feedback text
     (invalid arguments) gives ``ToolOutcome(<feedback>, is_error=True)``;
  2. runs the function: awaited when ``inspect.iscoroutinefunction`` says it is a
     coroutine function, otherwise run in a worker thread with ``asyncio.to_thread``;
  3. a ``HarnessError`` that is ``recoverable_by_model`` gives
     ``outcome_for_recoverable_error(error)``;
  4. every other exception propagates;
  5. a result that is not text raises ``ToolError``: a bug in the tool, caught before it
     enters the conversation;
  6. success gives ``ToolOutcome(<returned text>, is_error=False)``.
- ``outcome_for_recoverable_error(error) -> ToolOutcome``: the one formatting of an error
  the model can act on: ``error.message``, plus `` Hint: <hint>`` when the error has a
  hint, with ``is_error=True``. ``BoundTool`` and ``DelegationTool`` both use it.

Invariants:
- ``BoundTool`` holds its definition and configuration and never changes them; the
  ``config`` argument of ``invoke`` is part of the protocol, for implementations that
  run a nested graph, and a pure function never sees it.

This module does NOT emit events or build ``tool_result`` blocks (``tool_executor.py``
does both).
"""

import asyncio
import inspect
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

from anthropic.types import ToolParam
from langchain_core.runnables import RunnableConfig

from base_harness.config import HarnessSettings
from base_harness.errors import HarnessError, ToolError
from base_harness.tools.tool_definition import ToolDefinition, tool_parameter_for
from base_harness.tools.validation_feedback import validate_tool_arguments
from base_harness.types import ToolName

# ---- Outcome ----


@dataclass(frozen=True, slots=True)
class ToolOutcome:
    """The text of one tool result, and whether it reports an error."""

    content: str
    is_error: bool


def outcome_for_recoverable_error(error: HarnessError) -> ToolOutcome:
    """Return the error outcome of an error the model can act on: its message and hint."""
    hint_text = f" Hint: {error.hint}" if error.hint else ""

    return ToolOutcome(error.message + hint_text, is_error=True)


# ---- Protocol ----


class AgentTool(Protocol):
    """A tool an agent can call: its name, its API parameter, and how to invoke it."""

    @property
    def name(self) -> ToolName:
        """The tool's name, as the model calls it."""
        ...

    @property
    def tool_parameter(self) -> ToolParam:
        """The tool's entry in the API's ``tools`` list."""
        ...

    async def invoke(self, arguments: Mapping[str, object], config: RunnableConfig) -> ToolOutcome:
        """Run the tool on the model's arguments and return the outcome."""
        ...


# ---- Bound pure function ----


class BoundTool:
    """A registered pure function bound to its configuration object (an ``AgentTool``)."""

    def __init__(
        self, definition: ToolDefinition[Any, Any], configuration: HarnessSettings
    ) -> None:
        self._definition = definition
        self._configuration = configuration
        self._tool_parameter = tool_parameter_for(
            definition.name, definition.description, definition.arguments_model
        )

    @property
    def name(self) -> ToolName:
        """The definition's name."""
        return self._definition.name

    @property
    def tool_parameter(self) -> ToolParam:
        """The definition's entry in the API's ``tools`` list."""
        return self._tool_parameter

    async def invoke(
        self,
        arguments: Mapping[str, object],
        config: RunnableConfig,  # noqa: ARG002
    ) -> ToolOutcome:
        """Validate the arguments, run the function and return its outcome (see the contract)."""
        # ---- 1. Arguments: invalid ones go back to the model as feedback ----
        validated_arguments = validate_tool_arguments(arguments, self._definition.arguments_model)

        if isinstance(validated_arguments, str):
            return ToolOutcome(validated_arguments, is_error=True)

        # ---- 2. The function: awaited, or run in a worker thread ----
        function = self._definition.function

        try:
            if inspect.iscoroutinefunction(function):
                result = await function(validated_arguments, self._configuration)
            else:
                result = await asyncio.to_thread(function, validated_arguments, self._configuration)

        # ---- 3 and 4. Errors: recoverable ones go back to the model, others propagate ----
        except HarnessError as error:
            if not error.recoverable_by_model:
                raise

            return outcome_for_recoverable_error(error)

        # ---- 5 and 6. Only text goes back to the model ----
        if not isinstance(result, str):
            raise ToolError(
                f"Tool '{self.name}' returned {type(result).__name__}, not text.",
                hint="Return a str from the tool function (json.dumps for data).",
            )

        return ToolOutcome(result, is_error=False)
