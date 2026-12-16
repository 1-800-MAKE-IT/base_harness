"""Unit tests for the ``base-harness-prompts`` command line, run in process (no git).

Contract under test
-------------------
- ``check`` exits 1 and lists the stale names until ``record`` (exit 0, one line per
  change) has written the manifest; then ``check`` exits 0.
- Any ``HarnessError`` exits 2 with ``HarnessError.render()`` on stderr.
- ``prepare-commit-msg`` with source ``merge`` leaves the message untouched (it returns
  before consulting git).

The git-backed commands (``pre-commit``, ``prepare-commit-msg``) run end to end in the
integration tests, through the real hooks.
"""

from pathlib import Path

import pytest

from base_harness.prompts.versioning_cli import main


def test_check_fails_until_record_writes_the_manifest(
    greeting_prompts: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["check", str(greeting_prompts)]) == 1
    assert f"{greeting_prompts}: stale prompt versions: greeting" in capsys.readouterr().out

    assert main(["record", str(greeting_prompts)]) == 0
    assert f"{greeting_prompts}: greeting new at v1" in capsys.readouterr().out

    assert main(["check", str(greeting_prompts)]) == 0


def test_harness_errors_exit_2_with_the_rendered_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["record", str(tmp_path / "absent")])

    assert exit_code == 2
    assert capsys.readouterr().err.startswith("Error [prompt.not_found]:")


def test_prepare_commit_message_ignores_merges(tmp_path: Path) -> None:
    message_file = tmp_path / "COMMIT_EDITMSG"
    message_file.write_bytes(b"Merge branch 'feature'\n")

    assert main(["prepare-commit-msg", str(message_file), "merge"]) == 0
    assert message_file.read_bytes() == b"Merge branch 'feature'\n"
