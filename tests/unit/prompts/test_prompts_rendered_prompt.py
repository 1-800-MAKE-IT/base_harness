"""Unit tests for ``RenderedPrompt.create`` and its version label rule.

Contract under test
-------------------
- With a manifest entry whose fingerprint matches: version from the entry, not dirty,
  label ``name@v<N>#<fingerprint[:12]>``.
- With an entry whose fingerprint differs: the entry's version, dirty, and ``+dirty``
  appended to a label that shows the **current** fingerprint.
- Without an entry: version ``None``, not dirty, label ``name@unversioned#<fp[:12]>``.

Pure: values are built in code.
"""

import pytest

from base_harness.prompts import PromptVersionEntry, RenderedPrompt
from base_harness.types import PromptName

CURRENT = "abcdef123456" + "0" * 52
RECORDED_OTHER = "f" * 64


@pytest.mark.parametrize(
    ("recorded_entry", "version", "is_dirty", "label"),
    [
        (PromptVersionEntry(version=3, fingerprint=CURRENT), 3, False, "react@v3#abcdef123456"),
        (
            PromptVersionEntry(version=3, fingerprint=RECORDED_OTHER),
            3,
            True,
            "react@v3#abcdef123456+dirty",
        ),
        (None, None, False, "react@unversioned#abcdef123456"),
    ],
    ids=["recorded", "dirty", "unversioned"],
)
def test_version_identity_follows_the_manifest_entry(
    recorded_entry: PromptVersionEntry | None,
    version: int | None,
    is_dirty: bool,
    label: str,
) -> None:
    rendered = RenderedPrompt.create(
        PromptName("react"), "text", fingerprint=CURRENT, recorded_entry=recorded_entry
    )

    assert (rendered.version, rendered.is_dirty, rendered.version_label) == (
        version,
        is_dirty,
        label,
    )
    assert (rendered.name, rendered.text, rendered.fingerprint) == ("react", "text", CURRENT)
