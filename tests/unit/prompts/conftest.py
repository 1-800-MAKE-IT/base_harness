"""Fixtures for the ``base_harness.prompts`` unit tests: template trees written to disk.

Contract
--------
- ``write_tree``: a function ``(directory, files) -> directory`` that writes each
  ``{relative "/"-separated path: text}`` entry under ``directory`` (creating folders)
  as UTF-8 **bytes**, so the line endings are exactly the ones in the text on every
  platform (``Path.write_text`` would turn LF into CRLF on Windows). It returns
  ``directory`` for chaining.
- ``greeting_prompts``: ``tmp_path / "prompts"`` holding a small prompt tree: the root
  prompt ``greeting`` (frontmatter, one declared input ``user_name``) that includes
  ``fragments/sign_off.md.j2``. For ``user_name="Ada"`` it renders two lines,
  ``Hello Ada.`` and ``Goodbye.``, each ending in a newline.

Everything is written under ``tmp_path``; nothing touches git or the network.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]

GREETING_FILES: Mapping[str, str] = {
    "greeting.md.j2": (
        "---\n"
        "name: greeting\n"
        "description: Greets a named user.\n"
        "inputs: [user_name]\n"
        "---\n"
        "Hello {{ user_name }}.\n"
        '{% include "fragments/sign_off.md.j2" %}'
    ),
    "fragments/sign_off.md.j2": "Goodbye.\n",
}


def _write_tree(directory: Path, files: Mapping[str, str]) -> Path:
    for relative_path, text in files.items():
        file_path = directory.joinpath(*relative_path.split("/"))
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(text.encode("utf-8"))

    return directory


@pytest.fixture
def write_tree() -> TreeWriter:
    return _write_tree


@pytest.fixture
def greeting_prompts(tmp_path: Path) -> Path:
    return _write_tree(tmp_path / "prompts", GREETING_FILES)
