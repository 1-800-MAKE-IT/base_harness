"""A thin, typed wrapper over the ``git`` command line, for the prompt versioning tools.

Contract
--------
Every call runs ``git -C <directory> ...`` with ``subprocess.run``: list arguments, no
shell, ``check=False``, stdin closed, output captured. Text output is decoded as strict
UTF-8. The environment is inherited unchanged, so inside a hook git's own
``GIT_INDEX_FILE`` (a temporary index for ``git commit -a`` or ``git commit <paths>``)
is the index read and written here. Path arguments are literal (``--literal-pathspecs``).

Public names:
- ``find_repository_root(start) -> Path``: the top of the working tree holding ``start``.
- ``list_index_paths(root) -> tuple[str, ...]``: every path in the index, ``/``-separated
  and relative to ``root`` (``git ls-files -z``).
- ``read_index_file(root, path) -> bytes``: the staged content of ``path``
  (``git cat-file blob :<path>``: the raw blob, like ``git show :<path>`` without any
  textconv).
- ``read_revision_file(root, revision, path) -> bytes | None``: the content of ``path`` at
  ``revision``, or ``None`` when the revision does not exist (for example ``HEAD`` before
  the first commit) or holds no file at ``path``.
- ``stage_paths(root, paths)``: ``git add -- <paths>``; nothing to do for no paths.

Errors: every failure raises ``PromptManifestError``: git missing from ``PATH``, a
non-zero exit (details ``command`` and git's ``stderr``) or output that is not UTF-8.

This module does NOT know about prompts, manifests or fingerprints.
"""

import subprocess
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from base_harness.errors import PromptManifestError

_GIT_EXECUTABLE = "git"
_REVISION_MISSING_EXIT_CODE = 1  # rev-parse --verify --quiet: not a valid object name


@dataclass(frozen=True, slots=True)
class _GitResult:
    """The outcome of one git command: exit code, raw stdout and decoded stderr."""

    command: str
    exit_code: int
    output: bytes
    error_output: str


# ---- Running git ----


def _run_git(directory: Path, arguments: Sequence[str]) -> _GitResult:
    """Run ``git -C <directory> --literal-pathspecs <arguments>`` and capture its output."""
    command = [_GIT_EXECUTABLE, "-C", str(directory), "--literal-pathspecs", *arguments]
    command_description = "git " + " ".join(arguments)

    try:
        completed = subprocess.run(
            command, capture_output=True, check=False, stdin=subprocess.DEVNULL
        )
    except OSError as error:
        raise PromptManifestError(
            f"Cannot run {command_description}: {error}",
            hint="Install git and make sure it is on PATH.",
            details={"command": command_description},
        ) from error

    return _GitResult(
        command=command_description,
        exit_code=completed.returncode,
        output=completed.stdout,
        error_output=completed.stderr.decode("utf-8", errors="replace").strip(),
    )


def _successful_output(result: _GitResult) -> bytes:
    """Return the output of a successful command; raise for a non-zero exit."""
    if result.exit_code != 0:
        raise PromptManifestError(
            f"{result.command} failed with exit code {result.exit_code}.",
            hint="Read git's message in the details; run the versioning tools inside a git "
            "working tree.",
            details={"command": result.command, "stderr": result.error_output},
        )

    return result.output


def _decoded(result: _GitResult, output: bytes) -> str:
    """Decode command output as strict UTF-8."""
    try:
        return output.decode("utf-8")
    except UnicodeDecodeError as error:
        raise PromptManifestError(
            f"{result.command} printed output that is not UTF-8.",
            details={"command": result.command},
        ) from error


# ---- Public operations ----


def find_repository_root(start: Path) -> Path:
    """Return the top of the git working tree that holds ``start``."""
    result = _run_git(start, ["rev-parse", "--show-toplevel"])

    return Path(_decoded(result, _successful_output(result)).strip())


def list_index_paths(root: Path) -> tuple[str, ...]:
    """Return every path in the index, ``/``-separated and relative to ``root``."""
    result = _run_git(root, ["ls-files", "-z"])
    text = _decoded(result, _successful_output(result))

    return tuple(path for path in text.split("\0") if path)


def read_index_file(root: Path, path: str) -> bytes:
    """Return the staged content of ``path``."""
    return _successful_output(_run_git(root, ["cat-file", "blob", f":{path}"]))


def read_revision_file(root: Path, revision: str, path: str) -> bytes | None:
    """Return the content of ``path`` at ``revision``, or ``None`` when either is missing."""
    revision_check = _run_git(root, ["rev-parse", "--verify", "--quiet", f"{revision}^{{commit}}"])

    if revision_check.exit_code == _REVISION_MISSING_EXIT_CODE:
        return None

    _successful_output(revision_check)

    tree_listing = _run_git(root, ["ls-tree", "-z", "--full-tree", revision, "--", path])
    entries = _decoded(tree_listing, _successful_output(tree_listing))

    # One entry: "<mode> <type> <object>\t<path>\0"; none when the path is absent.
    if not entries.startswith(("100644 blob ", "100755 blob ")):
        return None

    return _successful_output(_run_git(root, ["cat-file", "blob", f"{revision}:{path}"]))


def stage_paths(root: Path, paths: Sequence[str]) -> None:
    """Stage ``paths`` (``git add``); nothing to do for an empty sequence."""
    if not paths:
        return

    _successful_output(_run_git(root, ["add", "--", *paths]))
