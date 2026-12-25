"""The ``call_model`` node: one model call per visit, within the agent's call cap.

Contract
--------
Public name:
- ``build_model_node(parts) -> async node(state: AgentState, config: RunnableConfig) ->
  dict`` does these steps in order:
  1. ``context = read_run_context(config)`` and
     ``overrides = context.run_settings.overrides_for(parts.settings.name)``;
  2. ``max_calls = effective_max_model_calls(parts.settings, context)``. When
     ``state["model_call_count"] >= max_calls`` it raises
     ``AgentIterationLimitError("<name> reached its cap of <max_calls> model calls.",
     hint="Raise max_model_calls, or simplify the task.")``;
  3. ``model_settings`` is ``parts.settings.model`` with the overrides'
     ``model_identifier`` and ``effort`` applied, each only when it is not ``None``;
  4. ``response = await model_client.call(ModelRequest(scope_of(context),
     model_settings, system prompt text, tuple(state["messages"]),
     parts.tool_parameters, context.budget))``;
  5. returns ``{"model_call_count": +1, "usage": <state usage + response usage>}``, plus
     ``"messages": [response.message]`` only when its content is not empty: an empty
     assistant message is never appended.

Errors: ``AgentIterationLimitError`` (step 2); the model client's errors propagate.

This module does NOT run tools or decide routes.
"""

from collections.abc import Awaitable, Callable

from langchain_core.runnables import RunnableConfig

from base_harness.agents.agent_state import AgentState
from base_harness.agents.loop_parts import LoopParts, effective_max_model_calls, scope_of
from base_harness.errors import AgentIterationLimitError
from base_harness.models import ModelRequest
from base_harness.runtime import read_run_context
from base_harness.types import AgentName, TokenUsage

# ---- Node ----


def build_model_node(
    parts: LoopParts,
) -> Callable[..., Awaitable[dict[str, object]]]:
    """Return the ``call_model`` node of the agent described by ``parts``."""
    settings = parts.settings

    async def call_model(state: AgentState, config: RunnableConfig) -> dict[str, object]:
        # ---- 1. Run context and this agent's overrides ----
        context = read_run_context(config)
        overrides = context.run_settings.overrides_for(AgentName(settings.name))

        # ---- 2. The call cap ----
        max_calls = effective_max_model_calls(settings, context)

        if state["model_call_count"] >= max_calls:
            raise AgentIterationLimitError(
                f"{settings.name} reached its cap of {max_calls} model calls.",
                hint="Raise max_model_calls, or simplify the task.",
            )

        # ---- 3. Model settings with the run's overrides ----
        model_updates: dict[str, object] = {}

        if overrides.model_identifier is not None:
            model_updates["model_identifier"] = overrides.model_identifier

        if overrides.effort is not None:
            model_updates["effort"] = overrides.effort

        model_settings = settings.model.model_copy(update=model_updates)

        # ---- 4. The model call ----
        response = await parts.dependencies.model_client.call(
            ModelRequest(
                scope_of(context),
                model_settings,
                parts.system_prompt.text,
                tuple(state["messages"]),
                parts.tool_parameters,
                context.budget,
            )
        )

        # ---- 5. The update; an empty assistant message is never appended ----
        usage = TokenUsage.from_dict(state["usage"]) + response.usage
        update: dict[str, object] = {
            "model_call_count": state["model_call_count"] + 1,
            "usage": usage.to_dict(),
        }

        if response.message["content"]:
            update["messages"] = [response.message]

        return update

    return call_model
