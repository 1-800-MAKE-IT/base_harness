"""``RenderedPrompt``: a rendered prompt text together with its exact version identity.

Contract
--------
Public names:
- ``RenderedPrompt``: ``@dataclass(frozen=True, slots=True)`` with
  - ``name: PromptName``;
  - ``text: str``: the rendered text;
  - ``version: int | None``: the version recorded in the manifest of the directory the
    template came from, or ``None`` when the manifest has no entry for the name;
  - ``fingerprint: str``: the sha256 hex digest of the template and its includes, as
    they are now (``fingerprinting.compute_fingerprint``);
  - ``is_dirty: bool``: True when the manifest has an entry whose fingerprint differs
    from ``fingerprint``. An unversioned prompt is never dirty;
  - ``version_label: str``: ``"<name>@v<version>#<fingerprint[:12]>"``, plus ``+dirty``
    when dirty, or ``"<name>@unversioned#<fingerprint[:12]>"`` without an entry. Logs,
    events, agent results and eval reports carry this label.
- ``RenderedPrompt.create(name, text, *, fingerprint, recorded_entry)``: derives
  ``version``, ``is_dirty`` and ``version_label`` from the manifest entry (or ``None``),
  so the labelling rule lives in one place.
- ``version_label_for(name, version, fingerprint, *, is_dirty) -> str``: the label rule.

This module does NOT render templates, compute fingerprints or read manifests.
"""

from dataclasses import dataclass

from base_harness.prompts.version_manifest import PromptVersionEntry
from base_harness.types import PromptName

_LABEL_FINGERPRINT_LENGTH = 12


# ---- Label rule ----


def version_label_for(
    name: PromptName, version: int | None, fingerprint: str, *, is_dirty: bool
) -> str:
    """Return ``name@v3#abcdef123456`` (``+dirty``) or ``name@unversioned#abcdef123456``."""
    short_fingerprint = fingerprint[:_LABEL_FINGERPRINT_LENGTH]

    if version is None:
        return f"{name}@unversioned#{short_fingerprint}"

    dirty_suffix = "+dirty" if is_dirty else ""

    return f"{name}@v{version}#{short_fingerprint}{dirty_suffix}"


# ---- Rendered prompt ----


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    """A rendered prompt and the version identity of the template that produced it."""

    name: PromptName
    text: str
    version: int | None
    fingerprint: str
    is_dirty: bool
    version_label: str

    @classmethod
    def create(
        cls,
        name: PromptName,
        text: str,
        *,
        fingerprint: str,
        recorded_entry: PromptVersionEntry | None,
    ) -> "RenderedPrompt":
        """Build a rendered prompt, deriving version, dirtiness and label from the entry."""
        if recorded_entry is None:
            version: int | None = None
            is_dirty = False
        else:
            version = recorded_entry.version
            is_dirty = recorded_entry.fingerprint != fingerprint

        return cls(
            name=name,
            text=text,
            version=version,
            fingerprint=fingerprint,
            is_dirty=is_dirty,
            version_label=version_label_for(name, version, fingerprint, is_dirty=is_dirty),
        )
