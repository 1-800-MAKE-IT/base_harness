"""Unit tests for ``preview_text`` and ``preview_mapping``.

Contract under test
-------------------
- ``preview_text`` collapses whitespace runs (newlines and tabs included) into single
  spaces and strips the ends; text within the limit is returned whole.
- Longer text is cut to ``limit - 1`` characters, trailing whitespace dropped, plus
  ``"…"``, so a preview never exceeds the limit.
- A limit below 1 raises ``ConfigurationError``.
- ``preview_mapping`` gives single-line JSON with sorted keys, non-ASCII kept, nested
  mappings (``ImmutableMapping`` included) as objects and other non-JSON values as
  ``str()``, then shortens it like ``preview_text``.
"""

from pathlib import Path

import pytest

from base_harness.errors import ConfigurationError
from base_harness.observability import preview_mapping, preview_text
from base_harness.types import ImmutableMapping

# ---- Text ----


def test_whitespace_runs_collapse_and_ends_are_stripped() -> None:
    assert preview_text("  first \n\t second\r\n third  ", 100) == "first second third"


@pytest.mark.parametrize(
    ("text", "limit", "expected"),
    [
        ("abcde", 5, "abcde"),
        ("abcdefghij", 5, "abcd…"),
        ("abc defgh", 5, "abc…"),
        ("abcdef", 1, "…"),
    ],
)
def test_long_text_is_cut_with_an_ellipsis_within_the_limit(
    text: str, limit: int, expected: str
) -> None:
    preview = preview_text(text, limit)

    assert preview == expected
    assert len(preview) <= limit


def test_limit_below_one_raises_configuration_error() -> None:
    with pytest.raises(ConfigurationError, match="at least 1"):
        preview_text("text", 0)


# ---- Mappings ----


def test_mapping_is_sorted_single_line_json() -> None:
    mapping = {
        "query": "SELECT  region\nFROM sales",
        "nested": ImmutableMapping({"name": "Zürich"}),
        "path": Path("data"),
        "limit": 10,
    }

    # JSON escapes the newline inside the value; the space run still collapses.
    assert preview_mapping(mapping, 200) == (
        '{"limit": 10, "nested": {"name": "Zürich"}, "path": "data", '
        '"query": "SELECT region\\nFROM sales"}'
    )


def test_long_mapping_is_shortened() -> None:
    assert preview_mapping({"query": "SELECT 1"}, 8) == '{"query…'
