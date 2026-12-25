"""Unit tests for ``planned_manifest`` and the manifest's canonical text.

Contract under test
-------------------
- ``planned_manifest`` is pure, with the committed manifest as its only reference:
  - an unchanged fingerprint keeps its committed entry;
  - a changed one gets the committed version + 1 and the new fingerprint;
  - a new name gets version 1;
  - committed entries of removed templates are kept, so versions never repeat.
- ``serialise_manifest`` writes sorted, indented JSON, so a commit shows only what changed,
  and ``parse_manifest_text`` reads it back.

Pure: manifests are built in code; no files, no git.
"""

from collections.abc import Mapping

import pytest

from base_harness.prompts import PromptVersionEntry, PromptVersionManifest
from base_harness.prompts.version_manifest import parse_manifest_text, serialise_manifest
from base_harness.prompts.versioning import planned_manifest
from base_harness.types import PromptName

FIRST_FINGERPRINT = "1" * 64
SECOND_FINGERPRINT = "2" * 64
PROMPT = PromptName("prompt")


def manifest_of(**entries: tuple[int, str]) -> PromptVersionManifest:
    return PromptVersionManifest(
        prompts={
            PromptName(name): PromptVersionEntry(version=version, fingerprint=fingerprint)
            for name, (version, fingerprint) in entries.items()
        }
    )


@pytest.mark.parametrize(
    ("committed", "fingerprints", "expected"),
    [
        (
            manifest_of(prompt=(3, FIRST_FINGERPRINT)),
            {PROMPT: FIRST_FINGERPRINT},
            manifest_of(prompt=(3, FIRST_FINGERPRINT)),
        ),
        (
            manifest_of(prompt=(3, FIRST_FINGERPRINT)),
            {PROMPT: SECOND_FINGERPRINT},
            manifest_of(prompt=(4, SECOND_FINGERPRINT)),
        ),
        (
            manifest_of(),
            {PROMPT: FIRST_FINGERPRINT},
            manifest_of(prompt=(1, FIRST_FINGERPRINT)),
        ),
        (
            manifest_of(prompt=(3, FIRST_FINGERPRINT)),
            {},
            manifest_of(prompt=(3, FIRST_FINGERPRINT)),
        ),
    ],
    ids=["unchanged", "changed", "new", "removed-kept"],
)
def test_planned_manifest_rules(
    committed: PromptVersionManifest,
    fingerprints: Mapping[PromptName, str],
    expected: PromptVersionManifest,
) -> None:
    assert planned_manifest(committed, fingerprints) == expected


def test_the_manifest_text_is_sorted_and_reads_back() -> None:
    manifest = manifest_of(beta=(2, SECOND_FINGERPRINT), alpha=(1, FIRST_FINGERPRINT))

    text = serialise_manifest(manifest)

    assert text.startswith('{\n  "prompts": {\n    "alpha": {\n      "fingerprint": "111')
    assert text.endswith("}\n")
    assert parse_manifest_text(text, source="test") == manifest
