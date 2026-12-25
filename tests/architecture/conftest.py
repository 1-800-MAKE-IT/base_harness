"""Shared fixture for the architecture tests: the text of every Python file in the repository.

Contract
--------
- ``python_source_texts`` (session-scoped fixture) -> ``dict[str, str]``: every ``.py``
  file under the repository's source and test trees (``src``, ``tests``,
  ``graphs/src``, ``graphs/tests``, ``evals/src``, ``evals/tests``) plus the root
  ``conftest.py``, keyed by its POSIX path relative to the repository root (for example
  ``src/base_harness/config/settings_base.py``), in path order. A missing tree fails, so
  a renamed folder cannot escape the rules. ``__pycache__`` holds no ``.py`` files, so
  nothing is filtered.
- The value is plain data (path to text), so the test modules need no import from this
  file: under ``--import-mode=importlib`` a conftest is not importable by name.

This file defines the scanned trees once; the rules themselves live in the
``test_architecture_*.py`` modules.
"""

from pathlib import Path

import pytest

REPOSITORY_ROOT = Path(__file__).resolve().parents[2]
SOURCE_TREES = ("src", "tests", "graphs/src", "graphs/tests", "evals/src", "evals/tests")


@pytest.fixture(scope="session")
def python_source_texts() -> dict[str, str]:
    """Map each repository Python file's relative POSIX path to its UTF-8 text."""
    paths = [REPOSITORY_ROOT / "conftest.py"]

    for tree in SOURCE_TREES:
        tree_path = REPOSITORY_ROOT / tree
        assert tree_path.is_dir(), f"The source tree {tree} does not exist."
        paths.extend(tree_path.rglob("*.py"))

    return {
        path.relative_to(REPOSITORY_ROOT).as_posix(): path.read_text(encoding="utf-8")
        for path in sorted(paths)
    }
