"""Runs an eval suite: the example workflow answers each case and the judge scores it.

Contract
--------
Public names:
- ``CaseResult``: one case's ``score``, ``passed``, ``reasoning`` and ``report_json``.
- ``SuiteResult``: every ``CaseResult`` in suite order, the ``pass_rate`` (0 to 1) and the
  process-wide ``metrics``, workflow and judge together.
- ``async run_suite(suite, *, workflow_settings, provider_settings, database_path) ->
  SuiteResult``: opens one harness, builds the agents and the workflow once, then runs the
  cases one after another. Each case has its own thread, run identifier and budget, shared
  by its workflow and its judge.
- ``evals_prompt_directory()``: this package's prompts directory.

Errors propagate unchanged and stop the suite: a case that cannot run is not a low score.

This module does NOT print or write results (``report.py`` does).
"""

import importlib.resources
from dataclasses import dataclass
from pathlib import Path

from base_harness.agents import ReactAgent
from base_harness.composition import open_harness
from base_harness.observability import MetricsSnapshot
from base_harness.providers import ProviderSettings
from base_harness.runtime import RunSettings, read_run_context
from base_harness.tool_library import SqliteQueryConfiguration
from base_harness.types import ToolName, new_thread_id
from harness_evals.judge import JudgeVerdict, judge_task
from harness_evals.suite_settings import EvalSuiteSettings
from harness_graphs.composition import build_agents
from harness_graphs.workflow_builder import build_sales_analysis_workflow
from harness_graphs.workflow_settings import (
    WorkflowSettings,
    graphs_prompt_directory,
    graphs_skills_directory,
)
from harness_graphs.workflow_state import initial_state

# ---- Results ----


@dataclass(frozen=True, slots=True)
class CaseResult:
    """The verdict on one case and the report it judged."""

    case_id: str
    score: int
    passed: bool
    reasoning: str
    report_json: dict[str, object]


@dataclass(frozen=True, slots=True)
class SuiteResult:
    """Every case's result and what the whole suite used."""

    cases: tuple[CaseResult, ...]
    pass_rate: float
    metrics: MetricsSnapshot


# ---- Running ----


def evals_prompt_directory() -> Path:
    """Return this package's prompts directory."""
    return Path(str(importlib.resources.files("harness_evals") / "prompts"))


async def run_suite(
    suite: EvalSuiteSettings,
    *,
    workflow_settings: WorkflowSettings,
    provider_settings: ProviderSettings,
    database_path: Path,
) -> SuiteResult:
    """Run and judge every case of ``suite``, one after another."""
    # ---- 1. One harness for the whole suite ----
    async with open_harness(
        workflow_settings.runtime,
        provider_settings,
        tool_definitions=(),
        provided_tool_configurations={
            ToolName("sqlite_query"): SqliteQueryConfiguration(database_path=database_path)
        },
        prompt_directories=[evals_prompt_directory(), graphs_prompt_directory()],
        skills_directory=graphs_skills_directory(),
    ) as harness:
        # ---- 2. The workflow and the judge ----
        planner, analyst, reporter = build_agents(workflow_settings, harness.agent_dependencies)
        workflow = build_sales_analysis_workflow(
            planner=planner,
            analyst=analyst,
            reporter=reporter,
            checkpointer=harness.checkpointer,
        )
        judge = ReactAgent(
            suite.judge, output_model=JudgeVerdict, dependencies=harness.agent_dependencies
        )

        # ---- 3. Each case: run, judge, score ----
        results: list[CaseResult] = []

        for case in suite.cases:
            config = harness.root_config(thread_id=new_thread_id(), run_settings=RunSettings())
            final = await workflow.ainvoke(initial_state(case.question), config)
            verdict = (await judge.run(judge_task(case, final["report"]), config)).output

            results.append(
                CaseResult(
                    case_id=case.case_id,
                    score=verdict.score,
                    passed=verdict.score >= suite.pass_threshold,
                    reasoning=verdict.reasoning,
                    report_json=final["report"],
                )
            )
            harness.metrics.finish_run(read_run_context(config).run_identifier)

        # ---- 4. The suite's totals ----
        pass_rate = sum(result.passed for result in results) / len(results)

        return SuiteResult(tuple(results), pass_rate, harness.metrics.snapshot())
