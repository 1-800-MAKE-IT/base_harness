"""Unit tests for ``FrontmatterStrippingLoader`` and ``read_directory_template``.

Contract under test
-------------------
- The loader hands Jinja the body without frontmatter, from the first search directory
  that holds the template.
- A missing template, or a name that escapes the directory, raises ``TemplateNotFound``.
- ``uptodate()`` is True until the file's modification time changes.
- ``read_directory_template`` returns the normalised source with the frontmatter kept,
  and ``None`` for an absent file or an escaping name.

Real files under ``tmp_path``; a plain Jinja ``Environment`` drives the loader.
"""

import os
from collections.abc import Callable, Mapping
from pathlib import Path

import jinja2
import pytest

from base_harness.prompts import FrontmatterStrippingLoader, read_directory_template

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]

FRONTMATTER = "---\nname: note\ndescription: A note.\n---\n"


def test_the_first_directory_wins_and_the_frontmatter_is_stripped(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    application = write_tree(tmp_path / "application", {"note.md.j2": FRONTMATTER + "app\n"})
    library = write_tree(tmp_path / "library", {"note.md.j2": FRONTMATTER + "library\n"})
    environment = jinja2.Environment(loader=FrontmatterStrippingLoader([application, library]))

    assert environment.get_template("note.md.j2").render() == "app"


@pytest.mark.parametrize("template_name", ["absent.md.j2", "../outside.md.j2"])
def test_missing_or_escaping_names_raise_template_not_found(
    tmp_path: Path, write_tree: TreeWriter, template_name: str
) -> None:
    write_tree(tmp_path, {"outside.md.j2": "secret"})
    loader = FrontmatterStrippingLoader([tmp_path / "prompts"])

    with pytest.raises(jinja2.TemplateNotFound):
        loader.get_source(jinja2.Environment(), template_name)


def test_uptodate_turns_false_once_the_file_changes(tmp_path: Path, write_tree: TreeWriter) -> None:
    prompts = write_tree(tmp_path, {"note.md.j2": "body"})
    _body, _file_name, uptodate = FrontmatterStrippingLoader([prompts]).get_source(
        jinja2.Environment(), "note.md.j2"
    )
    assert uptodate is not None
    assert uptodate() is True

    modification_time = (prompts / "note.md.j2").stat().st_mtime_ns
    os.utime(prompts / "note.md.j2", ns=(modification_time, modification_time + 1_000_000_000))

    assert uptodate() is False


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
