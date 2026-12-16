"""Versioning operations: record a manifest explicitly, and check manifests read-only.

Contract
--------
The only version reference is the manifest committed at ``HEAD`` (``plan_manifest``), so
recording is idempotent until the next commit, and nothing here touches the git index.

Public names:
- ``discover_prompt_directories`` (re-exported from ``root_prompts``).
- ``record_working_tree(prompts_directory) -> ManifestPlan``: fingerprints the
  working-tree root prompts (each validated first), plans against
  ``HEAD:<prompts_directory>/prompt_versions.json`` (empty before the first commit or
  when absent) and writes the canonical manifest to the working tree, only when its
  bytes change. ``prompts_directory`` must lie inside a git working tree.
- ``check_working_tree(prompts_directory) -> tuple[PromptName, ...]``: the stale names
  (``stale_names``) of the working-tree manifest against that plan. Writes nothing.
- ``StalePrompts``: frozen dataclass ``{prompts_directory: str, names: tuple[PromptName,
  ...]}``.
- ``check_index(root) -> tuple[StalePrompts, ...]``: for every prompts directory
  discovered in the index (sorted), plans from **staged** content against ``HEAD`` and
  compares the plan with the **staged** manifest; returns only the stale directories.
  Read-only: this is what the pre-commit hook runs.

Errors name their directory (``root_prompts.in_prompt_directory``):
``PromptNotFoundError``, ``PromptFormatError``, and ``PromptManifestError`` for git
failures, invalid manifests and write failures.

This module does NOT parse command lines or print (``versioning_cli`` does).
"""

from dataclasses import dataclass
from pathlib import Path

from base_harness.errors import PromptManifestError
from base_harness.prompts.git_repository import (
    find_repository_root,
    list_index_paths,
    read_head_file,
    read_index_file,
)
from base_harness.prompts.prompt_directory import PromptDirectory
from base_harness.prompts.root_prompts import (
    discover_prompt_directories,
    in_prompt_directory,
    list_root_prompt_names,
    validated_root_fingerprints,
)
from base_harness.prompts.template_text import normalise_template_bytes
from base_harness.prompts.version_manifest import (
    MANIFEST_FILE_NAME,
    PromptVersionManifest,
    parse_manifest_bytes,
    write_manifest,
)
from base_harness.prompts.version_planning import ManifestPlan, plan_manifest, stale_names
from base_harness.types import PromptName

__all__ = [
    "StalePrompts",
    "check_index",
    "check_working_tree",
    "discover_prompt_directories",
    "record_working_tree",
]


@dataclass(frozen=True, slots=True)
class StalePrompts:
    """The stale prompt names of one prompts directory (repository-relative)."""

    prompts_directory: str
    names: tuple[PromptName, ...]


# ---- Working tree ----


def record_working_tree(prompts_directory: Path) -> ManifestPlan:
    """Plan from the working tree against HEAD and write the canonical manifest."""
    plan, _recorded_manifest = _plan_working_tree(prompts_directory)
    write_manifest(prompts_directory / MANIFEST_FILE_NAME, plan.manifest)

    return plan


def check_working_tree(prompts_directory: Path) -> tuple[PromptName, ...]:
    """Return the stale names of the working-tree manifest, sorted; empty when current."""
    plan, recorded_manifest = _plan_working_tree(prompts_directory)

    return stale_names(plan.manifest, recorded_manifest)


def _plan_working_tree(prompts_directory: Path) -> tuple[ManifestPlan, PromptVersionManifest]:
    """Plan a working-tree directory against HEAD; return the plan and the recorded manifest."""
    prompt_directory = PromptDirectory(prompts_directory)

    with in_prompt_directory(str(prompts_directory)):
        fingerprints = validated_root_fingerprints(
            prompt_directory.root_names(), prompt_directory.read_source
        )
        root = find_repository_root(prompts_directory)
        committed_manifest = _committed_manifest(
            root, _repository_relative(root, prompts_directory)
        )

    return (plan_manifest(fingerprints, committed_manifest), prompt_directory.manifest)


def _repository_relative(root: Path, prompts_directory: Path) -> str:
    """Return the ``/``-separated path of ``prompts_directory`` relative to ``root``."""
    try:
        relative = prompts_directory.resolve().relative_to(root.resolve())
    except ValueError as error:
        raise PromptManifestError(
            f"Prompts directory {prompts_directory} is not inside the repository {root}.",
            details={"prompts_directory": str(prompts_directory)},
        ) from error

    return relative.as_posix()


# ---- Git index ----


def check_index(root: Path) -> tuple[StalePrompts, ...]:
    """Return the prompts directories whose staged manifest is stale against staged content."""
    index_paths = list_index_paths(root)
    stale_directories: list[StalePrompts] = []

    for directory in discover_prompt_directories(index_paths):
        names = _stale_in_index(root, directory, index_paths)

        if names:
            stale_directories.append(StalePrompts(prompts_directory=directory, names=names))

    return tuple(stale_directories)


def _stale_in_index(
    root: Path, directory: str, index_paths: tuple[str, ...]
) -> tuple[PromptName, ...]:
    """Plan one directory from staged content against HEAD; compare with the staged manifest."""
    prefix = f"{directory}/"
    indexed = frozenset(index_paths)
    manifest_path = prefix + MANIFEST_FILE_NAME

    def read_staged_source(template_name: str) -> str | None:
        path = prefix + template_name

        if path not in indexed:
            return None

        return normalise_template_bytes(read_index_file(root, path), source_description=path)

    relative_paths = [path.removeprefix(prefix) for path in index_paths if path.startswith(prefix)]

    with in_prompt_directory(f"{directory} (git index)"):
        fingerprints = validated_root_fingerprints(
            list_root_prompt_names(relative_paths), read_staged_source
        )
        committed_manifest = _committed_manifest(root, directory)
        staged_bytes = read_index_file(root, manifest_path) if manifest_path in indexed else None
        staged_manifest = _manifest_from_bytes(staged_bytes, f":{manifest_path} (git index)")

    return stale_names(plan_manifest(fingerprints, committed_manifest).manifest, staged_manifest)


# ---- Manifests in git ----


def _committed_manifest(root: Path, directory: str) -> PromptVersionManifest:
    """Return the manifest of a repository-relative directory at HEAD (empty when absent)."""
    manifest_path = MANIFEST_FILE_NAME if directory == "." else f"{directory}/{MANIFEST_FILE_NAME}"

    return _manifest_from_bytes(read_head_file(root, manifest_path), f"HEAD:{manifest_path}")


def _manifest_from_bytes(raw: bytes | None, source_description: str) -> PromptVersionManifest:
    """Parse manifest bytes from git; ``None`` (absent) is an empty manifest."""
    if raw is None:
        return PromptVersionManifest()

    return parse_manifest_bytes(raw, source_description=source_description)
