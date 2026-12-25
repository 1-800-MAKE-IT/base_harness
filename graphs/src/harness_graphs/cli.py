"""``harness-graphs``: create the sample database and run the sales analysis workflow.

Contract
--------
``main`` is the Click group, with two commands:
- ``create-sample-database PATH``: creates the database and prints its path.
- ``run QUESTION --provider-config PATH --database PATH [--run-label TEXT]
  [--model MODEL_ID]``: runs the workflow once and prints the report's title,
  summary and key points, a blank line, then the usage summary per model.
  - ``--provider-config`` names the YAML file that chooses the Anthropic API or Bedrock;
  - ``--model`` overrides the model of every agent and subagent for this run through the
    ``RunnableConfig`` cascade (the gate's verifier keeps its own model).

Errors: a ``HarnessError`` prints ``error.render()`` to stderr and exits with code 1.
Every other exception, such as a wrong config file, propagates raw.

The result is written as UTF-8 bytes: redirected output on Windows would otherwise use the
system code page and lose a paid report to one character it cannot encode.

No option has a default value; an absent optional one is ``None``.
"""

import asyncio
from pathlib import Path

import click

from base_harness.config import load_settings
from base_harness.errors import HarnessError
from base_harness.providers import ProviderSettingsDocument
from base_harness.runtime import AgentRuntimeOverrides, RunSettings
from base_harness.types import validate_model_identifier
from harness_graphs.composition import WorkflowRunResult, run_sales_analysis
from harness_graphs.sample_database import create_sample_database
from harness_graphs.workflow_settings import load_workflow_settings

EXISTING_FILE = click.Path(exists=True, dir_okay=False, path_type=Path)


@click.group()
def main() -> None:
    """Example three-stage sales analysis workflow built from base-harness agents."""


# ---- create-sample-database ----


@main.command("create-sample-database")
@click.argument("path", type=click.Path(path_type=Path))
def create_sample_database_command(path: Path) -> None:
    """Create the sample sales database at PATH (which must not exist)."""
    create_sample_database(path)
    click.echo(path)


# ---- run ----


@main.command()
@click.argument("question")
@click.option("--provider-config", type=EXISTING_FILE, required=True, help="Provider YAML file.")
@click.option("--database", type=EXISTING_FILE, required=True, help="SQLite sales database.")
@click.option("--run-label", help="Label shown in the trace; absent: none.")
@click.option("--model", help="Model id for every agent in this run; absent: as configured.")
def run(
    *,
    question: str,
    provider_config: Path,
    database: Path,
    run_label: str | None,
    model: str | None,
) -> None:
    """Answer QUESTION from the sales database."""
    settings = load_workflow_settings()
    provider_settings = load_settings(provider_config, ProviderSettingsDocument).provider

    try:
        # One flag reaches every agent and subagent through the RunnableConfig cascade.
        overrides = AgentRuntimeOverrides(
            model_identifier=None if model is None else validate_model_identifier(model)
        )
        result = asyncio.run(
            run_sales_analysis(
                question=question,
                settings=settings,
                provider_settings=provider_settings,
                database_path=database,
                run_settings=RunSettings(run_label=run_label, default_overrides=overrides),
            )
        )
    except HarnessError as error:
        click.echo(error.render(), err=True)
        raise SystemExit(1) from error

    _print_result(result)


def _print_result(result: WorkflowRunResult) -> None:
    """Print the report, then the usage summary, as UTF-8."""
    report = result.report
    lines = [
        report.title,
        report.summary,
        *(f"- {key_point}" for key_point in report.key_points),
        "",
        *result.metrics.summary_lines(),
    ]

    click.echo("\n".join(lines).encode("utf-8"))
