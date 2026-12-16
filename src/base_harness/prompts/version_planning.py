"""Version planning: decide each prompt's version from its fingerprint and reference manifests.

Contract
--------
Public names:
- ``PromptVersionChange``: frozen dataclass ``{name, previous_version: int | None,
  new_version: int, fingerprint}``, one prompt whose recorded version changes (or that
  is recorded for the first time, ``previous_version`` ``None``).
- ``ManifestPlan``: frozen dataclass ``{manifest: PromptVersionManifest, changes:
  tuple[PromptVersionChange, ...]}``; ``changes`` is sorted by name.
- ``plan_manifest(fingerprints, references) -> ManifestPlan``: pure and deterministic
  (the order of ``references`` does not matter). For each name in ``fingerprints``,
  among the entries the references hold for it:
  1. no reference holds the name: version 1;
  2. every entry at the highest recorded version has this fingerprint: keep that
     version (with agreeing references, the plain "unchanged" case);
  3. otherwise: the highest recorded version + 1.
  Names absent from ``fingerprints`` are dropped from the planned manifest.
  ``previous_version`` is the highest recorded version (``None`` for rule 1); a change
  is reported whenever ``new_version`` differs from it.

Why "entries at the highest version" rather than "every entry": versions only increase
along a history, so a reference's entry is its history's highest version. Keeping the
highest version is therefore safe whenever everyone holding it agrees on the content,
and two common flows stay idempotent: running ``record`` before committing, and
retrying a commit after the hook already staged a bumped manifest (HEAD ``v1#x``,
staged ``v2#y``, index content ``y`` keeps ``v2`` instead of bumping to ``v3``). A merge
whose sides recorded different content under the same version still bumps.

This module does NOT compute fingerprints, read manifests or touch git.
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass

from base_harness.prompts.version_manifest import PromptVersionEntry, PromptVersionManifest
from base_harness.types import PromptName

# ---- Plan types ----


@dataclass(frozen=True, slots=True)
class PromptVersionChange:
    """One prompt whose recorded version changes, or that is recorded for the first time."""

    name: PromptName
    previous_version: int | None
    new_version: int
    fingerprint: str


@dataclass(frozen=True, slots=True)
class ManifestPlan:
    """The planned manifest and the version changes it introduces, sorted by name."""

    manifest: PromptVersionManifest
    changes: tuple[PromptVersionChange, ...]


# ---- Planning ----


def plan_manifest(
    fingerprints: Mapping[PromptName, str],
    references: Sequence[PromptVersionManifest],
) -> ManifestPlan:
    """Plan the manifest for ``fingerprints`` against the ``references`` (see the rules)."""
    planned_entries: dict[PromptName, PromptVersionEntry] = {}
    changes: list[PromptVersionChange] = []

    for name in sorted(fingerprints):
        fingerprint = fingerprints[name]
        recorded_entries = [
            reference.prompts[name] for reference in references if name in reference.prompts
        ]

        previous_version = _highest_version(recorded_entries)
        new_version = _planned_version(recorded_entries, previous_version, fingerprint)

        planned_entries[name] = PromptVersionEntry(version=new_version, fingerprint=fingerprint)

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


def _highest_version(recorded_entries: Sequence[PromptVersionEntry]) -> int | None:
    """Return the highest recorded version, or ``None`` when nothing is recorded."""
    if not recorded_entries:
        return None

    return max(entry.version for entry in recorded_entries)


def _planned_version(
    recorded_entries: Sequence[PromptVersionEntry],
    highest_version: int | None,
    fingerprint: str,
) -> int:
    """Apply the planning rules to one prompt's recorded entries."""
    if highest_version is None:
        return 1

    holders_of_highest = [entry for entry in recorded_entries if entry.version == highest_version]

    if all(entry.fingerprint == fingerprint for entry in holders_of_highest):
        return highest_version

    return highest_version + 1
