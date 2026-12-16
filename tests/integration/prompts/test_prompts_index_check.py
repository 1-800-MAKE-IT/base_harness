"""Integration tests for ``check_index``, the read-only check the pre-commit hook runs.

Contract under test
-------------------
- Only **staged** content counts: an unstaged edit leaves the index current; a staged
  template change without its staged manifest is stale; recording and staging the
  manifest makes it current again.
- ``check_index`` never writes: the index and the working tree are as it found them.
- Errors name the directory as ``<directory> (git index)``.

Real repositories under ``tmp_path``; the hooks are not installed here (see the hooks
test).
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.errors import PromptFormatError
from base_harness.prompts import StalePrompts, check_index, record_working_tree
from base_harness.types import PromptName

type GitCommand = Callable[..., str]
type FileWriter = Callable[[Mapping[str, str]], None]
type Committer = Callable[[str], str]

SIGN_OFF = "app/prompts/fragments/sign_off.md.j2"


def test_only_staged_content_counts_and_nothing_is_written(
    repository_root: Path,
    greeting_prompts_directory: Path,
    git: GitCommand,
    write_files: FileWriter,
    commit: Committer,
) -> None:
    record_working_tree(greeting_prompts_directory)
    git("add", "--all")
    commit("Add greeting")

    write_files({SIGN_OFF: "Farewell.\n"})
    assert check_index(repository_root) == ()

    git("add", SIGN_OFF)
    status_before = git("status", "--porcelain")
    assert check_index(repository_root) == (
        StalePrompts(prompts_directory="app/prompts", names=(PromptName("greeting"),)),
    )
    assert git("status", "--porcelain") == status_before

    record_working_tree(greeting_prompts_directory)
    git("add", "app/prompts/prompt_versions.json")
    assert check_index(repository_root) == ()


def test_errors_name_the_directory_in_the_index(
    repository_root: Path, git: GitCommand, write_files: FileWriter
) -> None:
    write_files({"app/prompts/broken.md.j2": "---\nname: other\ndescription: d\n---\n"})
    git("add", "--all")

    with pytest.raises(PromptFormatError) as raised:
        check_index(repository_root)

    assert raised.value.details["prompts_directory"] == "app/prompts (git index)"
