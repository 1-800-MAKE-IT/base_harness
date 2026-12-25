"""The ``base-harness-prompts`` command line: record prompt versions, and check them read-only.

Contract
--------
Public name:
- ``main(argv=None) -> int`` (argparse; ``argv`` ``None`` reads ``sys.argv``), installed
  as the console script ``base-harness-prompts``. Two subcommands:
  - ``record DIRECTORY...``: ``versioning.record`` for each directory, in order. Prints
    ``"<directory>: recorded <names>"``, or ``"<directory>: unchanged"`` when no entry
    changed since ``HEAD``. Returns 0.
  - ``check DIRECTORY...``: ``versioning.stale_prompts`` for each directory. Prints
    ``"<directory>: stale: <names>"`` for each stale directory, then
    ``"Run: base-harness-prompts record <stale directories>"``, and returns 1. Otherwise
    prints ``"prompt versions are current"`` and returns 0. Read-only: the pre-commit
    hook runs it on explicit directories.
  The directory arguments stay the strings given and are printed as given, so the
  ``Run:`` line pastes into a shell on any platform; they become ``Path`` only for the
  library calls. Names are joined with ``", "``. A usage error exits 2 (argparse);
  library errors are raised raw.

This is the library's only module that prints: its printed output is its contract. It
does NOT contain versioning logic (``versioning`` does).
"""

import argparse
from collections.abc import Sequence
from pathlib import Path

from base_harness.prompts.versioning import record, stale_prompts

# ---- Entry point ----


def main(argv: Sequence[str] | None = None) -> int:
    """Run one ``base-harness-prompts`` command and return its exit code."""
    arguments = _build_parser().parse_args(argv)
    directories: list[str] = arguments.directories

    if arguments.command == "record":
        return _record(directories)

    return _check(directories)


def _build_parser() -> argparse.ArgumentParser:
    """Build the parser: ``record`` and ``check``, each taking one or more directories."""
    parser = argparse.ArgumentParser(
        prog="base-harness-prompts", description="Record and check prompt template versions."
    )
    commands = parser.add_subparsers(dest="command", required=True)

    for command_name in ("record", "check"):
        command = commands.add_parser(command_name)
        command.add_argument("directories", nargs="+", metavar="DIRECTORY")

    return parser


# ---- Commands ----


def _record(directories: Sequence[str]) -> int:
    """Record each directory and print what changed."""
    for directory in directories:
        recorded_names = record(Path(directory))

        if recorded_names:
            print(f"{directory}: recorded {', '.join(recorded_names)}")
        else:
            print(f"{directory}: unchanged")

    return 0


def _check(directories: Sequence[str]) -> int:
    """Print each stale directory and the fix; return 1 when anything is stale."""
    stale_directories: list[str] = []

    for directory in directories:
        stale_names = stale_prompts(Path(directory))

        if stale_names:
            print(f"{directory}: stale: {', '.join(stale_names)}")
            stale_directories.append(directory)

    if stale_directories:
        print(f"Run: base-harness-prompts record {' '.join(stale_directories)}")
        return 1

    print("prompt versions are current")

    return 0
