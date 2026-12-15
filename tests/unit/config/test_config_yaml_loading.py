"""Unit tests for the strict YAML loader: ``base_harness.config.parse_yaml_mapping_text``.

Contract under test
-------------------
- Unambiguous plain scalars resolve as in PyYAML's ``SafeLoader``; quoted and ``!!str``
  scalars stay strings. A leading byte order mark and CRLF work.
- A plain scalar that YAML 1.1 and 1.2 read differently raises with its line, column and
  a hint to quote it: one case per family (boolean word, leading zero, binary, underscores,
  sexagesimal).
- Each loader rule rejects with ``ConfigurationParseError``, the 1-based line and
  column and a hint: a repeated key (also in ``details["key"]``), an anchor, an alias,
  a date (the hint says to quote it), a merge key, an explicit ``!!set``, a Python tag
  and a local tag. Invalid YAML syntax reports its position the same way.
- A root that is not a mapping (empty, a list, a scalar) raises.
- JSON-incompatible data raises with the field path: a non-string key at the root or
  nested, and an infinite number.
"""

import pytest

from base_harness.config import parse_yaml_mapping_text
from base_harness.errors import ConfigurationParseError


def parse(text: str) -> dict[str, object]:
    """Parse mapping-rooted YAML text with a fixed source description."""
    return parse_yaml_mapping_text(text, source_description="settings.yaml")


def parse_error(text: str) -> ConfigurationParseError:
    """Parse ``text`` and return the expected ``ConfigurationParseError``."""
    with pytest.raises(ConfigurationParseError) as caught:
        parse(text)
    return caught.value


# ---- Plain scalars ----


def test_unambiguous_scalars_resolve_and_quoted_scalars_stay_strings() -> None:
    text = (
        "\ufeffflag: true\r\ncount: 15\r\nratio: 0.5\r\nnothing: null\r\n"
        "quoted: 'off'\r\nzero_padded: \"017\"\r\ntagged: !!str yes\r\n"
    )

    assert parse(text) == {
        "flag": True,
        "count": 15,
        "ratio": 0.5,
        "nothing": None,
        "quoted": "off",
        "zero_padded": "017",
        "tagged": "yes",
    }


@pytest.mark.parametrize(
    ("value", "description"),
    [
        ("off", "a YAML 1.1 boolean word"),
        ("017", "a number with a leading zero"),
        ("0b101", "a binary or signed hexadecimal number"),
        ("1_000.5", "a number with underscores"),
        ("10:30", "a sexagesimal number"),
    ],
)
def test_plain_scalars_read_differently_by_yaml_versions_are_rejected(
    value: str, description: str
) -> None:
    error = parse_error(f"name: a\nvalue: {value}\n")

    assert error.message == (
        f"Invalid YAML in settings.yaml at line 2, column 8: this plain value is "
        f"{description}, which YAML 1.1 and YAML 1.2 read differently."
    )
    assert error.hint is not None
    assert "Quote it" in error.hint


# ---- Loader rules ----


@pytest.mark.parametrize(
    ("text", "problem", "line", "column"),
    [
        ("name: a\nmodel: b\nname: c\n", "duplicate key 'name' (first defined at line 1)", 3, 1),
        ("base: &base 1\n", "anchors and aliases are not supported", 1, 7),
        ("copy: *base\n", "anchors and aliases are not supported", 1, 7),
        ("day: 2024-01-01\n", "unsupported YAML type 'timestamp'", 1, 6),
        ("<<: {a: 1}\n", "unsupported YAML type 'merge'", 1, 1),
        ("items: !!set {a}\n", "unsupported YAML type 'set'", 1, 8),
        (
            "run: !!python/object:os.system {}\n",
            "unsupported YAML type 'python/object:os.system'",
            1,
            6,
        ),
        ("value: !local 1\n", "unsupported YAML type '!local'", 1, 8),
        ("name: [unclosed\n", "expected ',' or ']', but got '<stream end>'", 2, 1),
    ],
)
def test_rule_violations_report_problem_line_and_column(
    text: str, problem: str, line: int, column: int
) -> None:
    error = parse_error(text)

    assert (
        error.message
        == f"Invalid YAML in settings.yaml at line {line}, column {column}: {problem}."
    )
    assert (error.details["line"], error.details["column"]) == (line, column)
    assert error.hint is not None


def test_repeated_key_is_named_in_details() -> None:
    assert parse_error("name: a\nname: b\n").details["key"] == "name"


def test_date_hint_says_to_quote() -> None:
    hint = parse_error("day: 2024-01-01\n").hint

    assert hint is not None
    assert "Quote dates and times" in hint


# ---- Root kind ----


@pytest.mark.parametrize(
    ("text", "root_kind"),
    [
        ("", "empty"),
        ("# only a comment\n", "empty"),
        ("- a\n", "a value of type list"),
        ("3\n", "a value of type int"),
    ],
)
def test_root_must_be_a_mapping(text: str, root_kind: str) -> None:
    error = parse_error(text)

    assert error.message == (
        f"settings.yaml must hold a mapping at the top level, but it is {root_kind}."
    )


# ---- JSON compatibility ----


@pytest.mark.parametrize(
    ("text", "field_path", "description"),
    [
        ("1: a\n", "<root>", "a key of type int (keys must be strings)"),
        (
            "model:\n  limits: [{true: 1}]\n",
            "model.limits[0]",
            "a key of type bool (keys must be strings)",
        ),
        ("ratio: .inf\n", "ratio", "an infinite or NaN number"),
    ],
)
def test_json_incompatible_data_is_rejected_with_its_path(
    text: str, field_path: str, description: str
) -> None:
    error = parse_error(text)

    assert error.message == (
        f"Configuration in settings.yaml is not JSON-compatible data: "
        f"{field_path} holds {description}."
    )
    assert error.details["field_path"] == field_path
    assert error.hint is not None
    assert "quote" in error.hint
