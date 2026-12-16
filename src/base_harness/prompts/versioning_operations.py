"""Versioning operations: record and check prompt manifests from the working tree or git index.

Contract
--------
Public names:
- ``discover_prompt_directories(paths) -> tuple[str, ...]``: re-exported from
  ``root_prompts``: the sorted directories that directly contain at least one
  ``*.md.j2`` and are named ``prompts`` or ``prompt_templates``.
- ``record_working_tree(prompts_dir) -> ManifestPlan``: plans from the working-tree files
  against the directory's current manifest (the one reference) and writes the canonical
  manifest (only when its bytes change).
- ``check_working_tree(prompts_dir) -> tuple[PromptName, ...]``: the stale names, sorted:
  prompts whose recorded entry differs from the plan, is missing, or no longer has a
  template. Empty means the manifest is current. Writes nothing.
- ``record_index(root) -> tuple[ManifestPlan, ...]``: for every prompts directory
  discovered in the index (sorted), plans from **index** content against two
  references, ``HEAD:<dir>/prompt_versions.json`` and the staged manifest (each empty
  when absent). If any directory fails, it raises before writing anything; then it
  writes each canonical manifest to the working tree and stages them all.
- ``commit_message_trailers(root) -> tuple[str, ...]``: compares each staged manifest of
  a discovered directory with ``HEAD`` and returns, sorted,
  ``Prompt-Version: <dir>/<name> v<N> (<fingerprint[:12]>)`` for every entry that is new
  or whose version changed.

Every root prompt is validated before it is fingerprinted
(``root_prompts.validated_root_fingerprints``). Errors name their directory
(``root_prompts.in_prompt_directory``): ``PromptNotFoundError``, ``PromptFormatError``
and ``PromptManifestError`` (also for git and write failures).

This module does NOT parse command lines or print (``versioning_cli`` does).
"""

from pathlib import Path

from base_harness.prompts.git_repository import (
    list_index_paths,
    read_index_file,
    read_revision_file,
    stage_paths,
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
from base_harness.prompts.version_planning import ManifestPlan, plan_manifest
from base_harness.types import PromptName

__all__ = [
    "check_working_tree",
    "commit_message_trailers",
    "discover_prompt_directories",
    "record_index",
    "record_working_tree",
]


# ---- Working tree ----


def _plan_working_tree(prompts_dir: Path) -> tuple[ManifestPlan, PromptVersionManifest]:
    """Plan a working-tree directory against its current manifest; return both."""
    prompt_directory = PromptDirectory(prompts_dir)

    with in_prompt_directory(str(prompts_dir)):
        fingerprints = validated_root_fingerprints(
            prompt_directory.root_names(), prompt_directory.read_source
        )

    current_manifest = prompt_directory.manifest

    return (plan_manifest(fingerprints, (current_manifest,)), current_manifest)


def record_working_tree(prompts_dir: Path) -> ManifestPlan:
    """Plan from the working tree and write the canonical manifest."""
    plan, _current_manifest = _plan_working_tree(prompts_dir)
    write_manifest(prompts_dir / MANIFEST_FILE_NAME, plan.manifest)

    return plan


def check_working_tree(prompts_dir: Path) -> tuple[PromptName, ...]:
    """Return the prompts whose recorded entry is stale, sorted; empty when current."""
    plan, current_manifest = _plan_working_tree(prompts_dir)
    planned_entries = plan.manifest.prompts
    recorded_entries = current_manifest.prompts

    names = set(planned_entries) | set(recorded_entries)

    return tuple(
        sorted(name for name in names if planned_entries.get(name) != recorded_entries.get(name))
    )


# ---- Git index ----


def record_index(root: Path) -> tuple[ManifestPlan, ...]:
    """Plan every prompts directory from index content, then write and stage the manifests."""
    index_paths = list_index_paths(root)

    # Plan every directory first: any failure raises before a single file is written.
    planned = [
        (f"{directory}/{MANIFEST_FILE_NAME}", _plan_index_directory(root, directory, index_paths))
        for directory in discover_prompt_directories(index_paths)
    ]

    for manifest_path, plan in planned:
        write_manifest(root / manifest_path, plan.manifest)

    stage_paths(root, [manifest_path for manifest_path, _plan in planned])

    return tuple(plan for _manifest_path, plan in planned)


def _plan_index_directory(root: Path, directory: str, index_paths: tuple[str, ...]) -> ManifestPlan:
    """Plan one directory from index content against HEAD's and the staged manifest."""
    prefix = f"{directory}/"
    indexed = frozenset(index_paths)

    def read_index_source(template_name: str) -> str | None:
        path = prefix + template_name

        if path not in indexed:
            return None

        return normalise_template_bytes(read_index_file(root, path), source_description=path)

    relative_paths = [path.removeprefix(prefix) for path in index_paths if path.startswith(prefix)]

    with in_prompt_directory(f"{directory} (git index)"):
        fingerprints = validated_root_fingerprints(
            list_root_prompt_names(relative_paths), read_index_source
        )

    head_manifest, staged_manifest = _head_and_staged_manifests(root, directory, indexed)

    return plan_manifest(fingerprints, (head_manifest, staged_manifest))


def commit_message_trailers(root: Path) -> tuple[str, ...]:
    """Return a sorted ``Prompt-Version`` trailer for each new or changed staged entry."""
    index_paths = list_index_paths(root)
    indexed = frozenset(index_paths)
    trailers: list[str] = []

    for directory in discover_prompt_directories(index_paths):
        head_manifest, staged_manifest = _head_and_staged_manifests(root, directory, indexed)

        for name, entry in staged_manifest.prompts.items():
            head_entry = head_manifest.prompts.get(name)

            if head_entry is None or head_entry.version != entry.version:
                trailers.append(
                    f"Prompt-Version: {directory}/{name} v{entry.version} "
                    f"({entry.fingerprint[:12]})"
                )

    return tuple(sorted(trailers))


# ---- Manifests in git ----


def _head_and_staged_manifests(
    root: Path, directory: str, indexed: frozenset[str]
) -> tuple[PromptVersionManifest, PromptVersionManifest]:
    """Return the manifest of ``directory`` at ``HEAD`` and in the index (empty when absent)."""
    manifest_path = f"{directory}/{MANIFEST_FILE_NAME}"
    head_bytes = read_revision_file(root, "HEAD", manifest_path)
    staged_bytes = read_index_file(root, manifest_path) if manifest_path in indexed else None

    return (
        _manifest_from_bytes(head_bytes, f"HEAD:{manifest_path}"),
        _manifest_from_bytes(staged_bytes, f":{manifest_path} (git index)"),
    )


def _manifest_from_bytes(raw: bytes | None, source_description: str) -> PromptVersionManifest:
    """Parse manifest bytes from git; ``None`` (absent) is an empty manifest."""
    if raw is None:
        return PromptVersionManifest()

    return parse_manifest_bytes(raw, source_description=source_description)
