"""Prompt versioning: plan each directory's manifest against HEAD, record it, check it.

Contract
--------
The only version reference is the manifest committed at ``HEAD``, so recording again
before the next commit keeps ``committed + 1``, and the committed manifest ties each
version to its commit. Checks read the working tree only, never the git index.

Public names:
- ``root_template_names(directory) -> tuple[PromptName, ...]``: the ``*.md.j2`` files
  directly in ``directory`` (``directory.iterdir()``), sorted, suffix removed
  (``fragments/`` are not roots). A missing directory raises a raw
  ``FileNotFoundError``, so a mistyped directory fails loudly.
- ``current_fingerprints(directory) -> dict[PromptName, str]``: each root template's
  ``template_fingerprint`` in ``Environment(loader=FileSystemLoader(directory))``.
- ``committed_manifest(directory) -> PromptVersionManifest``: runs
  ``git -C <directory> show HEAD:./prompt_versions.json`` with ``GIT_DIR`` and
  ``GIT_WORK_TREE`` removed from its environment. Git sets ``GIT_DIR`` for hooks, and
  in a linked worktree an inherited ``GIT_DIR`` makes ``-C`` resolve ``./`` against the
  wrong root. ``git rev-parse --git-dir`` runs first: when git cannot open the
  repository, its raw ``CalledProcessError`` propagates (an empty manifest would reset
  every version to 1). After that, a non-zero exit of ``show`` means no commit yet or
  the file not committed, and gives an empty manifest; otherwise the output is parsed.
- ``planned_manifest(committed, fingerprints) -> PromptVersionManifest`` (pure): an
  unchanged fingerprint keeps its committed entry; a changed one gets the committed
  version + 1 and the new fingerprint; a new name gets version 1; committed entries of
  removed templates are kept, so versions never repeat.
- ``record(directory) -> tuple[PromptName, ...]``: writes the plan to the working tree
  and returns the names, sorted, whose planned entry differs from the committed one.
- ``stale_prompts(directory) -> tuple[PromptName, ...]``: the names, sorted, whose
  working-tree entry differs from the plan (missing, different or extra). Read-only.
- ``git_commit_of(directory) -> str | None``: the commit checked out in the repository
  holding ``directory``, with ``-dirty`` when tracked files have changed since. ``None``
  outside a repository or where git is not installed, as in a deployed container.

Errors: ``PromptManifestError`` for an invalid manifest, ``PromptRenderError`` for a
dynamic include; Jinja errors in a template are raised raw, ``TemplateNotFound`` for an
include outside ``directory`` among them; ``CalledProcessError`` as described above.

This module does NOT parse command lines or print (``versioning_cli`` does).
"""

import os
import shutil
import subprocess
from collections.abc import Mapping
from pathlib import Path

import jinja2

from base_harness.prompts.fingerprinting import template_fingerprint
from base_harness.prompts.prompt_library import TEMPLATE_SUFFIX
from base_harness.prompts.version_manifest import (
    MANIFEST_FILE_NAME,
    PromptVersionEntry,
    PromptVersionManifest,
    parse_manifest_text,
    read_manifest,
    write_manifest,
)
from base_harness.types import PromptName

# Excluding every tag makes ``git describe`` always answer with the full commit hash.
_FULL_HASH_OPTIONS = ("--always", "--dirty", "--abbrev=40", "--exclude=*")

# ---- Working tree ----


def root_template_names(directory: Path) -> tuple[PromptName, ...]:
    """Return the root template names directly in ``directory``, sorted."""
    # iterdir, not glob: a missing directory raises FileNotFoundError instead of being empty.
    template_paths = [path for path in directory.iterdir() if path.name.endswith(TEMPLATE_SUFFIX)]

    return tuple(
        sorted(PromptName(path.name.removesuffix(TEMPLATE_SUFFIX)) for path in template_paths)
    )


