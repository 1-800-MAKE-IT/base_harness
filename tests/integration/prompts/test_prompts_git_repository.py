"""Integration tests for ``git_repository``, the typed read-only git wrapper, against real git.

Contract under test
-------------------
- ``find_repository_root`` returns the working-tree top from a subdirectory.
- ``list_index_paths`` lists index paths ``/``-separated; ``read_index_file`` returns
  staged bytes (not working-tree bytes).
- ``read_head_file`` returns ``None`` before the first commit, for a missing path and for
  a directory, and the committed bytes otherwise.
- Failures raise ``PromptManifestError`` carrying git's stderr: outside a repository
  (``read_head_file`` included: only "no commit yet" means ``None``), and reading a path
  the index does not hold.

Real repositories under ``tmp_path`` (see the package conftest for the isolation).
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.errors import PromptManifestError
from base_harness.prompts.git_repository import (
    find_repository_root,
    list_index_paths,
    read_head_file,
    read_index_file,
)

type GitCommand = Callable[..., str]
type FileWriter = Callable[[Mapping[str, str]], None]
type Committer = Callable[[str], str]


def test_index_and_head_reads_follow_git(
    repository_root: Path, git: GitCommand, write_files: FileWriter, commit: Committer
) -> None:
    write_files({"notes/a.txt": "one\n", "notes/b.txt": "b\n"})

    assert find_repository_root(repository_root / "notes").resolve() == repository_root.resolve()
    assert read_head_file(repository_root, "notes/a.txt") is None

    git("add", "notes")
    commit("first")
    write_files({"notes/a.txt": "two\n"})
    git("add", "notes/a.txt")
    write_files({"notes/a.txt": "three\n"})

    assert list_index_paths(repository_root) == ("notes/a.txt", "notes/b.txt")
    assert read_index_file(repository_root, "notes/a.txt") == b"two\n"
    assert read_head_file(repository_root, "notes/a.txt") == b"one\n"
    assert read_head_file(repository_root, "notes/missing.txt") is None
    assert read_head_file(repository_root, "notes") is None


def test_git_failures_raise_manifest_errors_with_git_stderr(
    repository_root: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    outside = tmp_path / "outside"
    outside.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))

    with pytest.raises(PromptManifestError) as outside_error:
        find_repository_root(outside)
    with pytest.raises(PromptManifestError):
        read_head_file(outside, "prompt_versions.json")
    with pytest.raises(PromptManifestError) as missing_error:
        read_index_file(repository_root, "never-staged.txt")

    assert "not a git repository" in str(outside_error.value.details["stderr"])
    assert missing_error.value.details["stderr"] != ""
