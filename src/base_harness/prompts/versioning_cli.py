"""The ``base-harness-prompts`` command line: record and check prompt versions; git hooks.

Contract
--------
Public name:
- ``main(argv=None) -> int`` (argparse; ``argv`` ``None`` reads ``sys.argv``), installed
  as the console script ``base-harness-prompts``. Commands:
  - ``record <prompts_dir>...``: ``record_working_tree`` for each directory, in order;
    prints one line per version change (``<dir>: <name> v1 -> v2``, or ``new at v1``),
    or ``<dir>: prompt versions are current``.
  - ``check <prompts_dir>...``: ``check_working_tree`` for each; prints the stale names
    of each stale directory and exits 1 when any is stale, else 0. Writes nothing.
  - ``pre-commit``: ``record_index`` for the repository holding the current directory;
    prints one line per version change.
  - ``prepare-commit-msg <message_file> [source] [sha]``: does nothing when ``source`` is
    ``merge`` or when ``commit_message_trailers`` is empty; otherwise rewrites the
    message file with ``commit_message_editing.message_with_trailers`` (idempotent:
    trailers already present are skipped; the file is written only when it changes).
- Exit codes: 0 success, 1 stale (``check``), 2 for any ``HarnessError``, whose
  ``render()`` is printed to stderr. Usage errors exit 2 through argparse.

This is the library's only module that prints: the results go to stdout and errors to
stderr. It does NOT contain versioning logic (``versioning_operations`` does).
"""

import argparse
import sys
from collections.abc import Callable, Sequence
from pathlib import Path

from base_harness.errors import HarnessError, PromptError
from base_harness.prompts.commit_message_editing import message_with_trailers
from base_harness.prompts.git_repository import find_repository_root
from base_harness.prompts.version_planning import ManifestPlan, PromptVersionChange
from base_harness.prompts.versioning_operations import (
    check_working_tree,
    commit_message_trailers,
    record_index,
    record_working_tree,
)

_EXIT_SUCCESS = 0
_EXIT_STALE = 1
_EXIT_HARNESS_ERROR = 2

type _CommandHandler = Callable[[argparse.Namespace], int]


# ---- Entry point ----


def main(argv: Sequence[str] | None = None) -> int:
    """Run one ``base-harness-prompts`` command and return its exit code."""
    arguments = _build_parser().parse_args(argv)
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

    record = commands.add_parser("record", help="Write manifests from working-tree files.")
    record.add_argument("prompts_dirs", nargs="+", type=Path, metavar="prompts_dir")
    record.set_defaults(handler=_record)

    check = commands.add_parser("check", help="Exit 1 when a manifest is stale.")
    check.add_argument("prompts_dirs", nargs="+", type=Path, metavar="prompts_dir")
    check.set_defaults(handler=_check)

    pre_commit = commands.add_parser("pre-commit", help="Record versions from the git index.")
    pre_commit.set_defaults(handler=_pre_commit)

    prepare = commands.add_parser("prepare-commit-msg", help="Add Prompt-Version trailers.")
    prepare.add_argument("message_file", type=Path)
    prepare.add_argument("source", nargs="?")
    prepare.add_argument("sha", nargs="?")
    prepare.set_defaults(handler=_prepare_commit_message)

    return parser


# ---- Commands ----


def _record(arguments: argparse.Namespace) -> int:
    for prompts_dir in arguments.prompts_dirs:
        plan = record_working_tree(prompts_dir)
        _print_plan(
            plan,
            prefix=f"{prompts_dir}: ",
            current_line=f"{prompts_dir}: prompt versions are current",
        )

    return _EXIT_SUCCESS


def _check(arguments: argparse.Namespace) -> int:
    exit_code = _EXIT_SUCCESS

    for prompts_dir in arguments.prompts_dirs:
        stale_names = check_working_tree(prompts_dir)

        if not stale_names:
            print(f"{prompts_dir}: prompt versions are current")
            continue

        exit_code = _EXIT_STALE
        print(f"{prompts_dir}: stale prompt versions: {', '.join(stale_names)}")

    if exit_code == _EXIT_STALE:
        print("Run `base-harness-prompts record <prompts_dir>` to update.", file=sys.stderr)

    return exit_code


def _pre_commit(_arguments: argparse.Namespace) -> int:
    for plan in record_index(find_repository_root(Path.cwd())):
        _print_plan(plan, prefix="prompt version: ", current_line=None)

    return _EXIT_SUCCESS


def _prepare_commit_message(arguments: argparse.Namespace) -> int:
    if arguments.source == "merge":
        return _EXIT_SUCCESS

    trailers = commit_message_trailers(find_repository_root(Path.cwd()))

    if not trailers:
        return _EXIT_SUCCESS

    message_file: Path = arguments.message_file

    try:
        message_text = message_file.read_bytes().decode("utf-8")
        updated_text = message_with_trailers(message_text, trailers)

        if updated_text != message_text:
            message_file.write_bytes(updated_text.encode("utf-8"))
    except (OSError, UnicodeDecodeError) as error:
        raise PromptError(
            f"Cannot add prompt version trailers to the commit message file {message_file}: "
            f"{error}",
            hint="Check that git passed a readable, writable UTF-8 commit message file.",
            details={"message_file": str(message_file)},
        ) from error

    return _EXIT_SUCCESS


# ---- Output ----


def _print_plan(plan: ManifestPlan, *, prefix: str, current_line: str | None) -> None:
    """Print one line per version change, or ``current_line`` when nothing changed."""
    if not plan.changes and current_line is not None:
        print(current_line)

    for change in plan.changes:
        print(prefix + _describe_change(change))


def _describe_change(change: PromptVersionChange) -> str:
    """Describe one change: ``<name> v1 -> v2`` or ``<name> new at v1``."""
    if change.previous_version is None:
        return f"{change.name} new at v{change.new_version}"

    return f"{change.name} v{change.previous_version} -> v{change.new_version}"
