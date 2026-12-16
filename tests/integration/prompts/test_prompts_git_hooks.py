"""End-to-end test of the real ``.githooks`` driving ``base-harness-prompts`` on a commit.

Contract under test
-------------------
With ``core.hooksPath`` pointing at the repository's own ``.githooks`` (the hooks run
``uv run --no-sync base-harness-prompts ...`` as real subprocesses), a ``git commit -a``
that adds prompts:
- commits their manifest at ``v1``; ``-a`` makes git commit from a temporary index named
  by ``GIT_INDEX_FILE``, so this also proves the hook stages into the index git commits;
- shows the ``Prompt-Version`` trailer in ``git log -1 --format=%B``;
- leaves the working tree clean (the written manifest is the committed one).

Version bumps across commits and trailer-free commits are covered by the index-recording
tests, which call the same operations without the hooks' process start-up cost (each
hook run imports the library, several seconds on Windows).

Real git and uv subprocesses under ``tmp_path``, offline (see the package conftest).
"""

import json
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

type GitCommand = Callable[..., str]
type FileWriter = Callable[[Mapping[str, str]], None]

PROMPTS = {
    "app/prompts/greeting.md.j2": (
        "---\nname: greeting\ndescription: Greets.\n---\n"
        'Hello.\n{% include "fragments/sign_off.md.j2" %}'
    ),
    "app/prompts/fragments/sign_off.md.j2": "Goodbye.\n",
}


@pytest.mark.slow
@pytest.mark.usefixtures("repository_root")
def test_real_hooks_record_the_version_and_add_the_trailer(
    git: GitCommand, write_files: FileWriter, real_hooks_directory: Path
) -> None:
    git("config", "core.hooksPath", real_hooks_directory.as_posix())
    write_files(PROMPTS)
    git("add", "--all")

    git("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-a", "-m", "Add")

    manifest = json.loads(git("show", "HEAD:app/prompts/prompt_versions.json"))
    fingerprint = manifest["prompts"]["greeting"]["fingerprint"]

    assert manifest["prompts"]["greeting"]["version"] == 1
    assert git("log", "-1", "--format=%B") == (
        f"Add\n\nPrompt-Version: app/prompts/greeting v1 ({fingerprint[:12]})\n\n"
    )
    assert git("status", "--porcelain") == ""
