"""Integration tests for ``record_index`` and ``commit_message_trailers`` against real git.

Contract under test
-------------------
- ``record_index`` fingerprints **index** content: an unstaged working-tree edit does
  not affect the recorded version (the working tree then checks as stale). It writes the
  canonical manifest and stages it.
- Across commits, trailers name each new or bumped entry
  (``Prompt-Version: <dir>/<name> v<N> (<fingerprint[:12]>)``) and nothing once
  committed; a changed include bumps the root; re-running ``record_index`` before the
  commit (a retried commit) keeps the bumped version.
- If any discovered directory fails, nothing is written, and the error names the
  directory.

Real repositories under ``tmp_path``; hooks are not installed here (see the hooks test).
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.errors import PromptFormatError
from base_harness.prompts import (
    check_working_tree,
    commit_message_trailers,
    compute_fingerprint,
    record_index,
    serialise_manifest,
)
from base_harness.types import PromptName

type GitCommand = Callable[..., str]
type FileWriter = Callable[[Mapping[str, str]], None]
type Committer = Callable[[str], str]

ROOT_SOURCE = (
    "---\nname: greeting\ndescription: Greets.\ninputs: [user_name]\n---\n"
    'Hello {{ user_name }}.\n{% include "fragments/sign_off.md.j2" %}'
)
PROMPTS = {
    "app/prompts/greeting.md.j2": ROOT_SOURCE,
    "app/prompts/fragments/sign_off.md.j2": "Goodbye.\n",
}
GREETING = PromptName("greeting")
STAGED_SOURCES = {"greeting.md.j2": ROOT_SOURCE, "fragments/sign_off.md.j2": "Goodbye.\n"}


def test_record_index_uses_staged_content_not_the_working_tree(
    repository_root: Path, git: GitCommand, write_files: FileWriter
) -> None:
    write_files(PROMPTS)
    git("add", "--all")
    write_files({"app/prompts/fragments/sign_off.md.j2": "Unstaged edit.\n"})

    (plan,) = record_index(repository_root)

    staged_fingerprint = compute_fingerprint("greeting.md.j2", STAGED_SOURCES.get)
    assert plan.manifest.prompts[GREETING].fingerprint == staged_fingerprint
    assert git("show", ":app/prompts/prompt_versions.json") == serialise_manifest(plan.manifest)
    assert check_working_tree(repository_root / "app" / "prompts") == ("greeting",)


def test_trailers_follow_versions_across_commits(
    repository_root: Path, git: GitCommand, write_files: FileWriter, commit: Committer
) -> None:
    write_files(PROMPTS)
    git("add", "--all")
    (first_plan,) = record_index(repository_root)
    first_fingerprint = first_plan.manifest.prompts[GREETING].fingerprint

    assert commit_message_trailers(repository_root) == (
        f"Prompt-Version: app/prompts/greeting v1 ({first_fingerprint[:12]})",
    )
    commit("Add greeting")
    assert commit_message_trailers(repository_root) == ()

    write_files({"app/prompts/fragments/sign_off.md.j2": "Farewell.\n"})
    git("add", "--all")
    (second_plan,) = record_index(repository_root)
    (retried_plan,) = record_index(repository_root)
    second_fingerprint = second_plan.manifest.prompts[GREETING].fingerprint

    assert retried_plan.manifest == second_plan.manifest
    assert commit_message_trailers(repository_root) == (
        f"Prompt-Version: app/prompts/greeting v2 ({second_fingerprint[:12]})",
    )


def test_nothing_is_written_when_any_directory_fails(
    repository_root: Path, git: GitCommand, write_files: FileWriter
) -> None:
    write_files(
        {
            "a/prompts/good.md.j2": "---\nname: good\ndescription: Fine.\n---\nok",
            "b/prompts/bad.md.j2": "---\nname: other\ndescription: Misnamed.\n---\nno",
        }
    )
    git("add", "--all")

    with pytest.raises(PromptFormatError) as raised:
        record_index(repository_root)

    assert raised.value.details["prompts_directory"] == "b/prompts (git index)"
    assert not (repository_root / "a" / "prompts" / "prompt_versions.json").exists()
    assert not (repository_root / "b" / "prompts" / "prompt_versions.json").exists()
