"""Unit tests for ``canonical_template_name`` and ``read_directory_template``.

Contract under test
-------------------
- ``canonical_template_name`` cleans ``./`` and empty segments, and returns ``None`` for
  a name that escapes the directory, holds a backslash, is absolute, holds a drive or
  ``:``, or is empty after cleaning.
- ``read_directory_template`` returns the normalised source with the frontmatter kept,
  and ``None`` for an absent file or a name that is not canonicalisable (so neither a
  ``..`` nor a drive-letter name can read a file outside the directory).

Real files under ``tmp_path``; nothing touches git.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.prompts import canonical_template_name, read_directory_template

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]

FRONTMATTER = "---\nname: note\ndescription: A note.\n---\n"


def test_canonical_names_drop_dot_and_empty_segments() -> None:
    assert canonical_template_name("./fragments//leaf.md.j2") == "fragments/leaf.md.j2"


@pytest.mark.parametrize(
    "template_name",
    ["../outside.md.j2", "fragments\\leaf.md.j2", "/absolute.md.j2", "C:/x.md.j2", "a:b", "./"],
    ids=["escape", "backslash", "absolute", "drive", "colon", "empty"],
)
def test_names_that_cannot_name_a_file_inside_are_rejected(template_name: str) -> None:
    assert canonical_template_name(template_name) is None


def test_read_directory_template_keeps_frontmatter_and_normalises(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    prompts = write_tree(
        tmp_path / "prompts",
        {"note.md.j2": FRONTMATTER.replace("\n", "\r\n") + "body\r\n"},
    )
    write_tree(tmp_path, {"outside.md.j2": "secret"})

    assert read_directory_template(prompts, "note.md.j2") == FRONTMATTER + "body\n"
    assert read_directory_template(prompts, "absent.md.j2") is None
    assert read_directory_template(prompts, "../outside.md.j2") is None
    assert read_directory_template(prompts, (tmp_path / "outside.md.j2").as_posix()) is None
