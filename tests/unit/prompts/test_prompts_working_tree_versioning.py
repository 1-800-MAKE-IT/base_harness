"""Unit tests for ``record_working_tree`` and ``check_working_tree`` (files only, no git).

Contract under test
-------------------
- ``record_working_tree`` writes the canonical manifest from the working-tree files and
  returns the plan; recording again without edits changes nothing.
- ``check_working_tree`` lists, sorted, the prompts whose recorded entry is stale: new
  prompts, prompts whose tree changed (an edited include counts), and recorded prompts
  whose template was removed; it writes nothing.
- A malformed root prompt fails before anything is written, naming the directory.

Real files under ``tmp_path``.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

from base_harness.errors import PromptFormatError
from base_harness.prompts import (
    check_working_tree,
    read_manifest,
    record_working_tree,
    serialise_manifest,
)

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]


def test_record_writes_the_canonical_manifest_and_is_idempotent(greeting_prompts: Path) -> None:
    first_plan = record_working_tree(greeting_prompts)
    manifest_text = (greeting_prompts / "prompt_versions.json").read_text(encoding="utf-8")

    assert [(change.name, change.new_version) for change in first_plan.changes] == [("greeting", 1)]
    assert manifest_text == serialise_manifest(first_plan.manifest)
    assert record_working_tree(greeting_prompts).changes == ()


def test_check_lists_new_changed_and_removed_prompts(
    greeting_prompts: Path, write_tree: TreeWriter
) -> None:
    assert check_working_tree(greeting_prompts) == ("greeting",)
    assert not (greeting_prompts / "prompt_versions.json").exists()

    record_working_tree(greeting_prompts)
    assert check_working_tree(greeting_prompts) == ()

    write_tree(greeting_prompts, {"fragments/sign_off.md.j2": "Farewell.\n"})
    assert check_working_tree(greeting_prompts) == ("greeting",)

    record_working_tree(greeting_prompts)
    (greeting_prompts / "greeting.md.j2").unlink()
    assert check_working_tree(greeting_prompts) == ("greeting",)


def test_a_malformed_root_prompt_fails_before_anything_is_written(
    greeting_prompts: Path, write_tree: TreeWriter
) -> None:
    write_tree(greeting_prompts, {"broken.md.j2": "---\nname: other\ndescription: d\n---\n"})

    with pytest.raises(PromptFormatError) as raised:
        record_working_tree(greeting_prompts)

    assert raised.value.details["prompts_directory"] == str(greeting_prompts)
    assert read_manifest(greeting_prompts / "prompt_versions.json").prompts == {}