def current_fingerprints(directory: Path) -> dict[PromptName, str]:
    """Return the fingerprint of each root template in ``directory``, as the files are now."""
    environment = jinja2.Environment(loader=jinja2.FileSystemLoader(directory))

    return {
        name: template_fingerprint(environment, f"{name}{TEMPLATE_SUFFIX}")
        for name in root_template_names(directory)
    }


# ---- Committed manifest ----


def committed_manifest(directory: Path) -> PromptVersionManifest:
    """Return the manifest of ``directory`` committed at ``HEAD`` (empty when there is none)."""
    git_environment = _git_environment()

    # A repository git cannot open must crash: read as empty, it would reset every version.
    subprocess.run(
        ["git", "-C", str(directory), "rev-parse", "--git-dir"],
        stdout=subprocess.DEVNULL,
        check=True,
        env=git_environment,
    )

    completed = subprocess.run(
        ["git", "-C", str(directory), "show", f"HEAD:./{MANIFEST_FILE_NAME}"],
        capture_output=True,
        check=False,
        env=git_environment,
    )

    # No commit yet, or the manifest is not committed: nothing is recorded.
    if completed.returncode != 0:
        return PromptVersionManifest()

    return parse_manifest_text(completed.stdout.decode("utf-8"))


# ---- Planning ----


def planned_manifest(
    committed: PromptVersionManifest, fingerprints: Mapping[PromptName, str]
) -> PromptVersionManifest:
    """Plan each template's entry from its fingerprint and the committed manifest."""
    # Committed entries of removed templates are kept, so versions never repeat.
    planned_entries: dict[PromptName, PromptVersionEntry] = dict(committed.prompts)

    # An unchanged fingerprint keeps its committed entry, already in planned_entries.
    for name, fingerprint in fingerprints.items():
        committed_entry = committed.prompts.get(name)

        if committed_entry is None:
            planned_entries[name] = PromptVersionEntry(version=1, fingerprint=fingerprint)
        elif committed_entry.fingerprint != fingerprint:
            next_version = committed_entry.version + 1
            planned_entries[name] = PromptVersionEntry(
                version=next_version, fingerprint=fingerprint
            )

    return PromptVersionManifest(prompts=planned_entries)


# ---- Record and check ----


def record(directory: Path) -> tuple[PromptName, ...]:
    """Write the planned manifest; return the names whose entry changed since ``HEAD``."""
    committed = committed_manifest(directory)
    planned = planned_manifest(committed, current_fingerprints(directory))

    write_manifest(directory, planned)

    return _differing_names(planned, committed)


def stale_prompts(directory: Path) -> tuple[PromptName, ...]:
    """Return the names whose working-tree entry differs from the plan; writes nothing."""
    planned = planned_manifest(committed_manifest(directory), current_fingerprints(directory))

    return _differing_names(planned, read_manifest(directory))


def _differing_names(
    planned: PromptVersionManifest, other: PromptVersionManifest
) -> tuple[PromptName, ...]:
    """Return the names, sorted, whose entry is missing from one manifest or differs."""
    names = set(planned.prompts) | set(other.prompts)

    return tuple(
        sorted(name for name in names if planned.prompts.get(name) != other.prompts.get(name))
    )


# ---- Git ----


def git_commit_of(directory: Path) -> str | None:
    """Return the commit checked out at ``directory``, or ``None`` when there is none to read."""
    if shutil.which("git") is None:
        return None

    completed = subprocess.run(
        ["git", "-C", str(directory), "describe", *_FULL_HASH_OPTIONS],
        capture_output=True,
        check=False,
        env=_git_environment(),
    )

    return completed.stdout.decode("utf-8").strip() if completed.returncode == 0 else None


def _git_environment() -> dict[str, str]:
    # Git sets GIT_DIR for hooks; in a linked worktree it would make -C resolve ./ against
    # the wrong root, so git finds the repository from the directory instead.
    return {
        name: value
        for name, value in os.environ.items()
        if name not in ("GIT_DIR", "GIT_WORK_TREE")
    }
