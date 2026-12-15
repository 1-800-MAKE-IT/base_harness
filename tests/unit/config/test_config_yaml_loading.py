"""Unit tests for ``base_harness.config.yaml_loading`` (files and in-memory text).

Contract under test
-------------------
- ``load_yaml_mapping`` reads UTF-8 files, tolerating a byte order mark and CRLF line
  endings; an empty or comment-only file gives ``{}``.
- A missing file raises ``ConfigurationFileNotFoundError``; an unreadable path (a
  directory) raises plain ``ConfigurationError``; non-UTF-8 bytes raise
  ``ConfigurationParseError``.
- Invalid YAML raises ``ConfigurationParseError`` with a readable message and 1-based
  ``line``/``column`` details when PyYAML reports a position.
- A wrong root kind raises ``ConfigurationParseError`` naming the actual kind; falsy
  roots (``[]``, ``{}``, ``0``, ``false``, ``""``) are wrong roots too, never "empty".
- ``parse_yaml_mapping_text`` and ``parse_yaml_sequence_text`` follow the same rules.

Packaged resources are covered in ``test_config_packaged_loading.py`` and the strict
loader rules in ``test_config_yaml_strict_rules.py``.
"""

from pathlib import Path

import pytest

from base_harness.config import (
    load_yaml_mapping,
    parse_yaml_mapping_text,
    parse_yaml_sequence_text,
)
from base_harness.errors import (
    ConfigurationError,
    ConfigurationFileNotFoundError,
    ConfigurationParseError,
)

# ---- Files ----


def test_loads_mapping_from_file(tmp_path: Path) -> None:
    path = tmp_path / "settings.yaml"
    path.write_text("name: analyst\nmodel:\n  effort: high\n", encoding="utf-8")

    assert load_yaml_mapping(path) == {"name": "analyst", "model": {"effort": "high"}}


def test_byte_order_mark_and_crlf_are_tolerated(tmp_path: Path) -> None:
    path = tmp_path / "windows.yaml"
    path.write_bytes("name: analyst\r\ntools:\r\n  - calculator\r\n".encode("utf-8-sig"))

    assert path.read_bytes().startswith(b"\xef\xbb\xbf")
    assert load_yaml_mapping(path) == {"name": "analyst", "tools": ["calculator"]}


@pytest.mark.parametrize("content", ["", "# only a comment\n", "\n\n"])
def test_empty_file_gives_empty_mapping(tmp_path: Path, content: str) -> None:
    path = tmp_path / "empty.yaml"
    path.write_text(content, encoding="utf-8")

    assert load_yaml_mapping(path) == {}


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    path = tmp_path / "absent.yaml"

    with pytest.raises(ConfigurationFileNotFoundError) as caught:
        load_yaml_mapping(path)

    assert str(path) in caught.value.message
    assert caught.value.details["source"] == str(path)


def test_directory_raises_plain_configuration_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigurationError) as caught:
        load_yaml_mapping(tmp_path)

    assert type(caught.value) is ConfigurationError
    assert caught.value.hint is not None
    assert "directory" in caught.value.hint


def test_non_utf8_file_raises_parse_error(tmp_path: Path) -> None:
    path = tmp_path / "latin1.yaml"
    path.write_bytes(b"name: caf\xe9\n")

    with pytest.raises(ConfigurationParseError, match="not valid UTF-8"):
        load_yaml_mapping(path)


# ---- Syntax errors ----


def test_invalid_yaml_reports_line_and_column(tmp_path: Path) -> None:
    path = tmp_path / "broken.yaml"
    path.write_text("name: analyst\n tools: [calculator\n", encoding="utf-8")

    with pytest.raises(ConfigurationParseError) as caught:
        load_yaml_mapping(path)

    assert caught.value.details["line"] == 2
    assert caught.value.details["column"] == 7
    assert caught.value.message == (
        f"Invalid YAML in {path} at line 2, column 7: mapping values are not allowed here."
    )


def test_unmarked_yaml_error_still_becomes_parse_error() -> None:
    # A control character is rejected by PyYAML's reader, which reports no line/column.
    with pytest.raises(ConfigurationParseError) as caught:
        parse_yaml_mapping_text("name: \x07\n", source_description="frontmatter of x.md")

    assert "frontmatter of x.md" in caught.value.message
    assert "line" not in caught.value.details


# ---- Text parsers ----


def test_mapping_text_tolerates_byte_order_mark() -> None:
    text = "\N{BYTE ORDER MARK}name: analyst\n"

    assert parse_yaml_mapping_text(text, source_description="text") == {"name": "analyst"}


@pytest.mark.parametrize(
    ("text", "actual_kind"),
    [
        ("- a\n- b\n", "list"),
        ("just text\n", "str"),
        ("42\n", "int"),
        ("[]\n", "list"),
        ("0\n", "int"),
        ("false\n", "bool"),
        ("''\n", "str"),
    ],
)
def test_mapping_text_rejects_other_roots(text: str, actual_kind: str) -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse_yaml_mapping_text(text, source_description="settings text")

    assert caught.value.details["root_type"] == actual_kind
    assert f"its root is a {actual_kind}" in caught.value.message
    assert caught.value.hint == "Make the top level of the document a mapping (key: value pairs)."


def test_sequence_text_parses_lists() -> None:
    text = "- question: one\n- question: two\n"

    assert parse_yaml_sequence_text(text, source_description="dataset") == [
        {"question": "one"},
        {"question": "two"},
    ]


def test_empty_sequence_text_gives_empty_list() -> None:
    assert parse_yaml_sequence_text("", source_description="dataset") == []


@pytest.mark.parametrize(
    ("text", "actual_kind"),
    [
        ("key: value\n", "dict"),
        ("{}\n", "dict"),
        ("0\n", "int"),
        ("false\n", "bool"),
        ("''\n", "str"),
    ],
)
def test_sequence_text_rejects_other_roots(text: str, actual_kind: str) -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse_yaml_sequence_text(text, source_description="dataset")

    assert caught.value.details["root_type"] == actual_kind


def test_sequence_text_reports_syntax_errors() -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse_yaml_sequence_text("- [unclosed\n", source_description="dataset")

    assert "Invalid YAML in dataset" in caught.value.message
