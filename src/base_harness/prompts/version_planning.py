"""Version planning: each prompt's version from its fingerprint and HEAD's committed manifest.

Contract
--------
Public names:
- ``PromptVersionChange``: frozen dataclass ``{name, previous_version: int | None,
  new_version: int, fingerprint}``: one prompt whose version differs from the committed
  one (``previous_version`` ``None`` for a prompt new since the commit).
- ``ManifestPlan``: frozen dataclass ``{manifest: PromptVersionManifest, changes:
  tuple[PromptVersionChange, ...]}``; ``changes`` is sorted by name.
- ``plan_manifest(fingerprints, committed_manifest) -> ManifestPlan``: pure and
  deterministic. The only reference is the manifest committed at ``HEAD``:
  1. a prompt whose fingerprint equals its committed entry keeps that version;
  2. a prompt whose fingerprint differs gets the committed version + 1;
  3. a prompt with no committed entry gets version 1;
  4. a committed entry whose prompt no longer exists is kept unchanged, so a deleted
     prompt keeps its versions and a re-added one continues after them: a
     ``(name, version)`` pair never names two contents.
  Because nothing but the commit is consulted, planning is idempotent until the next
  commit: editing and recording again keeps ``committed + 1``.
- ``stale_names(planned, recorded) -> tuple[PromptName, ...]``: the names, sorted, whose
  entry differs between two manifests (present in one only included). Empty means the
  recorded manifest is current.

This module does NOT compute fingerprints, read manifests or touch git.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from base_harness.prompts.version_manifest import PromptVersionEntry, PromptVersionManifest
from base_harness.types import PromptName

# ---- Plan types ----


@dataclass(frozen=True, slots=True)
class PromptVersionChange:
    """One prompt whose version differs from the committed one, or that is new."""

    name: PromptName
    previous_version: int | None
    new_version: int
    fingerprint: str


@dataclass(frozen=True, slots=True)
class ManifestPlan:
    """The planned manifest and its changes against the commit, sorted by name."""

    manifest: PromptVersionManifest
    changes: tuple[PromptVersionChange, ...]


# ---- Planning ----


def plan_manifest(
    fingerprints: Mapping[PromptName, str],
    committed_manifest: PromptVersionManifest,
) -> ManifestPlan:
    """Plan the manifest for ``fingerprints`` against the committed manifest (see the rules)."""
    # Committed entries of deleted prompts stay as they are (rule 4).
    planned_entries: dict[PromptName, PromptVersionEntry] = dict(committed_manifest.prompts)
    changes: list[PromptVersionChange] = []

    for name in sorted(fingerprints):
        fingerprint = fingerprints[name]
        committed_entry = committed_manifest.prompts.get(name)
        new_version = _planned_version(committed_entry, fingerprint)

        planned_entries[name] = PromptVersionEntry(version=new_version, fingerprint=fingerprint)

        previous_version = None if committed_entry is None else committed_entry.version

        if new_version != previous_version:
            changes.append(
                PromptVersionChange(
                    name=name,
                    previous_version=previous_version,
                    new_version=new_version,
                    fingerprint=fingerprint,
                )
            )

    return ManifestPlan(
        manifest=PromptVersionManifest(prompts=planned_entries),
        changes=tuple(changes),
    )


def _planned_version(committed_entry: PromptVersionEntry | None, fingerprint: str) -> int:
    """Apply rules 1 to 3 to one prompt."""
    if committed_entry is None:
        return 1

    if committed_entry.fingerprint == fingerprint:
        return committed_entry.version

    return committed_entry.version + 1


# ---- Staleness ----


def stale_names(
    planned: PromptVersionManifest, recorded: PromptVersionManifest
) -> tuple[PromptName, ...]:
    """Return the names, sorted, whose entry differs between the two manifests."""
    names = set(planned.prompts) | set(recorded.prompts)

    return tuple(
        sorted(name for name in names if planned.prompts.get(name) != recorded.prompts.get(name))
    )
