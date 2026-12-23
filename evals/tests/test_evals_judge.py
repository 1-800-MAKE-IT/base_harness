"""Unit test for ``harness_evals.judge``.

Contract under test
-------------------
``judge_task`` gives the judge the question, every expected fact on its own line and the
report as JSON with sorted keys, so the same case always renders the same text.

``JudgeVerdict`` is exercised end to end by ``test_evals_cli.py``.
"""

from harness_evals.judge import judge_task
from harness_evals.suite_settings import GoldenCase


def test_the_judge_task_lists_every_fact_and_the_report() -> None:
    case = GoldenCase(
        case_id="units",
        question="Which region leads?",
        expected_facts=("South leads.", "South sold 188."),
    )

    task = judge_task(case, {"title": "Units", "summary": "South."})

    assert task == (
        "Question: Which region leads?\n\n"
        "Expected facts:\n- South leads.\n- South sold 188.\n\n"
        'Report (JSON):\n{\n  "summary": "South.",\n  "title": "Units"\n}'
    )
