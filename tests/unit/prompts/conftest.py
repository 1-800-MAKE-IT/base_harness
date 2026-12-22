"""Fixtures for the ``base_harness.prompts`` unit tests: template trees written to disk.

Contract
--------
- ``write_tree``: a function ``(directory, files) -> directory`` that writes each
  ``{relative "/"-separated path: text}`` entry under ``directory`` (creating folders)
  as UTF-8 **bytes**, so the line endings are exactly the ones in the text on every
  platform (``Path.write_text`` would turn LF into CRLF on Windows). It returns
  ``directory`` for chaining.

Test modules declare the callable type locally (conftest names cannot be imported).
Everything is written under ``tmp_path``; nothing touches git or the network.
"""

from collections.abc import Callable, Mapping
from pathlib import Path

import pytest

type TreeWriter = Callable[[Path, Mapping[str, str]], Path]


def _write_tree(directory: Path, files: Mapping[str, str]) -> Path:
    for relative_path, text in files.items():
        file_path = directory.joinpath(*relative_path.split("/"))
        file_path.parent.mkdir(parents=True, exist_ok=True)
        file_path.write_bytes(text.encode("utf-8"))

    return directory


@pytest.fixture
def write_tree() -> TreeWriter:
    return _write_tree
