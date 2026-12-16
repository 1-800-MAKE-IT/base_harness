"""End-to-end test of the real ``.githooks/pre-commit`` running ``base-harness-prompts check``.

Contract under test
-------------------
With ``core.hooksPath`` pointing at the repository's own ``.githooks`` (the hook runs
``uv run --no-sync base-harness-prompts check --staged`` as a real subprocess):
- a commit that stages prompts without their recorded manifest is rejected: git exits
  non-zero, the hint names ``base-harness-prompts record`` and nothing is committed;
- after ``record`` and staging the manifest, the same commit succeeds, commits ``v1``
  and leaves the working tree clean: the hook never edits anything.

The staleness rules themselves are covered by the index-check tests, which call the same
operation without the hook's process start-up cost (each hook run imports the library,
several seconds on Windows).

Real git and uv subprocesses under ``tmp_path``, offline (see the package conftest).
"""

import json
from collections.abc import Callable
from pathlib import Path

import pytest

from base_harness.prompts import record_working_tree

type GitCommand = Callable[..., str]
type GitOutcome = Callable[..., tuple[int, str]]
type Committer = Callable[[str], str]

IDENTITY = ("-c", "user.name=t", "-c", "user.email=t@example.invalid")


@pytest.mark.slow
def test_the_pre_commit_hook_rejects_unrecorded_prompts_and_edits_nothing(
    greeting_prompts_directory: Path,
    git: GitCommand,
    git_outcome: GitOutcome,
    commit: Committer,
    real_hooks_directory: Path,
) -> None:
    git("config", "core.hooksPath", real_hooks_directory.as_posix())
    git("add", "--all")

    exit_code, output = git_outcome(*IDENTITY, "commit", "-m", "Add greeting")

    assert exit_code != 0
    assert "base-harness-prompts record" in output
    assert git_outcome("rev-parse", "--verify", "--quiet", "HEAD")[0] == 1

    record_working_tree(greeting_prompts_directory)
    git("add", "app/prompts/prompt_versions.json")
    commit("Add greeting")

    manifest = json.loads(git("show", "HEAD:app/prompts/prompt_versions.json"))
    assert manifest["prompts"]["greeting"]["version"] == 1
    assert git("status", "--porcelain") == ""
