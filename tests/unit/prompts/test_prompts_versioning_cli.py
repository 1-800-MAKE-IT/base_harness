"""Unit tests for the ``base-harness-prompts`` command line, run in process (no git).

Contract under test
-------------------
- Any ``HarnessError`` exits 2 with ``HarnessError.render()`` on stderr.
- ``check`` takes either prompts directories or ``--staged``: both, or neither, is an
  argparse usage error (``SystemExit`` 2).

Every command needs a git repository once it gets past its arguments, so ``record`` and
``check`` themselves run in the integration tests (in-process CLI and the real hook).
"""

from pathlib import Path

import pytest

from base_harness.prompts.versioning_cli import main


def test_harness_errors_exit_2_with_the_rendered_error(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    exit_code = main(["record", str(tmp_path / "absent")])

    assert exit_code == 2
    assert capsys.readouterr().err.startswith("Error [prompt.not_found]:")


@pytest.mark.parametrize(
    "arguments", [["check"], ["check", "--staged", "prompts"]], ids=["neither", "both"]
)
def test_check_takes_directories_or_staged(arguments: list[str]) -> None:
    with pytest.raises(SystemExit) as raised:
        main(arguments)

    assert raised.value.code == 2
