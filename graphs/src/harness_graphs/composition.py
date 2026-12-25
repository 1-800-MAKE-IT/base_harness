"""The composition root: constructs the workflow's agents in code and runs one question.

Contract
--------
Public names:
- ``build_agents(settings, dependencies) -> (planner, analyst, reporter)``: a
  ``ReactAgent``, a ``SupervisorAgent`` over the ``sql_analyst`` ``ReactAgent``, and a
  ``GatedReactAgent``, each with its output model.
- ``open_sales_analysis(settings, provider_settings, *, database_path,
  extra_prompt_directories)``: an async context manager that opens a harness, builds the
  agents and yields ``(harness, workflow)``. ``database_path`` is a run-time value, so it
  reaches the ``sqlite_query`` tool from here and not from the YAML. The evals open the
  workflow through it too, adding their own prompts directory.
- ``WorkflowRunResult``: the validated ``report`` and the run's ``metrics``.
- ``async run_sales_analysis(*, question, settings, provider_settings, database_path,
  run_settings) -> WorkflowRunResult``: opens the workflow and runs it once on a fresh
  thread. ``run_settings`` cascades to every agent and subagent through the
  ``RunnableConfig``.

Errors propagate unchanged; the harness is closed first.

This module does NOT parse command lines (``cli.py`` does).
"""

import json
from collections.abc import AsyncIterator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from langgraph.graph.state import CompiledStateGraph

from base_harness.agents import (
    Agent,
    AgentDependencies,
    GatedReactAgent,
    ReactAgent,
    SupervisorAgent,
)
from base_harness.composition import Harness, open_harness
from base_harness.observability import MetricsSnapshot
from base_harness.prompts import git_commit_of
from base_harness.providers import ProviderSettings
from base_harness.runtime import RunSettings, read_run_context
from base_harness.tool_library import SQLITE_QUERY_TOOL, SqliteQueryConfiguration
from base_harness.types import new_thread_id
from harness_graphs.output_models import Analysis, AnalysisPlan, Report, SqlFindings
from harness_graphs.workflow_builder import build_sales_analysis_workflow
from harness_graphs.workflow_settings import (
    WorkflowSettings,
    graphs_prompt_directory,
    graphs_skills_directory,
)
from harness_graphs.workflow_state import SalesAnalysisState, initial_state

# ---- Agents ----


def build_agents(
    settings: WorkflowSettings, dependencies: AgentDependencies
) -> tuple[Agent, Agent, Agent]:
    """Construct the planner, the analyst (with its subagent) and the reporter."""
    planner = ReactAgent(settings.planner, output_model=AnalysisPlan, dependencies=dependencies)
    sql_analyst = ReactAgent(
        settings.sql_analyst, output_model=SqlFindings, dependencies=dependencies
    )
    analyst = SupervisorAgent(
        settings.analyst,
        subagents=[sql_analyst],
        output_model=Analysis,
        dependencies=dependencies,
    )
    reporter = GatedReactAgent(
        settings.reporter,
        settings.reporter_gate,
        output_model=Report,
        dependencies=dependencies,
    )

    return planner, analyst, reporter


# ---- The opened workflow ----


@asynccontextmanager
async def open_sales_analysis(
    settings: WorkflowSettings,
    provider_settings: ProviderSettings,
    *,
    database_path: Path,
    extra_prompt_directories: Sequence[Path],
) -> AsyncIterator[tuple[Harness, CompiledStateGraph[SalesAnalysisState, Any, Any, Any]]]:
    """Open a harness and yield it with the compiled workflow."""
    async with open_harness(
        settings.runtime,
        provider_settings,
        tool_definitions=(),
        provided_tool_configurations={
            SQLITE_QUERY_TOOL.name: SqliteQueryConfiguration(database_path=database_path)
        },
        prompt_directories=[*extra_prompt_directories, graphs_prompt_directory()],
        skills_directory=graphs_skills_directory(),
        git_commit=git_commit_of(Path(__file__).parent),
    ) as harness:
        planner, analyst, reporter = build_agents(settings, harness.agent_dependencies)

        yield (
            harness,
            build_sales_analysis_workflow(
                planner=planner,
                analyst=analyst,
                reporter=reporter,
                checkpointer=harness.checkpointer,
            ),
        )


# ---- One run ----


@dataclass(frozen=True, slots=True)
class WorkflowRunResult:
    """The report of one run and what the run used."""

    report: Report
    metrics: MetricsSnapshot


async def run_sales_analysis(
    *,
    question: str,
    settings: WorkflowSettings,
    provider_settings: ProviderSettings,
    database_path: Path,
    run_settings: RunSettings,
) -> WorkflowRunResult:
    """Answer ``question`` from the sales database with one run of the workflow."""
    async with open_sales_analysis(
        settings, provider_settings, database_path=database_path, extra_prompt_directories=()
    ) as (harness, workflow):
        config = harness.root_config(thread_id=new_thread_id(), run_settings=run_settings)
        final = await workflow.ainvoke(initial_state(question), config)

        # Through JSON, because the state holds lists where the strict model wants tuples.
        report = Report.model_validate_json(json.dumps(final["report"]), strict=True)
        metrics = harness.metrics.finish_run(read_run_context(config).run_identifier)

        return WorkflowRunResult(report, metrics)
