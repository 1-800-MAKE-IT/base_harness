"""The judge's output model and its task text.

Contract
--------
Public names:
- ``JudgeVerdict``: a ``score`` from 1 to 5 and the ``reasoning`` behind it. It is the
  output model of the judge, an ordinary ``ReactAgent``.
- ``judge_task(case, report_json) -> str``: the question, one line per expected fact, and
  the report as indented JSON with sorted keys.

The scoring rules are in the judge's prompt (``prompts/judge_system.md.j2``) and the pass
mark is in the suite, so this module decides neither.
"""

import json
from collections.abc import Mapping

from pydantic import Field

from base_harness.config import HarnessDataModel
from harness_evals.suite_settings import GoldenCase


class JudgeVerdict(HarnessDataModel):
    """How well a report states the expected facts."""

    score: int = Field(ge=1, le=5)
    reasoning: str = Field(min_length=1)


def judge_task(case: GoldenCase, report_json: Mapping[str, object]) -> str:
    """Return the judge's task for one case and the report the workflow wrote."""
    facts = "\n".join(f"- {fact}" for fact in case.expected_facts)
    report = json.dumps(report_json, indent=2, sort_keys=True)

    return f"Question: {case.question}\n\nExpected facts:\n{facts}\n\nReport (JSON):\n{report}"
