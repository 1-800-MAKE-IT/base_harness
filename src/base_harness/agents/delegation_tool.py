"""``DelegationTool``: a supervisor's ``delegate_to_<name>`` tool, which runs one subagent.

Contract
--------
Public names:
- ``DelegateArguments(HarnessDataModel)``: ``{task: str}`` (non-empty), the complete,
  self-contained task for the subagent.
- ``DelegationTool(subagent: Agent)``: an ``AgentTool``.
  - ``name`` is ``validate_tool_name(f"delegate_to_{subagent.name}")``, which raises
    ``ConfigurationError`` for a name over 64 characters;
  - ``tool_parameter`` is ``tool_parameter_for(name, "Delegate a task to the <name>
    subagent: <description>", DelegateArguments)``, built once;
  - ``invoke(arguments, config)``:
    1. invalid arguments give the feedback outcome (``is_error=True``);
    2. ``result = await subagent.run(task, config)``: the subagent derives its own child
       config (the same ``thread_id``) and runs on its own state, so only the task goes
       in;
    3. a ``HarnessError`` that is ``recoverable_by_model`` gives
       ``outcome_for_recoverable_error(error)``; every other exception propagates;
    4. success gives ``ToolOutcome(json.dumps(result.output_json, sort_keys=True),
       is_error=False)``: only the output JSON comes back.

This module does NOT emit events (the tool executor and the subagent do).
"""

import json
from collections.abc import Mapping

from anthropic.types import ToolParam
from langchain_core.runnables import RunnableConfig
from pydantic import Field

from base_harness.agents.agent_protocol import Agent
from base_harness.config import HarnessDataModel
from base_harness.errors import HarnessError
from base_harness.tools import (
    ToolOutcome,
    outcome_for_recoverable_error,
    tool_parameter_for,
    validate_tool_arguments,
)
from base_harness.types import ToolName, validate_tool_name

# ---- Arguments ----


class DelegateArguments(HarnessDataModel):
    """The input of a delegation tool."""

    task: str = Field(min_length=1, description="The complete, self-contained task.")


# ---- Tool ----


class DelegationTool:
    """The ``delegate_to_<name>`` tool of a supervisor (an ``AgentTool``)."""

    def __init__(self, subagent: Agent) -> None:
        self._subagent = subagent
        self._name = validate_tool_name(f"delegate_to_{subagent.name}")
        self._tool_parameter = tool_parameter_for(
            self._name,
            f"Delegate a task to the {subagent.name} subagent: {subagent.description}",
            DelegateArguments,
        )

    @property
    def name(self) -> ToolName:
        """The tool's name, ``delegate_to_<subagent name>``."""
        return self._name

    @property
    def tool_parameter(self) -> ToolParam:
        """The tool's entry in the API's ``tools`` list."""
        return self._tool_parameter

    async def invoke(self, arguments: Mapping[str, object], config: RunnableConfig) -> ToolOutcome:
        """Run the subagent on the task and return its output JSON (see the contract)."""
        # ---- 1. Arguments: invalid ones go back to the model as feedback ----
        validated_arguments = validate_tool_arguments(arguments, DelegateArguments)

        if isinstance(validated_arguments, str):
            return ToolOutcome(validated_arguments, is_error=True)

        # ---- 2 and 3. The subagent; recoverable errors go back to the model ----
        try:
            result = await self._subagent.run(validated_arguments.task, config)
        except HarnessError as error:
            if not error.recoverable_by_model:
                raise

            return outcome_for_recoverable_error(error)

        # ---- 4. Success: the subagent's output JSON ----
        return ToolOutcome(json.dumps(result.output_json, sort_keys=True), is_error=False)
