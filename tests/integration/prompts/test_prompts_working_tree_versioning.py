"""Integration tests for ``record_working_tree`` and ``check_working_tree`` against real git.

Contract under test
-------------------
- ``record_working_tree`` plans only against the manifest committed at ``HEAD`` and
  writes the canonical manifest to the working tree, never the index: before the first
  commit a prompt is new at v1; after a commit, editing and recording twice still gives
  ``HEAD`` + 1 (v2, not v3); the manifest then shows as an unstaged change.
- ``check_working_tree`` lists the stale names (a changed include counts) and writes
  nothing.
- A deleted prompt keeps its committed entry, so a re-added prompt continues at the next
  version instead of repeating one.
- A malformed root prompt fails before anything is written, naming the directory.

Real repositories under ``tmp_path``; the hooks are not installed here.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.errors import PromptFormatError
from base_harness.prompts import (
    MANIFEST_FILE_NAME,
    check_working_tree,
    read_manifest,
    record_working_tree,
    serialise_manifest,
)
from base_harness.types import PromptName

type GitCommand = Callable[..., str]
type FileWriter = Callable[[Mapping[str, str]], None]
type Committer = Callable[[str], str]

GREETING = PromptName("greeting")
SIGN_OFF = "app/prompts/fragments/sign_off.md.j2"


def recorded_versions(prompts_directory: Path) -> dict[str, int]:
    manifest = read_manifest(prompts_directory / MANIFEST_FILE_NAME)
    return {name: entry.version for name, entry in manifest.prompts.items()}


def test_record_plans_against_head_and_never_touches_the_index(
    greeting_prompts_directory: Path, git: GitCommand, write_files: FileWriter, commit: Committer
) -> None:
    first_plan = record_working_tree(greeting_prompts_directory)
    manifest_bytes = (greeting_prompts_directory / MANIFEST_FILE_NAME).read_bytes()

    assert [(change.name, change.new_version) for change in first_plan.changes] == [(GREETING, 1)]
    assert manifest_bytes == serialise_manifest(first_plan.manifest).encode("utf-8")
    assert git("status", "--porcelain") == "?? app/\n"

    git("add", "--all")
    commit("Add greeting")
    write_files({SIGN_OFF: "Farewell.\n"})
    record_working_tree(greeting_prompts_directory)
    write_files({SIGN_OFF: "See you.\n"})
    record_working_tree(greeting_prompts_directory)

    assert recorded_versions(greeting_prompts_directory) == {"greeting": 2}
    assert check_working_tree(greeting_prompts_directory) == ()
    assert git("status", "--porcelain").splitlines() == [
        f" M {SIGN_OFF}",
        " M app/prompts/prompt_versions.json",
    ]


def test_check_lists_stale_names_and_deleted_prompts_keep_their_versions(
    greeting_prompts_directory: Path, git: GitCommand, write_files: FileWriter, commit: Committer
) -> None:
    root_template = greeting_prompts_directory / "greeting.md.j2"
    original_root = root_template.read_bytes()
    record_working_tree(greeting_prompts_directory)
    git("add", "--all")
    commit("Add greeting")

    write_files({SIGN_OFF: "Farewell.\n"})
    assert check_working_tree(greeting_prompts_directory) == (GREETING,)
    assert recorded_versions(greeting_prompts_directory) == {"greeting": 1}

    root_template.unlink()
    record_working_tree(greeting_prompts_directory)
    git("add", "--all")
    commit("Remove greeting")
    assert recorded_versions(greeting_prompts_directory) == {"greeting": 1}

    # Re-added with the edited sign-off: new content, so the next version, never v1 again.
    root_template.write_bytes(original_root)
    record_working_tree(greeting_prompts_directory)
    assert recorded_versions(greeting_prompts_directory) == {"greeting": 2}


def test_a_malformed_root_prompt_fails_before_anything_is_written(
    greeting_prompts_directory: Path, write_files: FileWriter
) -> None:
    write_files({"app/prompts/broken.md.j2": "---\nname: other\ndescription: d\n---\n"})

    with pytest.raises(PromptFormatError) as raised:
        record_working_tree(greeting_prompts_directory)

    assert raised.value.details["prompts_directory"] == str(greeting_prompts_directory)
    assert not (greeting_prompts_directory / MANIFEST_FILE_NAME).exists()
