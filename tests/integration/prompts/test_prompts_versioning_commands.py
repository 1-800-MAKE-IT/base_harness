"""Integration tests for ``record``, ``stale_prompts`` and the ``base-harness-prompts`` CLI.

Contract under test
-------------------
In a temporary git repository, with ``HEAD``'s committed manifest as the only reference:
- before any commit, ``record`` gives the new template v1, and ``check``
  (``stale_prompts``) then passes, also when git runs it from a hook (``GIT_DIR``);
- after a template edit ``check`` fails, ``record`` gives v2 (committed + 1), a second
  edit and ``record`` before committing still give v2 (planned against ``HEAD``), and
  after committing it ``check`` still passes: the committed v2 is kept, not bumped again;
  an entry without a template is stale too;
- the CLI exits 1 from ``check`` while a manifest is stale, 0 from ``record``, and 0
  from ``check`` once the manifest is current, and prints what to do;
- in a directory git cannot read (here, outside any repository) ``record`` raises git's
  ``CalledProcessError`` and writes nothing, so no version is ever reset;
- ``git_commit_of`` gives ``HEAD``'s hash, plus ``-dirty`` after an edit, and ``None``
  outside a repository.

Real repositories under ``tmp_path``; the CLI runs in process.
"""

import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.prompts import (
    PromptVersionManifest,
    git_commit_of,
    read_manifest,
    record,
    stale_prompts,
)
from base_harness.prompts.version_manifest import write_manifest
from base_harness.prompts.versioning_cli import main
from base_harness.types import PromptName

type GitCommand = Callable[..., str]
type FileWriter = Callable[[Mapping[str, str]], None]
type Committer = Callable[[str], str]

GREETING = PromptName("greeting")
SIGN_OFF = "app/prompts/fragments/sign_off.md.j2"
GREETING_FILES = {
    "app/prompts/greeting.md.j2": "Hello.\n{% include 'fragments/sign_off.md.j2' %}",
    SIGN_OFF: "Goodbye.\n",
}


def greeting_version(prompts_directory: Path) -> int:
    return read_manifest(prompts_directory).prompts[GREETING].version


def test_record_gives_version_one_and_check_passes(
    repository_root: Path, write_files: FileWriter, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_files(GREETING_FILES)
    prompts_directory = repository_root / "app" / "prompts"
    monkeypatch.setenv("GIT_DIR", "another-repository")  # As git sets it for a hook.

    assert record(prompts_directory) == (GREETING,)
    assert greeting_version(prompts_directory) == 1
    assert stale_prompts(prompts_directory) == ()


def test_an_edit_is_stale_until_recorded_and_stays_current_after_its_commit(
    repository_root: Path, write_files: FileWriter, git: GitCommand, commit: Committer
) -> None:
    write_files(GREETING_FILES)
    prompts_directory = repository_root / "app" / "prompts"
    record(prompts_directory)
    git("add", "--all")
    commit("Add greeting")

    write_files({SIGN_OFF: "Farewell.\n"})
    assert stale_prompts(prompts_directory) == (GREETING,)

    record(prompts_directory)
    assert greeting_version(prompts_directory) == 2

    write_files({SIGN_OFF: "See you.\n"})
    record(prompts_directory)
    assert greeting_version(prompts_directory) == 2

    git("add", "--all")
    commit("Edit greeting")
    assert stale_prompts(prompts_directory) == ()

    recorded = read_manifest(prompts_directory).prompts
    unknown_entries = {**recorded, PromptName("unknown"): recorded[GREETING]}
    write_manifest(prompts_directory, PromptVersionManifest(prompts=unknown_entries))
    assert stale_prompts(prompts_directory) == ("unknown",)


def test_the_cli_exit_codes_and_messages(
    repository_root: Path, write_files: FileWriter, capsys: pytest.CaptureFixture[str]
) -> None:
    write_files(GREETING_FILES)
    directory = str(repository_root / "app" / "prompts")

    assert main(["check", directory]) == 1
    assert main(["record", directory]) == 0
    assert main(["check", directory]) == 0

    assert capsys.readouterr().out.splitlines() == [
        f"{directory}: stale: greeting",
        f"Run: base-harness-prompts record {directory}",
        f"{directory}: recorded greeting",
        "prompt versions are current",
    ]


def test_a_directory_git_cannot_read_crashes_instead_of_resetting_versions(tmp_path: Path) -> None:
    (tmp_path / "greeting.md.j2").write_bytes(b"Hello.")

    with pytest.raises(subprocess.CalledProcessError):
        record(tmp_path)

    assert not (tmp_path / "prompt_versions.json").exists()


def test_the_git_commit_marks_uncommitted_edits_and_is_none_outside_a_repository(
    repository_root: Path, write_files: FileWriter, git: GitCommand, commit: Committer
) -> None:
    write_files(GREETING_FILES)
    git("add", ".")
    commit("Add the greeting.")
    committed = git("rev-parse", "HEAD").strip()

    assert git_commit_of(repository_root / "app") == committed

    write_files({SIGN_OFF: "Bye.\n"})
    assert git_commit_of(repository_root / "app") == f"{committed}-dirty"
    assert git_commit_of(repository_root.parent) is None
