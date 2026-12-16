"""Unit tests for ``PromptLibrary`` and ``default_prompt_directory``.

Contract under test
-------------------
- ``render`` returns the text, the fingerprint of the root's directory tree and the
  version recorded in that directory's manifest (label ``name@vN#...``); an edited
  template renders ``+dirty``.
- The Jinja environment trims blocks, strips block indentation and keeps the trailing
  newline.
- Variable rules: a missing declared input and an undeclared variable raise
  ``PromptRenderError``; ``optional_variables`` admits extra variables, and an optional
  variable the template uses but the caller omits fails under ``StrictUndefined``.
- The first directory holding a root prompt wins, and includes resolve inside the root's
  own directory only (an include found only in another directory is not found, and the
  error names the directory).
- Unknown or malformed names raise ``PromptNotFoundError`` listing the available names;
  ``list_prompts`` is sorted with the first directory winning; an empty directory list
  or a missing directory fails at construction.
- ``default_prompt_directory`` is the packaged ``prompt_templates`` folder.

Real template files under ``tmp_path``; no git.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.errors import PromptNotFoundError, PromptRenderError
from base_harness.prompts import (
    PromptLibrary,
    compute_fingerprint,
    default_prompt_directory,
    read_directory_template,
    record_working_tree,
)

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]


def root_prompt(name: str, body: str, inputs: str = "[]") -> str:
    return f"---\nname: {name}\ndescription: Test prompt.\ninputs: {inputs}\n---\n{body}"


def test_render_returns_text_fingerprint_and_recorded_version(greeting_prompts: Path) -> None:
    record_working_tree(greeting_prompts)
    expected_fingerprint = compute_fingerprint(
        "greeting.md.j2", lambda name: read_directory_template(greeting_prompts, name)
    )

    rendered = PromptLibrary([greeting_prompts]).render("greeting", {"user_name": "Ada"})

    assert rendered.text == "Hello Ada.\nGoodbye.\n"
    assert rendered.fingerprint == expected_fingerprint
    assert rendered.version_label == f"greeting@v1#{expected_fingerprint[:12]}"


def test_an_edited_template_renders_dirty(greeting_prompts: Path, write_tree: TreeWriter) -> None:
    record_working_tree(greeting_prompts)
    write_tree(greeting_prompts, {"fragments/sign_off.md.j2": "Farewell.\n"})

    rendered = PromptLibrary([greeting_prompts]).render("greeting", {"user_name": "Ada"})

    assert (rendered.version, rendered.is_dirty) == (1, True)
    assert rendered.version_label.endswith("+dirty")


def test_the_environment_trims_blocks_and_keeps_the_trailing_newline(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    body = "  {% for item in items %}\n- {{ item }}\n  {% endfor %}\nend\n"
    prompts = write_tree(tmp_path, {"listing.md.j2": root_prompt("listing", body, "[items]")})

    rendered = PromptLibrary([prompts]).render("listing", {"items": ["a", "b"]})

    assert rendered.text == "- a\n- b\nend\n"


@pytest.mark.parametrize(
    ("variables", "optional_variables"),
    [({}, frozenset()), ({"user_name": "Ada", "mood": "calm"}, frozenset())],
    ids=["missing-declared-input", "undeclared-variable"],
)
def test_render_variables_must_match_the_declared_inputs(
    greeting_prompts: Path, variables: dict[str, object], optional_variables: frozenset[str]
) -> None:
    with pytest.raises(PromptRenderError):
        PromptLibrary([greeting_prompts]).render(
            "greeting", variables, optional_variables=optional_variables
        )


def test_optional_variables_are_admitted_and_strict_undefined_catches_omissions(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    prompts = write_tree(tmp_path, {"note.md.j2": root_prompt("note", "Note: {{ extra }}")})
    library = PromptLibrary([prompts])

    supplied = library.render("note", {"extra": "x"}, optional_variables=frozenset({"extra"}))
    assert supplied.text == "Note: x"

    with pytest.raises(PromptRenderError) as raised:
        library.render("note", {}, optional_variables=frozenset({"extra"}))
    assert "'extra' is undefined" in raised.value.message


def test_first_directory_wins_and_includes_stay_in_the_root_directory(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    include = '{% include "fragments/sign_off.md.j2" %}'
    application = write_tree(
        tmp_path / "application",
        {"greeting.md.j2": root_prompt("greeting", include), "fragments/sign_off.md.j2": "app"},
    )
    library = write_tree(
        tmp_path / "library",
        {
            "greeting.md.j2": root_prompt("greeting", "library greeting"),
            "farewell.md.j2": root_prompt("farewell", include),
        },
    )
    prompts = PromptLibrary([application, library])

    assert prompts.render("greeting", {}).text == "app"

    with pytest.raises(PromptNotFoundError) as raised:
        prompts.render("farewell", {})
    assert raised.value.details["prompts_directory"] == str(library)


@pytest.mark.parametrize("name", ["missing", "../greeting"])
def test_unknown_names_raise_not_found_listing_available_prompts(
    greeting_prompts: Path, name: str
) -> None:
    with pytest.raises(PromptNotFoundError) as raised:
        PromptLibrary([greeting_prompts]).metadata(name)

    assert "Available prompts: greeting." in raised.value.message


def test_list_prompts_is_sorted_with_the_first_directory_winning(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    first = write_tree(tmp_path / "first", {"zeta.md.j2": root_prompt("zeta", "z")})
    second = write_tree(
        tmp_path / "second",
        {"alpha.md.j2": root_prompt("alpha", "a"), "zeta.md.j2": root_prompt("zeta", "other")},
    )

    listed = PromptLibrary([first, second]).list_prompts()

    assert [metadata.name for metadata in listed] == ["alpha", "zeta"]


@pytest.mark.parametrize("make_directories", [lambda _root: [], lambda root: [root / "absent"]])
def test_construction_fails_fast_without_usable_directories(
    tmp_path: Path, make_directories: Callable[[Path], list[Path]]
) -> None:
    with pytest.raises(PromptNotFoundError):
        PromptLibrary(make_directories(tmp_path))


def test_default_prompt_directory_is_the_packaged_templates_folder() -> None:
    directory = default_prompt_directory()

    assert directory.name == "prompt_templates"
    assert (directory / "__init__.py").is_file()
