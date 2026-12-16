"""Integration tests for the ``base-harness-prompts`` commands, run in process in a real repository.

Contract under test
-------------------
- ``check <prompts_directory>`` exits 1, listing the stale names on stdout and the
  ``record`` hint on stderr, until ``record`` (exit 0, one line per change against
  ``HEAD``) has written the manifest; then it exits 0.
- ``check --staged`` (run from inside the repository) exits 1 with the staging hint while
  a staged template lacks its staged manifest, and 0 once both are staged.

The same ``check --staged`` runs as a real subprocess through the hook in the hooks test.
Real repositories under ``tmp_path``.
"""

from collections.abc import Callable
from pathlib import Path

import pytest

from base_harness.prompts.versioning_cli import main

type GitCommand = Callable[..., str]


def test_check_fails_until_record_writes_the_manifest(
    greeting_prompts_directory: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    directory_argument = str(greeting_prompts_directory)

    assert main(["check", directory_argument]) == 1
    stale_output = capsys.readouterr()
    assert f"{directory_argument}: stale prompt versions: greeting" in stale_output.out
    assert "base-harness-prompts record" in stale_output.err

    assert main(["record", directory_argument]) == 0
    assert f"{directory_argument}: greeting new at v1" in capsys.readouterr().out

    assert main(["check", directory_argument]) == 0


def test_check_staged_requires_the_manifest_to_be_staged_with_its_templates(
    greeting_prompts_directory: Path,
    git: GitCommand,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    main(["record", str(greeting_prompts_directory)])
    git("add", "app/prompts/greeting.md.j2", "app/prompts/fragments/sign_off.md.j2")
    monkeypatch.chdir(greeting_prompts_directory)
    capsys.readouterr()

    assert main(["check", "--staged"]) == 1
    assert "together with its prompt_versions.json" in capsys.readouterr().err

    git("add", "app/prompts/prompt_versions.json")
    assert main(["check", "--staged"]) == 0
