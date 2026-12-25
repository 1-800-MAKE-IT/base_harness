"""The prompt version manifest (``prompt_versions.json``): its models, reading and writing.

Contract
--------
Every prompts directory holds one manifest, ``<directory>/prompt_versions.json``. It maps
each root template name to the version recorded for it and the fingerprint of the
template tree that version names.

Public names:
- ``MANIFEST_FILE_NAME = "prompt_versions.json"``.
- ``PromptVersionEntry(HarnessDataModel)``: ``version: int`` (``>= 1``) and
  ``fingerprint: str`` (a sha256 hex digest: 64 lowercase hex characters).
- ``PromptVersionManifest(HarnessDataModel)``: ``prompts: FrozenMapping[PromptName,
  PromptVersionEntry]``, empty by default.
- ``read_manifest(directory) -> PromptVersionManifest``: the manifest of ``directory``;
  a missing file gives an empty manifest.
- ``parse_manifest_text(text, *, source) -> PromptVersionManifest``: strict validation of the JSON
  text with ``model_validate_json``.
- ``serialise_manifest(manifest) -> str``: the canonical text: sorted keys, a 2-space
  indent and a trailing newline, so equal manifests always give equal text.
- ``write_manifest(directory, manifest)``: writes the canonical text to
  ``<directory>/prompt_versions.json`` as UTF-8, with LF line endings on every platform.

Errors: ``PromptManifestError`` when the text is not valid JSON or fails validation, with
the ``pydantic.ValidationError`` chained as the cause. Any other file system error is
raised raw.

This module does NOT plan versions, compute fingerprints or run git (``versioning`` does).
"""

import json
from pathlib import Path

from pydantic import Field, ValidationError

from base_harness.config import FrozenMapping, HarnessDataModel, ImmutableMapping
from base_harness.errors import PromptManifestError
from base_harness.types import PromptName

MANIFEST_FILE_NAME = "prompt_versions.json"


# ---- Models ----


class PromptVersionEntry(HarnessDataModel):
    """One recorded prompt version: its number and the fingerprint it was recorded for."""

    version: int = Field(ge=1)
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")


class PromptVersionManifest(HarnessDataModel):
    """Every recorded prompt version of one prompts directory, keyed by root template name."""

    prompts: FrozenMapping[PromptName, PromptVersionEntry] = Field(default_factory=ImmutableMapping)


# ---- Reading ----


def read_manifest(directory: Path) -> PromptVersionManifest:
    """Return the manifest of ``directory``; a missing file gives an empty manifest.

    Raises:
        PromptManifestError: The file is not valid JSON or fails validation.
    """
    manifest_path = directory / MANIFEST_FILE_NAME

    try:
        text = manifest_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return PromptVersionManifest()

    return parse_manifest_text(text, source=str(manifest_path))


def parse_manifest_text(text: str, *, source: str) -> PromptVersionManifest:
    """Validate manifest JSON text strictly; ``source`` says where it came from.

    Raises:
        PromptManifestError: The text is not valid JSON or fails validation.
    """
    try:
        return PromptVersionManifest.model_validate_json(text)
    except ValidationError as error:
        raise PromptManifestError(
            f"The prompt version manifest {source} is not valid JSON or does not match its schema."
        ) from error


# ---- Writing ----


def serialise_manifest(manifest: PromptVersionManifest) -> str:
    """Return the canonical manifest text: sorted keys, 2-space indent, trailing newline."""
    return json.dumps(manifest.model_dump(mode="json"), indent=2, sort_keys=True) + "\n"


def write_manifest(directory: Path, manifest: PromptVersionManifest) -> None:
    """Write the canonical manifest text to ``<directory>/prompt_versions.json``."""
    manifest_path = directory / MANIFEST_FILE_NAME

    # newline="\n" keeps the canonical LF line endings on Windows too.
    manifest_path.write_text(serialise_manifest(manifest), encoding="utf-8", newline="\n")
