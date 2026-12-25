"""Runs an eval suite: any workflow answers each case and the judge scores it.

Contract
--------
Public names:
- ``CaseResult``: one case's ``score``, ``passed``, ``reasoning`` and ``report_json``.
- ``SuiteResult``: every ``CaseResult`` in suite order, the ``pass_rate`` (0 to 1), the
  suite's ``pass_threshold``, the process-wide ``metrics`` (workflow and judge together,
  prompt versions included) and the application's ``git_commit``.
- ``AnswerQuestion``: the workflow under test, as one async function ``(question, config)
  -> report JSON``. It must run under ``config``, which carries the case's thread and budget.
- ``async run_suite(suite, *, harness, answer_question) -> SuiteResult``: runs the cases one
  after another on the caller's open harness. Each case has its own thread, run identifier
  and budget, shared by its workflow and its judge.
- ``evals_prompt_directory()``: this package's prompts directory, which the caller adds to
  its harness so that the judge finds its prompt.

Errors propagate unchanged and stop the suite, without a report: a case that cannot run is not
a low score. What the finished cases did is in the trace and the JSONL file.

This module does NOT know any workflow (``cli.py`` does) or print results (``report.py``
does).
"""

import importlib.resources
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path

from langchain_core.runnables import RunnableConfig

from base_harness.agents import ReactAgent
from base_harness.composition import Harness
from base_harness.observability import MetricsSnapshot
from base_harness.runtime import RunSettings, read_run_context
from base_harness.types import new_thread_id
from harness_evals.judge import JudgeVerdict, judge_task
from harness_evals.suite_settings import EvalSuiteSettings

type AnswerQuestion = Callable[[str, RunnableConfig], Awaitable[dict[str, object]]]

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
    pass_threshold: int
    metrics: MetricsSnapshot
    git_commit: str | None


# ---- Running ----


def evals_prompt_directory() -> Path:
    """Return this package's prompts directory."""
    return Path(str(importlib.resources.files("harness_evals") / "prompts"))


async def run_suite(
    suite: EvalSuiteSettings, *, harness: Harness, answer_question: AnswerQuestion
) -> SuiteResult:
    """Run and judge every case of ``suite``, one after another."""
    dependencies = harness.agent_dependencies
    judge = ReactAgent(suite.judge, output_model=JudgeVerdict, dependencies=dependencies)

    # ---- Each case: run, judge, score ----
    results: list[CaseResult] = []

    for case in suite.cases:
        config = harness.root_config(thread_id=new_thread_id(), run_settings=RunSettings())
        report_json = await answer_question(case.question, config)
        verdict = (await judge.run(judge_task(case, report_json), config)).output

        results.append(
            CaseResult(
                case_id=case.case_id,
                score=verdict.score,
                passed=verdict.score >= suite.pass_threshold,
                reasoning=verdict.reasoning,
                report_json=report_json,
            )
        )
        harness.metrics.finish_run(read_run_context(config).run_identifier)

    # ---- The suite's totals ----
    pass_rate = sum(result.passed for result in results) / len(results)

    return SuiteResult(
        cases=tuple(results),
        pass_rate=pass_rate,
        pass_threshold=suite.pass_threshold,
        metrics=harness.metrics.snapshot(),
        git_commit=dependencies.git_commit,
    )
