"""Architecture tests: rules every Python file follows (architecture §8 and §9).

Contract under test
-------------------
- Every ``.py`` file in the source and test trees (the ``python_source_texts`` fixture
  of this folder's ``conftest.py``) has at most ``MAXIMUM_LINES`` lines and starts with
  a module docstring of at least ``MINIMUM_DOCSTRING_LINES`` lines: the file's contract.
- No code calls ``model_copy(update=...)``: it skips validation, so changed settings come
  from ``config.updated_settings``. The check reads calls with ``ast``, so docstrings
  that name the banned call do not count.

Each test collects every violation before asserting, so one run lists them all.
"""

import ast

MAXIMUM_LINES = 200
MINIMUM_DOCSTRING_LINES = 8


def test_files_are_short_and_start_with_a_contract_docstring(
    python_source_texts: dict[str, str],
) -> None:
    violations: list[str] = []

    for path, text in python_source_texts.items():
        line_count = len(text.splitlines())
        if line_count > MAXIMUM_LINES:
            violations.append(f"{path}: {line_count} lines (at most {MAXIMUM_LINES})")

        docstring = ast.get_docstring(ast.parse(text), clean=True) or ""
        docstring_lines = len(docstring.splitlines())
        if docstring_lines < MINIMUM_DOCSTRING_LINES:
            violations.append(
                f"{path}: module docstring has {docstring_lines} lines "
                f"(at least {MINIMUM_DOCSTRING_LINES})"
            )

    assert violations == []


def test_no_code_calls_model_copy_with_update(python_source_texts: dict[str, str]) -> None:
    violations = [
        f"{path}:{node.lineno}"
        for path, text in python_source_texts.items()
        for node in ast.walk(ast.parse(text))
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr == "model_copy"
        and any(keyword.arg == "update" for keyword in node.keywords)
    ]

    assert violations == []
