"""``AgentLoop``: the one engine behind every agent, built once and run once per task.

Contract
--------
``AgentLoop[OutputT: BaseModel](*, settings, agent_kind, output_model, dependencies,
extra_tools=(), gate=None)``. The constructor builds, once and in order: the bound tools
(``bind_tools``); the selected skills in ``settings.skills`` order, plus
``LoadSkillTool`` when any are selected (an unknown name raises ``SkillNotFoundError``);
the ``extra_tools`` (a repeated name, or a tool named ``emit_output``, raises
``DuplicateToolError``); the tool parameters sorted by name, ``emit_output`` last; the
system prompt; the prompt version labels; and the compiled graph.

``async run(task, config) -> AgentResult[OutputT]`` derives the child config, emits
``AgentRunStarted``, streams the graph's states from ``initial_agent_state(task)``, validates
the last one's ``output`` strictly, emits ``AgentRunFinished`` with that state's calls and
usage, and returns the result or re-raises the error unchanged. The call that ended a failed
run, even a billed one such as a refusal, is counted only in its own model-call event.

This module does NOT define nodes, routes or the public agent classes.
"""

import json
import time
from collections.abc import Sequence
from typing import Literal, cast

from langchain_core.runnables import RunnableConfig
from pydantic import BaseModel

from base_harness.agents.agent_dependencies import AgentDependencies
from base_harness.agents.agent_result import AgentResult
from base_harness.agents.agent_settings import AgentSettings
from base_harness.agents.agent_state import AgentState, initial_agent_state
from base_harness.agents.emit_output import EMIT_OUTPUT_TOOL_NAME, emit_output_tool_parameter
from base_harness.agents.gate import Gate
from base_harness.agents.graph_builder import build_agent_graph, recursion_limit_for
from base_harness.agents.loop_parts import LoopParts, effective_max_model_calls, scope_of
from base_harness.errors import DuplicateToolError, HarnessError, SkillNotFoundError
from base_harness.observability import AgentRunFinished, AgentRunStarted
from base_harness.runtime import child_runnable_config, read_run_context
from base_harness.skills import LoadSkillTool, Skill, skills_index_text
from base_harness.tools import AgentTool, bind_tools
from base_harness.types import AgentName, TokenUsage, ToolName

# ---- Loop ----


class AgentLoop[OutputT: BaseModel]:
    """The engine of every agent: tools, prompt and graph built once, one task per run."""

    def __init__(
        self,
        *,
        settings: AgentSettings,
        agent_kind: Literal["react", "gated_react", "supervisor"],
        output_model: type[OutputT],
        dependencies: AgentDependencies,
        extra_tools: Sequence[AgentTool] = (),
        gate: Gate | None = None,
    ) -> None:
        # ---- 1. The bound registered tools ----
        bound_tools = bind_tools(
            settings.tools,
            dependencies.tool_registry,
            provided_configurations=dependencies.provided_tool_configurations,
        )

        # ---- 2. The selected skills, and load_skill when there are any ----
        skills: list[Skill] = []

        for skill_name in settings.skills:
            if skill_name not in dependencies.skills:
                raise SkillNotFoundError(
                    f"Agent {settings.name} selects the unknown skill '{skill_name}'.",
                    details={"available_skills": ", ".join(sorted(dependencies.skills))},
                )

            skills.append(dependencies.skills[skill_name])

        skill_tools: list[AgentTool] = [LoadSkillTool(skills)] if skills else []

        # ---- 3. The extra tools; names are unique and emit_output is reserved ----
        tools_by_name: dict[ToolName, AgentTool] = {}

        for tool in [*bound_tools, *skill_tools, *extra_tools]:
            if tool.name == EMIT_OUTPUT_TOOL_NAME:
                raise DuplicateToolError(
                    f"The tool name '{EMIT_OUTPUT_TOOL_NAME}' is reserved for the output."
                )

            if tool.name in tools_by_name:
                raise DuplicateToolError(
                    f"Agent {settings.name} has two tools named '{tool.name}'."
                )

            tools_by_name[tool.name] = tool

        # ---- 4. The API tools list: sorted by name, emit_output last ----
        tool_parameters = (
            *(tools_by_name[name].tool_parameter for name in sorted(tools_by_name)),
            emit_output_tool_parameter(output_model),
        )

        # ---- 5. The system prompt ----
        prompt_variables = {
            **settings.prompt_variables,
            "agent_name": settings.name,
            "description": settings.description,
            "skills_index": skills_index_text(skills),
        }
        system_prompt = dependencies.prompts.render(settings.system_prompt, prompt_variables)

        # ---- 6. The compiled graph and the versions of every prompt this agent uses ----
        self._agent_kind = agent_kind
        self._output_model = output_model
        self._prompt_version_labels: tuple[str, ...] = (system_prompt.version_label,)

        if gate is not None:
            review_label = dependencies.prompts.version_label(gate.settings.review_prompt)
            self._prompt_version_labels += (gate.system_prompt.version_label, review_label)
        self._parts = LoopParts(
            settings=settings,
            output_model=output_model,
            system_prompt=system_prompt,
            tools=tools_by_name,
            tool_parameters=tool_parameters,
            gate=gate,
            dependencies=dependencies,
        )
        self._graph = build_agent_graph(self._parts)

    async def run(self, task: str, config: RunnableConfig) -> AgentResult[OutputT]:
        """Run one invocation on ``task`` and return its validated result (see the contract)."""
        settings, dependencies = self._parts.settings, self._parts.dependencies
        events = dependencies.events
        agent_name = AgentName(settings.name)

        # ---- 1 and 2. The effective call cap, the child config and its event scope ----
        context = read_run_context(config)
        max_calls = effective_max_model_calls(settings, context)
        child = child_runnable_config(
            config, agent_name=agent_name, recursion_limit=recursion_limit_for(max_calls)
        )
        scope = scope_of(read_run_context(child))

        # ---- 3. Started ----
        events.emit(
            AgentRunStarted(
                scope=scope,
                occurred_at=time.time(),
                agent_kind=self._agent_kind,
                task_preview=events.preview(task),
                prompt_version_labels=self._prompt_version_labels,
                git_commit=dependencies.git_commit,
                run_label=context.run_settings.run_label,
                run_tags=context.run_settings.tags,
            )
        )

        # ---- 4. The graph and its validated output; Finished is emitted either way ----
        started_at = time.perf_counter()
        error_code: str | None = None
        final = initial_agent_state(task)

        try:
            # Each streamed state replaces the last, so a failed run still knows what it used.
            async for state in self._graph.astream(final, child, stream_mode="values"):
                final = cast(AgentState, state)

            output = self._output_model.model_validate_json(
                json.dumps(final["output"]), strict=True
            )
        except BaseException as error:
            error_code = (
                str(error.error_code) if isinstance(error, HarnessError) else type(error).__name__
            )
            raise
        finally:
            usage = TokenUsage.from_dict(final["usage"])
            events.emit(
                AgentRunFinished(
                    scope=scope,
                    occurred_at=time.time(),
                    outcome="succeeded" if error_code is None else "failed",
                    model_call_count=final["model_call_count"],
                    usage=usage,
                    duration_seconds=time.perf_counter() - started_at,
                    error_code=error_code,
                )
            )

        return AgentResult(
            agent_name,
            output,
            cast(dict[str, object], final["output"]),
            usage,
            final["model_call_count"],
            self._prompt_version_labels,
            dependencies.git_commit,
        )
