"""``RenderedPrompt`` and ``version_label_for``: a rendered prompt text with its version label.

Contract
--------
Public names:
- ``RenderedPrompt``: ``@dataclass(frozen=True, slots=True)`` with
  - ``name: PromptName``: the root template name;
  - ``text: str``: the rendered text;
  - ``version_label: str``: the label that logs, events, agent results and eval reports
    carry, for example ``react_agent_system@v3#abcdef123456``.
- ``version_label_for(name, entry, fingerprint) -> str``: the one labelling rule.
  - ``entry is None`` (the manifest has no entry for ``name``) gives
    ``"<name>@unversioned#<fingerprint[:12]>"``;
  - otherwise it gives ``"<name>@v<entry.version>#<fingerprint[:12]>"``, plus
    ``"+dirty"`` when ``entry.fingerprint`` differs from ``fingerprint`` (the files no
    longer match the recorded version).

Invariants: a ``RenderedPrompt`` is immutable, and the label is derived only here, so
every caller formats versions the same way.

This module does NOT render templates, compute fingerprints or read manifests.
"""

from dataclasses import dataclass

from base_harness.prompts.version_manifest import PromptVersionEntry
from base_harness.types import PromptName

_SHORT_FINGERPRINT_LENGTH = 12


# ---- Rendered prompt ----


@dataclass(frozen=True, slots=True)
class RenderedPrompt:
    """A rendered prompt text and the version label of the template that produced it."""

    name: PromptName
    text: str
    version_label: str


# ---- Label rule ----


def version_label_for(name: PromptName, entry: PromptVersionEntry | None, fingerprint: str) -> str:
    """Return ``name@v3#abcdef123456`` (plus ``+dirty``) or ``name@unversioned#abcdef123456``."""
    short_fingerprint = fingerprint[:_SHORT_FINGERPRINT_LENGTH]

    if entry is None:
        return f"{name}@unversioned#{short_fingerprint}"

    label = f"{name}@v{entry.version}#{short_fingerprint}"

    if entry.fingerprint != fingerprint:
        return f"{label}+dirty"

    return label
