"""Unit tests for the version manifest models, parsing and canonical writing.

Contract under test
-------------------
- ``serialise_manifest`` writes sorted keys, a 2-space indent and a trailing newline,
  and parsing that text gives back an equal manifest (round trip).
- ``read_manifest`` returns an empty manifest when the file is absent.
- Invalid manifests raise ``PromptManifestError``: text that is not JSON, a key repeated
  in one object, a non-object root, a version below 1, a fingerprint that is not 64
  lowercase hex characters, a key that breaks the prompt name rule, an unknown key, and
  bytes that are not UTF-8.
- ``write_manifest`` writes the canonical text as LF bytes and leaves an identical file
  untouched.

Real files under ``tmp_path`` where reading or writing is under test.
"""

import os
from pathlib import Path

import pytest

from base_harness.errors import PromptManifestError
from base_harness.prompts import (
    PromptVersionEntry,
    PromptVersionManifest,
    parse_manifest_text,
    read_manifest,
    serialise_manifest,
    write_manifest,
)
from base_harness.types import PromptName

FINGERPRINT_A = "a" * 64
FINGERPRINT_B = "b" * 64
MANIFEST = PromptVersionManifest(
    prompts={
        PromptName("zeta"): PromptVersionEntry(version=2, fingerprint=FINGERPRINT_B),
        PromptName("alpha"): PromptVersionEntry(version=1, fingerprint=FINGERPRINT_A),
    }
)
CANONICAL_TEXT = (
    "{\n"
    '  "prompts": {\n'
    '    "alpha": {\n'
    f'      "fingerprint": "{FINGERPRINT_A}",\n'
    '      "version": 1\n'
    "    },\n"
    '    "zeta": {\n'
    f'      "fingerprint": "{FINGERPRINT_B}",\n'
    '      "version": 2\n'
    "    }\n"
    "  }\n"
    "}\n"
)


def test_serialisation_is_canonical_and_round_trips() -> None:
    assert serialise_manifest(MANIFEST) == CANONICAL_TEXT
    assert parse_manifest_text(CANONICAL_TEXT, source_description="t") == MANIFEST


def test_an_absent_manifest_file_is_an_empty_manifest(tmp_path: Path) -> None:
    assert read_manifest(tmp_path / "prompt_versions.json") == PromptVersionManifest()


@pytest.mark.parametrize(
    "text",
    [
        "{not json",
        '{"prompts": {}, "prompts": {}}',
        "[]",
        f'{{"prompts": {{"x": {{"version": 0, "fingerprint": "{FINGERPRINT_A}"}}}}}}',
        f'{{"prompts": {{"x": {{"version": 1, "fingerprint": "{FINGERPRINT_A.upper()}"}}}}}}',
        '{"prompts": {"x": {"version": 1, "fingerprint": "abc"}}}',
        f'{{"prompts": {{"Bad-Name": {{"version": 1, "fingerprint": "{FINGERPRINT_A}"}}}}}}',
        '{"prompts": {}, "generated": "today"}',
    ],
    ids=[
        "not-json",
        "repeated-key",
        "non-object-root",
        "version-zero",
        "uppercase-fingerprint",
        "short-fingerprint",
        "bad-prompt-name",
        "unknown-key",
    ],
)
def test_invalid_manifest_text_raises_a_manifest_error(text: str) -> None:
    with pytest.raises(PromptManifestError) as raised:
        parse_manifest_text(text, source_description="prompts/prompt_versions.json")

    assert raised.value.details["source"] == "prompts/prompt_versions.json"


def test_manifest_bytes_that_are_not_utf8_raise_a_manifest_error(tmp_path: Path) -> None:
    manifest_path = tmp_path / "prompt_versions.json"
    manifest_path.write_bytes(b'{"prompts": "\xff"}')

    with pytest.raises(PromptManifestError):
        read_manifest(manifest_path)


def test_write_manifest_writes_lf_bytes_and_skips_identical_content(tmp_path: Path) -> None:
    manifest_path = tmp_path / "prompt_versions.json"

    write_manifest(manifest_path, MANIFEST)
    assert manifest_path.read_bytes() == CANONICAL_TEXT.encode()

    os.utime(manifest_path, ns=(1_000_000_000, 1_000_000_000))
    write_manifest(manifest_path, MANIFEST)

    assert manifest_path.stat().st_mtime_ns == 1_000_000_000
