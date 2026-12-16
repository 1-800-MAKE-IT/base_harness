"""The prompt version manifest (``prompt_versions.json``): its models, reading and writing.

Contract
--------
Public names:
- ``MANIFEST_FILE_NAME = "prompt_versions.json"``: the manifest's file name in every
  prompts directory.
- ``PromptVersionEntry(HarnessDataModel)``: ``version: int`` (``>= 1``) and
  ``fingerprint: str`` (64 lowercase hex characters, a sha256 hex digest).
- ``PromptVersionManifest(HarnessDataModel)``: ``prompts: FrozenMapping[PromptName,
  PromptVersionEntry]``, default empty; keys follow the prompt name rule.
- ``parse_manifest_text(text, *, source_description) -> PromptVersionManifest``: strict
  JSON (a key repeated in one object is rejected), then strict validation through
  ``config.validate_settings``.
- ``parse_manifest_bytes(raw, *, source_description) -> PromptVersionManifest``: strict
  UTF-8 decoding, then ``parse_manifest_text`` (for manifests read from git).
- ``read_manifest(path) -> PromptVersionManifest``: an empty manifest when no file
  exists at ``path``; otherwise the file's bytes parsed as above.
- ``serialise_manifest(manifest) -> str``: the canonical text: sorted keys, a 2-space
  indent and a trailing newline. Equal manifests always serialise to equal text.
- ``write_manifest(path, manifest)``: writes the canonical text as UTF-8 bytes (so line
  endings stay LF on every platform), only when the file's bytes differ.

Errors: ``PromptManifestError`` (details ``source``) for unreadable or unwritable files,
text that is not UTF-8, invalid JSON, a repeated key, or data that fails validation (the
``ConfigurationError`` is chained as the cause).

The manifest is written only by ``base-harness-prompts record``
(``versioning_operations.record_working_tree``); this module does NOT plan versions or
touch git.
"""

import json
from pathlib import Path

from pydantic import Field

from base_harness.config import (
    FrozenMapping,
    HarnessDataModel,
    ImmutableMapping,
    validate_settings,
)
from base_harness.errors import ConfigurationError, PromptManifestError
from base_harness.prompts.prompt_metadata import PromptNameField

MANIFEST_FILE_NAME = "prompt_versions.json"


# ---- Models ----


class PromptVersionEntry(HarnessDataModel):
    """One recorded prompt version: its number and the fingerprint it was recorded for."""

    version: int = Field(ge=1, description="The prompt version number, from 1.")
    fingerprint: str = Field(
        pattern=r"^[0-9a-f]{64}$",
        description="The sha256 hex digest of the template and its includes.",
    )


class PromptVersionManifest(HarnessDataModel):
    """Every recorded prompt version of one prompts directory, keyed by prompt name."""

    prompts: FrozenMapping[PromptNameField, PromptVersionEntry] = Field(
        default=ImmutableMapping(),
        description="Recorded versions by prompt name; empty means nothing is recorded.",
    )


# ---- Reading ----


class _RepeatedKeyError(ValueError):
    """A JSON object repeats a key (raised inside ``json.loads``)."""


def _object_without_repeated_keys(pairs: list[tuple[str, object]]) -> dict[str, object]:
    """``json.loads`` object hook that rejects a key repeated in one object."""
    keys = [key for key, _value in pairs]

    if len(set(keys)) != len(keys):
        raise _RepeatedKeyError("a key is repeated in one JSON object")

    return dict(pairs)


def parse_manifest_text(text: str, *, source_description: str) -> PromptVersionManifest:
    """Parse manifest JSON text strictly and validate it.

    Raises:
        PromptManifestError: The JSON is invalid, repeats a key, or fails validation.
    """
    details = {"source": source_description}

    try:
        data = json.loads(text, object_pairs_hook=_object_without_repeated_keys)
    except ValueError as error:
        # JSONDecodeError and _RepeatedKeyError are both ValueErrors.
        raise PromptManifestError(
            f"Prompt manifest {source_description} is not valid JSON: {error}", details=details
        ) from error

    if not isinstance(data, dict):
        raise PromptManifestError(
            f"Prompt manifest {source_description} must hold a JSON object at the top level.",
            details=details,
        )

    try:
        return validate_settings(data, PromptVersionManifest, source_description=source_description)
    except ConfigurationError as error:
        raise PromptManifestError(
            f"Prompt manifest {source_description} is invalid:\n{error.message}", details=details
        ) from error


def read_manifest(path: Path) -> PromptVersionManifest:
    """Read the manifest at ``path``; an absent file is an empty manifest.

    Raises:
        PromptManifestError: The file cannot be read, is not UTF-8, or is invalid.
    """
    source = str(path)

    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return PromptVersionManifest()
    except OSError as error:
        raise PromptManifestError(
            f"Cannot read prompt manifest {source}: {error}", details={"source": source}
        ) from error

    return parse_manifest_bytes(raw, source_description=source)


def parse_manifest_bytes(raw: bytes, *, source_description: str) -> PromptVersionManifest:
    """Decode manifest bytes as strict UTF-8, then parse them like ``parse_manifest_text``.

    Raises:
        PromptManifestError: The bytes are not UTF-8, or the text is invalid.
    """
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as error:
        raise PromptManifestError(
            f"Prompt manifest {source_description} is not valid UTF-8 text.",
            details={"source": source_description},
        ) from error

    return parse_manifest_text(text, source_description=source_description)


# ---- Writing ----


def serialise_manifest(manifest: PromptVersionManifest) -> str:
    """Return the canonical manifest text: sorted keys, 2-space indent, trailing newline."""
    return json.dumps(manifest.model_dump(mode="json"), sort_keys=True, indent=2) + "\n"


def write_manifest(path: Path, manifest: PromptVersionManifest) -> None:
    """Write the canonical manifest as UTF-8 bytes, only when the file's bytes differ.

    Raises:
        PromptManifestError: The file cannot be read or written.
    """
    canonical = serialise_manifest(manifest).encode("utf-8")

    try:
        if path.is_file() and path.read_bytes() == canonical:
            return

        path.write_bytes(canonical)
    except OSError as error:
        raise PromptManifestError(
            f"Cannot write prompt manifest {path}: {error}",
            hint="Check that the prompts directory is writable.",
            details={"source": str(path)},
        ) from error
