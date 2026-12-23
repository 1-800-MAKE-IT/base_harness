"""End to end: the ``harness-evals run`` command against ``FakeClaudeServer``.

Contract under test (``cli.py`` and everything it composes)
----------------------------------------------------------
A two-case suite runs the real workflow and the real judge agent, with scripted model
replies per agent. The judge scores one case 4, the pass mark, and the other 2, so the
command prints one PASS and one FAIL, writes the JSON report and exits with 3. The judge
reads the report the workflow wrote for that case.
"""

import json
import re
from pathlib import Path

import pytest
from click.testing import CliRunner

from base_harness.prompts import git_commit_of
from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    RoutedPolicy,
    ScriptedPolicy,
    emit_output_reply,
    text_reply,
)
from harness_evals.cli import main
from harness_graphs.sample_database import create_sample_database

SUITE = """
cases:
  - {case_id: good_case, question: "Which region leads?", expected_facts: [South leads.]}
  - {case_id: bad_case, question: "Which category leads?", expected_facts: [Furniture leads.]}
judge:
  name: judge
  description: Scores reports.
  model: {model_identifier: claude-sonnet-5-6}
  system_prompt: judge_system
"""


def report(title: str) -> dict[str, object]:
    return {"title": title, "summary": "Summary.", "key_points": ["Point."]}


def scripted_model() -> RoutedPolicy:
    plan = emit_output_reply({"questions": ["Units?"]})
    analysis = emit_output_reply({"findings": [{"question": "Units?", "answer": "188."}]})
    approval = text_reply(json.dumps({"approved": True, "feedback": ""}))

    return RoutedPolicy(
        {
            "strict reviewer": ScriptedPolicy([approval, approval]),
            "You are planner.": ScriptedPolicy([plan, plan]),
            "You are analyst.": ScriptedPolicy([analysis, analysis]),
            "You are reporter.": ScriptedPolicy(
                [emit_output_reply(report("First")), emit_output_reply(report("Second"))]
            ),
            "You are judge.": ScriptedPolicy(
                [
                    emit_output_reply({"score": 4, "reasoning": "Correct."}),
                    emit_output_reply({"score": 2, "reasoning": "Wrong."}),
                ]
            ),
        }
    )


@pytest.mark.usefixtures("restored_logging")
def test_run_scores_each_case_and_fails_the_suite_on_a_low_score(tmp_path: Path) -> None:
    suite_path, provider_path = tmp_path / "suite.yaml", tmp_path / "provider.yaml"
    database_path, output_path = tmp_path / "sales.sqlite", tmp_path / "report.json"
    suite_path.write_text(SUITE, encoding="utf-8")
    create_sample_database(database_path)

    with FakeClaudeServer(scripted_model()) as server:
        base_url = server.base_url_for(ClaudeSurface.ANTHROPIC)
        provider_path.write_text(
            f"provider: {{kind: anthropic, base_url: '{base_url}'}}\n", encoding="utf-8"
        )
        paths = ["--suite", str(suite_path), "--provider-config", str(provider_path)]
        paths += ["--database", str(database_path), "--output", str(output_path)]
        result = CliRunner().invoke(main, ["run", *paths], catch_exceptions=False)

    server.journal.assert_no_failures()
    assert result.exit_code == 3
    assert result.stdout.splitlines()[:4] == [
        "good_case  score 4/5  PASS",
        "bad_case  score 2/5  FAIL",
        "pass rate: 50%",
        "claude-sonnet-5-6: 10 calls, 100 input tokens (0 cache reads), 50 output tokens, "
        "cost unknown",
    ]

    document = json.loads(output_path.read_text(encoding="utf-8"))
    assert document["pass_rate"] == 0.5
    assert [label.split("@")[0] for label in document["prompt_versions"]] == [
        "gate_review",
        "gate_verifier_system",
        "judge_system",
        "react_agent_system",
    ]
    assert document["git_commit"] == git_commit_of(Path(__file__).parent)
    assert document["total_usage"]["input_tokens"] == 100
    assert document["cases"][1] == {
        "case_id": "bad_case",
        "score": 2,
        "passed": False,
        "reasoning": "Wrong.",
        "report": report("Second"),
    }

    # One thread per case, shared by its workflow and its judge.
    threads = re.findall(r"> Entering agent \w+ .*?\[thread (\w+)", result.stderr)
    assert len(threads) == 8
    assert len(set(threads[:4])) == len(set(threads[4:])) == 1
    assert threads[0] != threads[4]

    judge_requests = [r for r in server.journal.requests if "You are judge." in r.system_text]
    assert '"title": "Second"' in json.dumps(judge_requests[1].messages).replace('\\"', '"')
