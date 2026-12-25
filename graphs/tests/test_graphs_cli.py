"""End to end: the ``harness-graphs run`` command against ``FakeClaudeServer``.

Contract under test (``cli.py`` and everything it composes)
----------------------------------------------------------
The real CLI, config, prompts, skills, database and SDK run; only the model is scripted,
one script per agent, routed by its system prompt's ``You are <name>.`` marker:
1. ``run`` exits 0 and prints the report and the usage summary; on the wire the analyst
   delegates to ``sql_analyst``, whose ``sqlite_query`` call returns real rows;
2. ``--model`` changes the model of every agent and subagent, and not the verifier's;
3. a ``HarnessError`` ends the command with a readable message on stderr and exit code 1.
"""

import json
from pathlib import Path

from click.testing import CliRunner, Result

from base_harness.testing import (
    ClaudeSurface,
    FakeClaudeServer,
    RequestJournal,
    RoutedPolicy,
    ScriptedPolicy,
    SimulatedModelPolicy,
    emit_output_reply,
    refusal_reply,
    text_reply,
    tool_use_reply,
)
from harness_graphs.cli import main
from harness_graphs.sample_database import create_sample_database

QUESTION = "Which region sold the most units?"
SQL = "SELECT region, sum(quantity) AS units FROM sales GROUP BY region ORDER BY units DESC LIMIT 1"
VERIFIER_MARKER = "strict reviewer"


def scripted_model() -> RoutedPolicy:
    finding = {"question": "Units per region?", "answer": "South sold 188."}
    report = {"title": "Units → region", "summary": "South leads.", "key_points": ["South: 188"]}
    verdict = json.dumps({"approved": True, "feedback": ""})

    return RoutedPolicy(
        {
            VERIFIER_MARKER: ScriptedPolicy([text_reply(verdict)]),
            "You are planner.": ScriptedPolicy(
                [emit_output_reply({"questions": ["Units per region?"]})]
            ),
            "You are analyst.": ScriptedPolicy(
                [
                    tool_use_reply("delegate_to_sql_analyst", {"task": "Units per region?"}),
                    emit_output_reply({"findings": [finding]}),
                ]
            ),
            "You are sql_analyst.": ScriptedPolicy(
                [
                    tool_use_reply("sqlite_query", {"sql": SQL}),
                    emit_output_reply({"answer": "South sold 188.", "queries": [SQL]}),
                ]
            ),
            "You are reporter.": ScriptedPolicy([emit_output_reply(report)]),
        }
    )


def run_command(
    tmp_path: Path, *extra_arguments: str, model: SimulatedModelPolicy | None = None
) -> tuple[Result, RequestJournal]:
    database_path = tmp_path / "sales.sqlite"
    create_sample_database(database_path)
    provider_config = tmp_path / "provider.yaml"

    with FakeClaudeServer(model or scripted_model()) as server:
        base_url = server.base_url_for(ClaudeSurface.ANTHROPIC)
        provider_config.write_text(
            f"provider: {{kind: anthropic, base_url: '{base_url}'}}\n", encoding="utf-8"
        )
        paths = ["--provider-config", str(provider_config), "--database", str(database_path)]
        result = CliRunner().invoke(
            main, ["run", QUESTION, *paths, *extra_arguments], catch_exceptions=False
        )

    server.journal.assert_no_failures()
    return result, server.journal


def test_run_prints_the_report_and_delegates_real_sql(tmp_path: Path) -> None:
    result, journal = run_command(tmp_path)

    assert result.exit_code == 0
    report_text = "Units → region\nSouth leads.\n- South: 188\n\n"
    assert f"{report_text}claude-haiku-5-5: 2 calls" in result.stdout
    assert "\nclaude-sonnet-5-6: 5 calls" in result.stdout
    assert result.stdout.splitlines()[-1].startswith("total: 7 calls, 70 input tokens")

    analyst_request, reporter_request = (
        next(request for request in journal.requests if marker in request.system_text)
        for marker in ("You are analyst.", "You are reporter.")
    )
    analyst_task, reporter_task = analyst_request.last_user_text, str(reporter_request.messages[0])
    assert QUESTION in analyst_task
    assert "Units per region?" in analyst_task
    assert QUESTION in reporter_task
    assert "South sold 188." in reporter_task

    tool_results = {
        str(block["content"]) for request in journal.requests for block in request.last_tool_results
    }
    assert '{"columns": ["region", "units"], "rows": [["south", 188]], "truncated": false}' in (
        tool_results
    )
    assert json.dumps({"answer": "South sold 188.", "queries": [SQL]}) in tool_results


def test_the_model_option_reaches_every_agent_but_not_the_verifier(tmp_path: Path) -> None:
    result, journal = run_command(tmp_path, "--model", "claude-opus-5-6")

    assert result.exit_code == 0
    models = [
        (VERIFIER_MARKER in request.system_text, request.model_identifier)
        for request in journal.requests
    ]
    assert models == [(False, "claude-opus-5-6")] * 6 + [(True, "claude-sonnet-5-6")]


def test_a_harness_error_is_readable_and_exits_with_code_1(tmp_path: Path) -> None:
    refusing_model = ScriptedPolicy([refusal_reply()])

    result, _ = run_command(tmp_path, model=refusing_model)

    assert result.exit_code == 1
    assert "[model.refused]" in result.stderr
    assert "Traceback" not in result.stderr
