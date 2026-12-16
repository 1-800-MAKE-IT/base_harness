"""Unit tests for ``plan_manifest``, the version-bump planning rules.

Contract under test (each case also runs with the references reversed: the plan must not
depend on their order)
-------------------
1. A name no reference holds starts at version 1 (a change from ``None``).
2. When every entry at the highest recorded version has the fingerprint, that version is
   kept and no change is reported: one unchanged reference; two agreeing references
   (a clean merge); HEAD ``v1#x`` with a staged ``v2#y`` and content ``y`` (a retried
   commit, or ``record`` before committing).
3. Otherwise the highest recorded version + 1: one changed reference; a merge whose two
   sides recorded different content under the same version; content that matches only
   a lower version than another reference's.
4. Names absent from the fingerprints are dropped.
Changes are sorted by name and carry the previous version.

Pure: manifests are built in code.
"""

import pytest

from base_harness.prompts import (
    PromptVersionChange,
    PromptVersionEntry,
    PromptVersionManifest,
    plan_manifest,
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
    ("references", "fingerprint", "expected_version", "previous_version"),
    [
        ((), X, 1, None),
        ((manifest(prompt=(3, X)),), X, 3, 3),
        ((manifest(prompt=(2, X)), manifest(prompt=(2, X))), X, 2, 2),
        ((manifest(prompt=(1, X)), manifest(prompt=(2, Y))), Y, 2, 2),
        ((manifest(prompt=(3, X)),), Y, 4, 3),
        ((manifest(prompt=(2, X)), manifest(prompt=(2, Y))), Y, 3, 2),
        ((manifest(prompt=(3, X)), manifest(prompt=(2, Y))), Y, 4, 3),
        ((manifest(prompt=(1, X)), manifest(prompt=(2, Y))), X, 3, 2),
    ],
    ids=[
        "new-name",
        "unchanged",
        "clean-merge",
        "retried-commit-keeps-staged-bump",
        "changed",
        "merge-same-version-different-content",
        "matches-only-a-lower-version",
        "reverted-to-head-while-staged-bumped",
    ],
)
def test_planning_rules(
    references: tuple[PromptVersionManifest, ...],
    fingerprint: str,
    expected_version: int,
    previous_version: int | None,
) -> None:
    for ordered_references in (references, tuple(reversed(references))):
        plan = plan_manifest({PROMPT: fingerprint}, ordered_references)

        assert plan.manifest == manifest(prompt=(expected_version, fingerprint))

        expected_changes = (
            ()
            if expected_version == previous_version
            else (PromptVersionChange(PROMPT, previous_version, expected_version, fingerprint),)
        )
        assert plan.changes == expected_changes


def test_absent_names_are_dropped_and_changes_are_sorted_by_name() -> None:
    reference = manifest(removed=(4, Z), beta=(1, X), alpha=(1, X))

    plan = plan_manifest({PromptName("beta"): Y, PromptName("alpha"): Y}, [reference])

    assert plan.manifest == manifest(alpha=(2, Y), beta=(2, Y))
    assert [change.name for change in plan.changes] == ["alpha", "beta"]
