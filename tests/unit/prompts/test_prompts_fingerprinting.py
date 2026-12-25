"""Unit tests for ``template_fingerprint``.

Contract under test
-------------------
- The fingerprint covers the template and every template it includes, transitively:
  changing a fragment included through another fragment (two levels deep) changes it.
- The same tree written with Windows (CRLF) and with Unix (LF) line endings gives the
  same fingerprint: the text-mode ``FileSystemLoader`` already normalises line endings,
  so this pins that behaviour.
- An include whose name is a variable raises ``PromptRenderError``.

Real template files under ``tmp_path``, read through Jinja's ``FileSystemLoader`` as
the library and the versioning tools do; no git.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import jinja2
import pytest

from base_harness.errors import PromptRenderError
from base_harness.prompts import template_fingerprint

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]

ROOT_TEMPLATE = "greeting.md.j2"
SIGNATURE = "fragments/signature.md.j2"
GREETING_FILES = {
    ROOT_TEMPLATE: 'Hello.\n{% include "fragments/sign_off.md.j2" %}\n',
    "fragments/sign_off.md.j2": 'Goodbye.\n{% include "fragments/signature.md.j2" %}\n',
    SIGNATURE: "The team.\nSee you.\n",
}


def fingerprint_of(directory: Path) -> str:
    environment = jinja2.Environment(loader=jinja2.FileSystemLoader(directory))
    return template_fingerprint(environment, ROOT_TEMPLATE)


def test_changing_a_fragment_two_levels_deep_changes_the_fingerprint(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    prompts = write_tree(tmp_path / "prompts", GREETING_FILES)
    original = fingerprint_of(prompts)

    write_tree(prompts, {SIGNATURE: "The other team.\n"})

    assert fingerprint_of(prompts) != original


def test_windows_and_unix_line_endings_give_the_same_fingerprint(
    tmp_path: Path, write_tree: TreeWriter
) -> None:
    windows_line_ending_files = {
        name: text.replace("\n", "\r\n") for name, text in GREETING_FILES.items()
    }

    unix_line_ending_prompts = write_tree(tmp_path / "unix", GREETING_FILES)
    windows_line_ending_prompts = write_tree(tmp_path / "windows", windows_line_ending_files)

    assert fingerprint_of(windows_line_ending_prompts) == fingerprint_of(unix_line_ending_prompts)


def test_a_dynamic_include_cannot_be_versioned(tmp_path: Path, write_tree: TreeWriter) -> None:
    prompts = write_tree(tmp_path / "prompts", {ROOT_TEMPLATE: "{% include fragment_name %}"})

    with pytest.raises(PromptRenderError, match="Dynamic includes cannot be versioned"):
        fingerprint_of(prompts)
