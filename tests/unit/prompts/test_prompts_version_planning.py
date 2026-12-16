"""Unit tests for ``plan_manifest`` and ``stale_names``, the version planning rules.

Contract under test
-------------------
1. A prompt with no committed entry starts at version 1 (a change from ``None``).
2. A prompt whose fingerprint equals its committed entry keeps that version, with no change.
3. A prompt whose fingerprint differs gets the committed version + 1, never more: the
   committed manifest is the only reference, so planning is idempotent until a commit.
4. A committed entry whose prompt no longer exists is kept unchanged (a tombstone).
Changes are sorted by name and carry the previous version.
``stale_names`` lists, sorted, the names whose entries differ, including names present in
only one manifest.

Pure: manifests are built in code.
"""

import pytest

from base_harness.prompts import (
    PromptVersionChange,
    PromptVersionEntry,
    PromptVersionManifest,
    plan_manifest,
    stale_names,
)
from base_harness.types import PromptName

X = "1" * 64
Y = "2" * 64
Z = "3" * 64
PROMPT = PromptName("prompt")


def manifest(**entries: tuple[int, str]) -> PromptVersionManifest:
    return PromptVersionManifest(
        prompts={
            PromptName(name): PromptVersionEntry(version=version, fingerprint=fingerprint)
            for name, (version, fingerprint) in entries.items()
        }
    )


@pytest.mark.parametrize(
    ("committed", "fingerprint", "expected_version", "previous_version"),
    [
        (manifest(), X, 1, None),
        (manifest(prompt=(3, X)), X, 3, 3),
        (manifest(prompt=(3, X)), Y, 4, 3),
    ],
    ids=["new-prompt", "unchanged", "changed"],
)
def test_planning_rules(
    committed: PromptVersionManifest,
    fingerprint: str,
    expected_version: int,
    previous_version: int | None,
) -> None:
    plan = plan_manifest({PROMPT: fingerprint}, committed)

    assert plan.manifest == manifest(prompt=(expected_version, fingerprint))

    expected_changes = (
        ()
        if expected_version == previous_version
        else (PromptVersionChange(PROMPT, previous_version, expected_version, fingerprint),)
    )
    assert plan.changes == expected_changes


def test_replanning_from_the_planned_manifest_is_not_the_reference() -> None:
    committed = manifest(prompt=(1, X))
    first_edit = plan_manifest({PROMPT: Y}, committed)

    second_edit = plan_manifest({PROMPT: Z}, committed)

    assert first_edit.manifest == manifest(prompt=(2, Y))
    assert second_edit.manifest == manifest(prompt=(2, Z))


def test_deleted_prompts_keep_their_entries_and_changes_are_sorted_by_name() -> None:
    committed = manifest(removed=(4, Z), beta=(1, X), alpha=(1, X))

    plan = plan_manifest({PromptName("beta"): Y, PromptName("alpha"): Y}, committed)

    assert plan.manifest == manifest(alpha=(2, Y), beta=(2, Y), removed=(4, Z))
    assert [change.name for change in plan.changes] == ["alpha", "beta"]


def test_stale_names_lists_differing_and_one_sided_names_sorted() -> None:
    planned = manifest(same=(1, X), changed=(2, Y), only_planned=(1, X))
    recorded = manifest(same=(1, X), changed=(1, X), only_recorded=(1, X))

    assert stale_names(planned, recorded) == ("changed", "only_planned", "only_recorded")
    assert stale_names(planned, planned) == ()
