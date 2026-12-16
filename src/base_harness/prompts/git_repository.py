"""A thin, typed, read-only wrapper over the ``git`` command line, for the versioning tools.

Contract
--------
Every call runs ``git -C <directory> --literal-pathspecs ...`` with ``subprocess.run``:
list arguments, no shell, ``check=False``, stdin closed, output captured. Text output is
decoded as strict UTF-8. The environment is inherited unchanged, so inside a hook git's
own ``GIT_INDEX_FILE`` (the temporary index of ``git commit -a`` or ``git commit
<paths>``) is the index read here. Nothing here writes to the repository or the index.

Public names:
- ``find_repository_root(start) -> Path``: the top of the working tree holding ``start``.
- ``list_index_paths(root) -> tuple[str, ...]``: every path in the index, ``/``-separated
  and relative to ``root`` (``git ls-files -z``).
- ``read_index_file(root, path) -> bytes``: the staged content of ``path``
  (``git cat-file blob :<path>``: the raw blob, never a textconv).
- ``read_head_file(root, path) -> bytes | None``: the content of ``path`` committed at
  ``HEAD``. ``None`` when there is no commit yet (``git rev-parse --verify --quiet HEAD``
  exits 1) or ``HEAD`` holds no regular file at ``path`` (``ls-tree``); any other git
  failure raises.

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
_NO_SUCH_REVISION_EXIT_CODE = 1  # rev-parse --verify --quiet: not a valid object name
_REGULAR_FILE_PREFIXES = ("100644 blob ", "100755 blob ")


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
            hint="Read git's message in the details; run the versioning tools inside the git "
            "working tree that holds the prompts.",
            details={"command": result.command, "stderr": result.error_output},
        )

    return result.output


def _decoded(result: _GitResult) -> str:
    """Decode the output of a successful command as strict UTF-8."""
    output = _successful_output(result)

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
    return Path(_decoded(_run_git(start, ["rev-parse", "--show-toplevel"])).strip())


def list_index_paths(root: Path) -> tuple[str, ...]:
    """Return every path in the index, ``/``-separated and relative to ``root``."""
    text = _decoded(_run_git(root, ["ls-files", "-z"]))

    return tuple(path for path in text.split("\0") if path)


def read_index_file(root: Path, path: str) -> bytes:
    """Return the staged content of ``path``."""
    return _successful_output(_run_git(root, ["cat-file", "blob", f":{path}"]))


def read_head_file(root: Path, path: str) -> bytes | None:
    """Return the content of ``path`` at ``HEAD``; ``None`` without a commit or a file."""
    head_check = _run_git(root, ["rev-parse", "--verify", "--quiet", "HEAD"])

    if head_check.exit_code == _NO_SUCH_REVISION_EXIT_CODE:
        return None

    _successful_output(head_check)

    # One entry: "<mode> <type> <object>\t<path>\0"; none when the path is absent.
    entries = _decoded(_run_git(root, ["ls-tree", "-z", "--full-tree", "HEAD", "--", path]))

    if not entries.startswith(_REGULAR_FILE_PREFIXES):
        return None

    return _successful_output(_run_git(root, ["cat-file", "blob", f"HEAD:{path}"]))
