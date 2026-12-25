"""Turns a ``SuiteResult`` into console text and a JSON file.

Contract
--------
Public names:
- ``render_report(result) -> str``: one line per case (id, score out of 5, PASS or FAIL),
  the pass rate as a whole percentage, then the usage summary per model.
- ``write_report_json(result, path) -> None``: writes the same result as indented UTF-8
  JSON with sorted keys, plus what makes two runs comparable: each case's reasoning and
  report, the pass mark, the prompt versions, the git commit and each model's usage. An
  existing file is replaced.

Errors: a path that cannot be written raises the raw ``OSError``.

This module does NOT run cases (``runner.py`` does) or choose exit codes (``cli.py`` does).
"""

import json
from pathlib import Path

from harness_evals.runner import SuiteResult


def render_report(result: SuiteResult) -> str:
    """Return the console report."""
    case_lines = [
        f"{case.case_id}  score {case.score}/5  {'PASS' if case.passed else 'FAIL'}"
        for case in result.cases
    ]
    pass_rate_line = f"pass rate: {result.pass_rate * 100:.0f}%"

    return "\n".join([*case_lines, pass_rate_line, *result.metrics.summary_lines()])


def write_report_json(result: SuiteResult, path: Path) -> None:
    """Write the full result to ``path``."""
    document = {
        "cases": [
            {
                "case_id": case.case_id,
                "score": case.score,
                "passed": case.passed,
                "reasoning": case.reasoning,
                "report": case.report_json,
            }
            for case in result.cases
        ],
        "pass_rate": result.pass_rate,
        "pass_threshold": result.pass_threshold,
        "prompt_versions": list(result.metrics.prompt_version_labels),
        "git_commit": result.git_commit,
        "models": {
            model: metrics.model_dump(mode="json")
            for model, metrics in result.metrics.models.items()
        },
        "total_usage": result.metrics.total_usage.to_dict(),
        "total_estimated_cost": result.metrics.total_estimated_cost,
    }

    path.write_text(json.dumps(document, indent=2, sort_keys=True) + "\n", encoding="utf-8")
