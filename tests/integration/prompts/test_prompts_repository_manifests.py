"""This repository's own prompt manifests are current: the backstop for commits that skip hooks.

Contract under test
-------------------
Merges, rebases, cherry-picks and reverts never run the pre-commit hook, and a clone may
not have installed it. So this test reads the directories that ``.githooks/pre-commit``
passes to ``base-harness-prompts check`` and requires ``stale_prompts`` to be empty for
every one of them, against this repository's real ``HEAD``. The hook must name at least
one directory, so the test can never pass vacuously.

Reads this repository through the read-only ``git show``; writes nothing.
"""

import shlex
from pathlib import Path

from base_harness.prompts import stale_prompts

REPOSITORY_ROOT = Path(__file__).resolve().parents[3]
CHECK_COMMAND = "base-harness-prompts check"


def hook_directories() -> list[str]:
    hook_text = (REPOSITORY_ROOT / ".githooks" / "pre-commit").read_text(encoding="utf-8")
    command_line = next(line for line in hook_text.splitlines() if CHECK_COMMAND in line)
    tokens = shlex.split(command_line)
    return tokens[tokens.index("check") + 1 :]


def test_every_prompts_directory_named_in_the_pre_commit_hook_is_current() -> None:
    directories = hook_directories()

    stale = {directory: stale_prompts(REPOSITORY_ROOT / directory) for directory in directories}

    assert directories
    assert stale == dict.fromkeys(directories, ())
