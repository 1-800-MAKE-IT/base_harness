"""Unit tests for the strict YAML loader: ``base_harness.config.parse_yaml_mapping``.

Contract under test
-------------------
- Unambiguous plain scalars resolve as in PyYAML's ``SafeLoader`` (``1.0e+3``, ``0x1F``
  included); quoted scalars stay strings; a leading byte order mark and CRLF work.
- A plain scalar that YAML 1.1 and 1.2 read differently raises with its line, column and
  a hint to quote it: at least one case per table row (boolean words including ``y`` and
  ``n``, leading zero, binary, ``0o`` octal, underscores, exponents without a dot or
  sign, sexagesimal including ``1:5``).
- Each loader rule rejects with ``ConfigurationParseError``, the 1-based line and
  column and a hint: a repeated key (also in ``details["key"]``), an anchor, an alias,
  a date (the hint says to quote it), a merge key, and explicit tags whether the value
  is quoted or not (``!!int "017"``, ``!!str``, a Python tag, a local tag). Invalid YAML
  syntax reports its position the same way.
- A document nested too deeply for the parser, or holding a plain integer too long to
  build, raises ``ConfigurationParseError`` (never ``RecursionError``/``ValueError``).
- A root that is not a mapping (empty, a list, a scalar) raises; so does JSON-incompatible
  data, with the field path (a non-string key at the root or nested, an infinite number).
"""

import pytest

from base_harness.config import parse_yaml_mapping
from base_harness.errors import ConfigurationParseError


def parse(text: str) -> dict[str, object]:
    """Parse mapping-rooted YAML text with a fixed source description."""
    return parse_yaml_mapping(text, source_description="settings.yaml")


def parse_error(text: str) -> ConfigurationParseError:
    """Parse ``text`` and return the expected ``ConfigurationParseError``."""
    with pytest.raises(ConfigurationParseError) as caught:
        parse(text)
    return caught.value


# ---- Plain scalars ----


def test_unambiguous_scalars_resolve_and_quoted_scalars_stay_strings() -> None:
    text = (
        "\ufeffflag: true\r\ncount: 15\r\nratio: 0.5\r\nnothing: null\r\n"
        "big: 1.0e+3\r\nhexadecimal: 0x1F\r\nquoted: 'off'\r\nzero_padded: \"017\"\r\n"
    )

    assert parse(text) == {
        "flag": True,
        "count": 15,
        "ratio": 0.5,
        "nothing": None,
        "big": 1000.0,
        "hexadecimal": 31,
        "quoted": "off",
        "zero_padded": "017",
    }


@pytest.mark.parametrize(
    ("value", "description"),
    [
        ("off", "a YAML 1.1 boolean word"),
        ("y", "a YAML 1.1 boolean word"),
        ("N", "a YAML 1.1 boolean word"),
        ("017", "a number with a leading zero"),
        ("0b101", "a binary or signed hexadecimal number"),
        ("0o17", "a 0o octal number"),
        ("1_000.5", "a number with underscores"),
        ("1e3", "an exponent number without a dot or an exponent sign"),
        ("1.0e3", "an exponent number without a dot or an exponent sign"),
        ("10:30", "a sexagesimal number"),
        ("1:5", "a sexagesimal number"),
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
        ('count: !!int "017"\n', "explicit tags are not supported", 1, 8),
        ("name: !!str yes\n", "explicit tags are not supported", 1, 7),
        ("run: !!python/object:os.system {}\n", "explicit tags are not supported", 1, 6),
        ("value: !local 1\n", "explicit tags are not supported", 1, 8),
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


@pytest.mark.parametrize(
    ("text", "message"),
    [
        (
            "value: " + "[" * 3000 + "]" * 3000 + "\n",
            "Configuration in settings.yaml is nested too deeply to read.",
        ),
        (
            "value: " + "1" * 5000 + "\n",
            "settings.yaml holds a value that cannot be built, such as a plain integer "
            "with thousands of digits.",
        ),
    ],
)
def test_documents_too_deep_or_too_large_to_build_are_rejected(text: str, message: str) -> None:
    error = parse_error(text)

    assert error.message == message
    assert error.hint is not None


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
