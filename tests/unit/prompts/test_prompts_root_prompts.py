"""Unit tests for root prompt discovery, root frontmatter rules and directory context.

Contract under test
-------------------
- ``list_root_prompt_names`` keeps only ``*.md.j2`` files directly in the directory,
  sorted and unique (fragments in subfolders and other files are not root prompts).
- ``discover_prompt_directories`` keeps directories named ``prompts`` or
  ``prompt_templates`` that directly contain a ``*.md.j2`` file, sorted.
- ``read_root_prompt_metadata`` raises ``PromptNotFoundError`` for a missing template
  and ``PromptFormatError`` when the frontmatter is missing or names another prompt.
- ``in_prompt_directory`` re-raises a prompt error as the same class, naming the
  directory in the message and details, with the original chained.

Pure: readers are dict lookups.
"""

import pytest

from base_harness.errors import PromptFormatError, PromptNotFoundError
from base_harness.prompts import (
    discover_prompt_directories,
    list_root_prompt_names,
    read_root_prompt_metadata,
)
from base_harness.prompts.root_prompts import in_prompt_directory
from base_harness.types import PromptName


def test_only_template_files_directly_in_the_directory_are_root_prompts() -> None:
    files = ["b.md.j2", "a.md.j2", "fragments/c.md.j2", "notes.md", "prompt_versions.json"]

    assert list_root_prompt_names(files) == ("a", "b")


def test_prompt_directories_are_named_prompts_or_prompt_templates() -> None:
    paths = [
        "graphs/src/harness_graphs/prompts/planner.md.j2",
        "graphs/src/harness_graphs/prompts/fragments/context.md.j2",
        "src/base_harness/prompt_templates/react.md.j2",
        "src/base_harness/prompt_templates/__init__.py",
        "docs/prompts/readme.md",
        "templates/other.md.j2",
        "top.md.j2",
    ]

    assert discover_prompt_directories(paths) == (
        "graphs/src/harness_graphs/prompts",
        "src/base_harness/prompt_templates",
    )


@pytest.mark.parametrize(
    ("source", "error_type"),
    [
        (None, PromptNotFoundError),
        ("No frontmatter.\n", PromptFormatError),
        ("---\nname: other\ndescription: d\n---\nbody", PromptFormatError),
    ],
    ids=["missing-template", "missing-frontmatter", "name-differs-from-stem"],
)
def test_root_prompt_metadata_rules(source: str | None, error_type: type[Exception]) -> None:
    sources = {} if source is None else {"greeting.md.j2": source}

    with pytest.raises(error_type):
        read_root_prompt_metadata(PromptName("greeting"), sources.get)


def test_in_prompt_directory_names_the_directory_and_keeps_the_class() -> None:
    with pytest.raises(PromptFormatError) as raised, in_prompt_directory("app/prompts"):
        raise PromptFormatError("Bad template.", details={"template": "x.md.j2"})

    assert raised.value.message == "Bad template. (prompts directory: app/prompts)"
    assert dict(raised.value.details) == {
        "template": "x.md.j2",
        "prompts_directory": "app/prompts",
    }
    assert isinstance(raised.value.__cause__, PromptFormatError)
