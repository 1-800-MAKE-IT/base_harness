"""Unit tests for ``FrontmatterStrippingLoader`` and ``render_template_sources``.

Contract under test
-------------------
- The loader hands Jinja each body from the snapshot without its frontmatter; ``./`` in
  an include resolves to the canonical snapshot name.
- A name missing from the snapshot, or one that cannot be canonicalised, raises
  ``TemplateNotFound``.
- ``render_template_sources`` pins ``trim_blocks``, ``lstrip_blocks`` and
  ``keep_trailing_newline``, and turns every Jinja error into ``PromptRenderError``.

Snapshots are plain dicts, so no files are involved.
"""

import jinja2
import pytest

from base_harness.errors import PromptRenderError
from base_harness.prompts import FrontmatterStrippingLoader, render_template_sources

FRONTMATTER = "---\nname: note\ndescription: A note.\n---\n"


def test_the_loader_strips_frontmatter_and_resolves_canonical_includes() -> None:
    sources = {
        "note.md.j2": FRONTMATTER + '{% include "./fragments/leaf.md.j2" %}',
        "fragments/leaf.md.j2": FRONTMATTER + "leaf",
    }
    environment = jinja2.Environment(loader=FrontmatterStrippingLoader(sources))

    assert environment.get_template("note.md.j2").render() == "leaf"


@pytest.mark.parametrize("template_name", ["absent.md.j2", "C:/note.md.j2"])
def test_missing_or_invalid_names_raise_template_not_found(template_name: str) -> None:
    loader = FrontmatterStrippingLoader({"note.md.j2": "body"})

    with pytest.raises(jinja2.TemplateNotFound):
        loader.get_source(jinja2.Environment(), template_name)


def test_rendering_trims_block_lines_and_keeps_the_trailing_newline() -> None:
    sources = {"list.md.j2": "  {% for item in items %}\n- {{ item }}\n  {% endfor %}\nend\n"}

    rendered = render_template_sources(sources, "list.md.j2", {"items": ["a", "b"]})

    assert rendered == "- a\n- b\nend\n"


def test_a_jinja_error_becomes_a_render_error() -> None:
    with pytest.raises(PromptRenderError) as raised:
        render_template_sources({"note.md.j2": "{{ missing }}"}, "note.md.j2", {})

    assert raised.value.details["jinja_error"] == "UndefinedError"
