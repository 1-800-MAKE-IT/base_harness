"""Unit tests for YAML 1.2 core schema numbers in the strict loader (``yaml_loading``).

Contract under test
-------------------
- Ints are decimal ``[-+]?[0-9]+`` (a leading zero stays decimal: ``017`` is 17, not the
  YAML 1.1 octal 15), ``0o[0-7]+`` (octal) or ``0x[0-9a-fA-F]+`` (hexadecimal), and
  come back as ``int`` (never ``float``, although ``5`` also matches the float pattern).
- Floats are ``[-+]?(.digits | digits[.digits])`` with an optional exponent, plus
  ``.inf``/``+.inf``/``-.inf`` and ``.nan`` in lower, title and upper case.
- YAML 1.1 number forms stay strings: sexagesimal (``1:20`` is not 80), underscore
  separators (``1_000`` is not 1000), binary ``0b101``, upper-case or signed radix
  prefixes, bare ``inf``/``nan`` and incomplete exponents.
- The same holds end to end: a ``str`` settings field accepts ``1:20`` and an ``int``
  field reads ``017`` as 17.
- Explicit ``!!int``/``!!float``/``!!bool``/``!!null`` tags accept only text that matches
  the same patterns; anything else raises ``ConfigurationParseError`` with the line and
  column, and the message never echoes the value.
"""

import math

import pytest

from base_harness.config import HarnessSettings, parse_settings_text, parse_yaml_mapping_text
from base_harness.errors import ConfigurationParseError


def parse_value(text: str) -> object:
    """Parse ``value: <text>`` and return the value."""
    return parse_yaml_mapping_text(f"value: {text}\n", source_description="numbers.yaml")["value"]


# ---- Hazards: YAML 1.1 number forms ----


def test_leading_zero_is_decimal_not_octal() -> None:
    assert parse_value("017") == 17
    assert parse_value("-017") == -17


@pytest.mark.parametrize(
    "text",
    [
        "1:20",  # sexagesimal int (YAML 1.1: 80)
        "1:20.5",  # sexagesimal float (YAML 1.1: 80.5)
        "1_000",  # underscore separators (YAML 1.1: 1000)
        "1_000.5",
        "0b101",  # binary (YAML 1.1: 5)
        "0X1F",  # radix prefixes are lower case only
        "0O17",
        "-0x1F",  # radix forms take no sign
        "+0o17",
        "0o8",  # not an octal digit
        "0xG",
        "inf",  # infinity and not-a-number need the leading dot
        "nan",
        "-.nan",
        "1e",  # incomplete exponent
        "1.2.3",
    ],
)
def test_yaml_one_one_number_forms_stay_strings(text: str) -> None:
    assert parse_value(text) == text


# ---- Legal ints ----


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("0", 0),
        ("42", 42),
        ("-5", -5),
        ("+5", 5),
        ("007", 7),
        ("0o17", 15),
        ("0o0", 0),
        ("0x1F", 31),
        ("0xff", 255),
    ],
)
def test_core_schema_ints(text: str, expected: int) -> None:
    value = parse_value(text)

    assert type(value) is int
    assert value == expected


# ---- Legal floats ----


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1.5", 1.5),
        (".5", 0.5),
        ("-.5", -0.5),
        ("+1.5", 1.5),
        ("1.", 1.0),
        ("1e3", 1000.0),
        ("1E3", 1000.0),
        ("6.8e+5", 680000.0),
        ("-2.5e-3", -0.0025),
        (".inf", math.inf),
        (".Inf", math.inf),
        ("+.INF", math.inf),
        ("-.inf", -math.inf),
        ("-.Inf", -math.inf),
    ],
)
def test_core_schema_floats(text: str, expected: float) -> None:
    value = parse_value(text)

    assert type(value) is float
    assert value == expected


@pytest.mark.parametrize("text", [".nan", ".NaN", ".NAN"])
def test_core_schema_not_a_number(text: str) -> None:
    value = parse_value(text)

    assert isinstance(value, float)
    assert math.isnan(value)


# ---- End to end through settings validation ----


class ScheduleSettings(HarnessSettings):
    start_time: str
    retry_count: int


def test_settings_read_sexagesimal_as_text_and_leading_zero_as_decimal() -> None:
    settings = parse_settings_text(
        "start_time: 1:20\nretry_count: 017\n",
        ScheduleSettings,
        source_description="schedule.yaml",
    )

    assert settings.start_time == "1:20"
    assert settings.retry_count == 17


# ---- Explicit tags ----


@pytest.mark.parametrize(
    ("text", "expected"),
    [("!!int 017", 17), ("!!int '0x1F'", 31), ("!!float 5", 5.0), ("!!bool True", True)],
)
def test_explicit_tags_accept_matching_text(text: str, expected: object) -> None:
    value = parse_value(text)

    assert type(value) is type(expected)
    assert value == expected


@pytest.mark.parametrize(
    ("tag_name", "value_text"),
    [
        ("int", "0b101"),
        ("int", "1_000"),
        ("int", "1.5"),
        ("float", "1:20"),
        ("bool", "yes"),
        ("null", "none"),
        ("int", "[101]"),
    ],
)
def test_explicit_tags_reject_other_text(tag_name: str, value_text: str) -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse_value(f"!!{tag_name} {value_text}")

    error = caught.value
    assert f"not a YAML 1.2 core {tag_name}" in error.message
    assert (error.details["line"], error.details["column"]) == (1, 8)
    assert value_text not in error.message
