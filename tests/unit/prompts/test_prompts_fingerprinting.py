"""Unit tests for ``collect_template_sources`` and ``compute_fingerprint``.

Contract under test
-------------------
- The snapshot maps every canonical name of the tree to its source; ``./`` in an include
  is canonicalised away before the reader sees the name.
- The fingerprint is the sha256 over the snapshot, ordered by name and framed as
  ``name NUL source NUL``, frontmatter included.
- A change anywhere in the tree, a transitive include included, changes the fingerprint.
- An include cycle raises ``PromptFormatError("include cycle: a -> b -> a")``.
- A missing include raises ``PromptNotFoundError`` naming the includer; a dynamic include,
  an absolute, drive-letter or escaping include name, and a Jinja syntax error raise
  ``PromptFormatError``.

The reader is a plain dict lookup, so no files are involved.
"""

import hashlib
from collections.abc import Mapping

import pytest

from base_harness.errors import PromptFormatError, PromptNotFoundError
from base_harness.prompts import (
    TemplateSourceReader,
    collect_template_sources,
    compute_fingerprint,
)

ROOT_SOURCE = (
    "---\nname: root\ndescription: Root.\n---\n"
    '{% include "./fragments/middle.md.j2" %}{% include "fragments/leaf.md.j2" %}'
)
TREE = {
    "root.md.j2": ROOT_SOURCE,
    "fragments/middle.md.j2": '{% include "fragments/leaf.md.j2" %} middle',
    "fragments/leaf.md.j2": "leaf",
}


def reader_for(sources: Mapping[str, str]) -> TemplateSourceReader:
    return sources.get


def test_the_snapshot_holds_every_canonical_name_of_the_tree() -> None:
    assert dict(collect_template_sources("./root.md.j2", reader_for(TREE))) == TREE


def test_the_fingerprint_frames_sorted_canonical_names_and_full_sources() -> None:
    expected = hashlib.sha256()
    for name in sorted(TREE):
        expected.update(name.encode() + b"\0" + TREE[name].encode() + b"\0")

    assert compute_fingerprint("root.md.j2", reader_for(TREE)) == expected.hexdigest()


@pytest.mark.parametrize(
    "changed_name", ["root.md.j2", "fragments/middle.md.j2", "fragments/leaf.md.j2"]
)
def test_a_change_anywhere_in_the_tree_changes_the_fingerprint(changed_name: str) -> None:
    changed_tree = {**TREE, changed_name: TREE[changed_name] + " "}

    original = compute_fingerprint("root.md.j2", reader_for(TREE))

    assert compute_fingerprint("root.md.j2", reader_for(changed_tree)) != original


@pytest.mark.parametrize(
    ("sources", "message"),
    [
        (
            {"a.md.j2": '{% include "b.md.j2" %}', "b.md.j2": '{% include "a.md.j2" %}'},
            "include cycle: a.md.j2 -> b.md.j2 -> a.md.j2",
        ),
        ({"a.md.j2": '{% include "a.md.j2" %}'}, "include cycle: a.md.j2 -> a.md.j2"),
    ],
    ids=["two-templates", "self-include"],
)
def test_an_include_cycle_raises_a_format_error_naming_the_cycle(
    sources: Mapping[str, str], message: str
) -> None:
    with pytest.raises(PromptFormatError) as raised:
        compute_fingerprint("a.md.j2", reader_for(sources))

    assert raised.value.message == message


def test_a_missing_include_raises_not_found_naming_the_includer() -> None:
    with pytest.raises(PromptNotFoundError) as raised:
        compute_fingerprint("a.md.j2", reader_for({"a.md.j2": '{% include "gone.md.j2" %}'}))

    assert raised.value.details["included_by"] == "a.md.j2"


@pytest.mark.parametrize(
    "source",
    [
        "{% include fragment_name %}",
        '{% include "/etc/a.md.j2" %}',
        '{% include "C:/a.md.j2" %}',
        '{% include "../a.md.j2" %}',
        "{% if %}",
    ],
    ids=["dynamic-include", "absolute", "drive", "escape", "syntax-error"],
)
def test_untraceable_templates_raise_a_format_error(source: str) -> None:
    with pytest.raises(PromptFormatError):
        compute_fingerprint("a.md.j2", reader_for({"a.md.j2": source}))
