"""The ``base-harness-prompts`` command line: record prompt versions, and check them read-only.

Contract
--------
Public name:
- ``main(argv=None) -> int`` (argparse; ``argv`` ``None`` reads ``sys.argv``), installed
  as the console script ``base-harness-prompts``. Commands:
  - ``record <prompts_directory>...``: the explicit developer command.
    ``record_working_tree`` for each directory, in order; prints one line per version
    that differs from ``HEAD`` (``<directory>: <name> v1 -> v2``, or ``new at v1``), or
    ``<directory>: prompt versions match HEAD``. It writes working-tree manifests only.
  - ``check <prompts_directory>...``: read-only; ``check_working_tree`` for each.
  - ``check --staged``: read-only; ``check_index`` for the repository holding the
    current directory (every prompts directory in the index). The pre-commit hook runs
    exactly this. It takes no directories.
  ``check`` prints each stale directory's names, then a hint on stderr, and exits 1
  when anything is stale; otherwise 0.
- Exit codes: 0 success, 1 stale, 2 for any ``HarnessError`` (its ``render()`` printed to
  stderr) and for usage errors (argparse).

This is the library's only module that prints: results to stdout, errors and hints to
stderr. It does NOT contain versioning logic (``versioning_operations`` does).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from base_harness.errors import HarnessError
from base_harness.prompts.git_repository import find_repository_root
from base_harness.prompts.version_planning import PromptVersionChange
from base_harness.prompts.versioning_operations import (
    check_index,
    check_working_tree,
    record_working_tree,
)
from base_harness.types import PromptName

_EXIT_SUCCESS = 0
_EXIT_STALE = 1
_EXIT_HARNESS_ERROR = 2

_WORKING_TREE_HINT = "Run `base-harness-prompts record <prompts_directory>` to update the manifest."
_STAGED_HINT = (
    "Run `base-harness-prompts record <prompts_directory>`, then stage each changed template "
    "together with its prompt_versions.json."
)

type _CommandHandler = Callable[[argparse.Namespace], int]


# ---- Entry point ----


def main(argv: Sequence[str] | None = None) -> int:
    """Run one ``base-harness-prompts`` command and return its exit code."""
    parser = _build_parser()
    arguments = parser.parse_args(argv)

    if arguments.command == "check" and arguments.staged == bool(arguments.prompts_directories):
        parser.error("check takes either prompts directories or --staged, not both or neither")

    handler: _CommandHandler = arguments.handler

    try:
        return handler(arguments)
    except HarnessError as error:
        print(error.render(), file=sys.stderr)
        return _EXIT_HARNESS_ERROR


def _build_parser() -> argparse.ArgumentParser:
    """Build the argument parser with one sub-command per operation."""
    parser = argparse.ArgumentParser(
        prog="base-harness-prompts", description="Record and check prompt template versions."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    record = commands.add_parser("record", help="Write manifests from working-tree templates.")
    record.add_argument("prompts_directories", nargs="+", type=Path, metavar="prompts_directory")
    record.set_defaults(handler=_record)

    check = commands.add_parser("check", help="Exit 1 when a manifest is stale (read-only).")
    check.add_argument("prompts_directories", nargs="*", type=Path, metavar="prompts_directory")
    check.add_argument(
        "--staged", action="store_true", help="Check the git index (the pre-commit hook)."
    )
    check.set_defaults(handler=_check)

    return parser


# ---- Commands ----


def _record(arguments: argparse.Namespace) -> int:
    for prompts_directory in arguments.prompts_directories:
        plan = record_working_tree(prompts_directory)

        if not plan.changes:
            print(f"{prompts_directory}: prompt versions match HEAD")

        for change in plan.changes:
            print(f"{prompts_directory}: {_describe_change(change)}")

    return _EXIT_SUCCESS


def _check(arguments: argparse.Namespace) -> int:
    if arguments.staged:
        stale = _stale_in_index()
        hint = _STAGED_HINT
    else:
        stale = _stale_in_working_tree(arguments.prompts_directories)
        hint = _WORKING_TREE_HINT

    if not stale:
        print("prompt versions are current")
        return _EXIT_SUCCESS

    for directory, names in stale:
        print(f"{directory}: stale prompt versions: {', '.join(names)}")

    print(hint, file=sys.stderr)

    return _EXIT_STALE


def _stale_in_index() -> list[tuple[str, tuple[PromptName, ...]]]:
    """Return ``(directory, stale names)`` for each stale prompts directory in the index."""
    stale_directories = check_index(find_repository_root(Path.cwd()))

    return [(entry.prompts_directory, entry.names) for entry in stale_directories]


def _stale_in_working_tree(
    prompts_directories: Sequence[Path],
) -> list[tuple[str, tuple[PromptName, ...]]]:
    """Return ``(directory, stale names)`` for each stale working-tree directory."""
    stale_directories: list[tuple[str, tuple[PromptName, ...]]] = []

    for prompts_directory in prompts_directories:
        names = check_working_tree(prompts_directory)

        if names:
            stale_directories.append((str(prompts_directory), names))

    return stale_directories


# ---- Output ----


def _describe_change(change: PromptVersionChange) -> str:
    """Describe one change: ``<name> v1 -> v2`` or ``<name> new at v1``."""
    if change.previous_version is None:
        return f"{change.name} new at v{change.new_version}"

    return f"{change.name} v{change.previous_version} -> v{change.new_version}"
