"""Regression tests: every layer-0/1 package imports cleanly as the FIRST import.

Contract under test
-------------------
- ``base_harness.errors`` imports only the standard library, so importing it first in a
  fresh interpreter succeeds. ``types`` imports ``errors``, so if ``errors`` ever
  imported any ``types`` module (even the dependency-free ``types.immutable_mapping``),
  ``types/__init__.py`` would run while ``errors`` is half-initialised and fail.
- The same holds when ``types``, ``types.immutable_mapping`` or ``config`` is first.

An import cycle only shows when the right module is imported first. Inside pytest the
modules are already imported in some other order, so each case runs a fresh
interpreter (``sys.executable``, no network, a few seconds in total).
"""

import subprocess
import sys

import pytest

FIRST_IMPORTS = [
    "base_harness.errors",
    "base_harness.types",
    "base_harness.types.immutable_mapping",
    "base_harness.config",
]


@pytest.mark.parametrize("module_name", FIRST_IMPORTS)
def test_module_imports_first_in_a_fresh_interpreter(module_name: str) -> None:
    completed = subprocess.run(
        [sys.executable, "-c", f"import {module_name}"],
        capture_output=True,
        text=True,
        check=False,
        timeout=120,
    )

    assert completed.returncode == 0, completed.stderr
