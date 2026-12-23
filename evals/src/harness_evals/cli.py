"""``harness-evals``: judge the example workflow against a golden dataset.

Contract
--------
``main`` is the Click group, with one command:
- ``run --suite PATH --provider-config PATH --database PATH --output PATH``: runs every
  case of the suite, prints the report and writes it as JSON to ``--output``. All four
  options are required.

``--output`` is opened before the first model call, so a path that cannot be written fails
before anything is paid for.

Exit codes: 0 when every case passed, 3 when any case failed, 2 when the suite could not
finish (a ``HarnessError``, printed to stderr with ``error.render()``). Every other
exception, such as a wrong config file, propagates raw, which Python reports as 1.
"""

import asyncio
from pathlib import Path

import click

from base_harness.config import load_settings
from base_harness.errors import HarnessError
from base_harness.providers import ProviderSettingsDocument
from harness_evals.report import render_report, write_report_json
from harness_evals.runner import run_suite
from harness_evals.suite_settings import EvalSuiteSettings
from harness_graphs.workflow_settings import load_workflow_settings

EXISTING_FILE = click.Path(exists=True, dir_okay=False, path_type=Path)
OUTPUT_FILE = click.Path(dir_okay=False, path_type=Path)


@click.group()
def main() -> None:
    """AI-as-a-judge evals of the example sales analysis workflow."""


@main.command()
@click.option("--suite", type=EXISTING_FILE, required=True, help="Eval suite YAML file.")
@click.option("--provider-config", type=EXISTING_FILE, required=True, help="Provider YAML file.")
@click.option("--database", type=EXISTING_FILE, required=True, help="SQLite sales database.")
@click.option("--output", type=OUTPUT_FILE, required=True, help="JSON report to write.")
def run(suite: Path, provider_config: Path, database: Path, output: Path) -> None:
    """Run every case of a suite and score it."""
    suite_settings = load_settings(suite, EvalSuiteSettings)
    workflow_settings = load_workflow_settings()
    provider_settings = load_settings(provider_config, ProviderSettingsDocument).provider
    output.open("a", encoding="utf-8").close()

    try:
        result = asyncio.run(
            run_suite(
                suite_settings,
                workflow_settings=workflow_settings,
                provider_settings=provider_settings,
                database_path=database,
            )
        )
    except HarnessError as error:
        click.echo(error.render(), err=True)
        raise SystemExit(2) from error

    click.echo(render_report(result))
    write_report_json(result, output)

    if not all(case.passed for case in result.cases):
        raise SystemExit(3)
