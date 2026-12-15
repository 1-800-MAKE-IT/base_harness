"""Unit tests for the strict YAML loader rules in ``base_harness.config.yaml_loading``.

Contract under test
-------------------
- Booleans follow the YAML 1.2 core schema: only true/false spellings are booleans;
  ``on``/``off``/``yes``/``no``/``y``/``n`` stay strings, so ``trace_verbosity: off``
  validates as ``TraceVerbosity.OFF`` and a key ``on:`` stays the string ``"on"``.
- Nulls are ``null``/``Null``/``NULL``/``~`` or an empty value; ``None``/``none`` stay
  strings. Dates stay strings and ``<<`` is an ordinary key; explicit JSON-compatible
  tags work. (Numbers: ``test_config_yaml_core_numbers.py``.)
- A repeated key raises ``ConfigurationParseError`` with the key and the 1-based line
  and column of the repeat; the same key in different mappings is fine.
- Anchors and aliases raise ``ConfigurationParseError`` with a ``deep_merge`` hint,
  before any alias is expanded (an alias bomb fails at once).
- ``!!set``, ``!!omap``, ``!!pairs``, ``!!binary``, ``!!timestamp`` and local tags raise
  ``ConfigurationParseError``.
"""

import time

import pytest

from base_harness.config import HarnessSettings, parse_settings_text, parse_yaml_mapping_text
from base_harness.errors import ConfigurationParseError
from base_harness.types import TraceVerbosity


def parse(text: str) -> dict[str, object]:
    """Parse mapping-rooted YAML text with a fixed source description."""
    return parse_yaml_mapping_text(text, source_description="settings.yaml")


# ---- Booleans and other scalars ----


@pytest.mark.parametrize("spelling", ["true", "True", "TRUE", "false", "False", "FALSE"])
def test_core_schema_booleans(spelling: str) -> None:
    assert parse(f"flag: {spelling}\n") == {"flag": spelling.lower() == "true"}


@pytest.mark.parametrize("word", ["on", "off", "yes", "no", "y", "n", "On", "OFF", "Yes", "tRue"])
def test_yaml_one_one_boolean_words_stay_strings(word: str) -> None:
    assert parse(f"value: {word}\n{word}: key\n") == {"value": word, word: "key"}


class TracingSettings(HarnessSettings):
    trace_verbosity: TraceVerbosity = TraceVerbosity.SUMMARY


def test_trace_verbosity_off_validates_as_the_enum_member() -> None:
    settings = parse_settings_text(
        "trace_verbosity: off\n", TracingSettings, source_description="run.yaml"
    )

    assert settings.trace_verbosity is TraceVerbosity.OFF


@pytest.mark.parametrize("spelling", ["", "~", "null", "Null", "NULL"])
def test_core_schema_nulls(spelling: str) -> None:
    assert parse(f"value: {spelling}\n") == {"value": None}


@pytest.mark.parametrize("word", ["nULL", "none", "None", "nil"])
def test_other_null_like_words_stay_strings(word: str) -> None:
    assert parse(f"value: {word}\n") == {"value": word}


def test_other_scalars_are_json_compatible() -> None:
    text = "day: 2024-01-01\ncount: 3\nratio: 0.5\nnothing: null\ntilde: ~\n<<: plain\n"

    assert parse(text) == {
        "day": "2024-01-01",
        "count": 3,
        "ratio": 0.5,
        "nothing": None,
        "tilde": None,
        "<<": "plain",
    }


def test_explicit_json_compatible_tags_work() -> None:
    assert parse("text: !!str 5\nnumber: !!int '7'\nitems: !!seq [a]\n") == {
        "text": "5",
        "number": 7,
        "items": ["a"],
    }


# ---- Duplicate keys ----


def test_duplicate_key_raises_with_key_line_and_column() -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse("model: a\nregion: r\nmodel: b\n")

    assert caught.value.details["key"] == "model"
    assert caught.value.details["line"] == 3
    assert caught.value.details["column"] == 1
    assert "duplicate key 'model' (first defined at line 1)" in caught.value.message
    assert caught.value.hint is not None


def test_nested_duplicate_key_is_found_and_separate_mappings_may_share_keys() -> None:
    assert parse("a:\n  x: 1\nb:\n  x: 2\n") == {"a": {"x": 1}, "b": {"x": 2}}

    with pytest.raises(ConfigurationParseError) as caught:
        parse("a:\n  x: 1\n  x: 2\n")

    assert (caught.value.details["key"], caught.value.details["line"]) == ("x", 3)
    assert caught.value.details["column"] == 3


# ---- Anchors and aliases ----


@pytest.mark.parametrize(
    "text",
    ["base: &base {x: 1}\nother: 2\n", "other: *undefined\n", "a: &a 1\nb: *a\n"],
)
def test_anchors_and_aliases_are_rejected(text: str) -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse(text)

    assert "anchors and aliases are not supported" in caught.value.message
    assert caught.value.hint is not None
    assert "deep_merge" in caught.value.hint


def test_alias_bomb_fails_fast() -> None:
    levels = ["a: &a [x, x, x, x, x, x, x, x, x]"]
    for level in range(1, 9):
        previous = chr(ord("a") + level - 1)
        current = chr(ord("a") + level)
        levels.append(f"{current}: &{current} [{', '.join([f'*{previous}'] * 9)}]")

    started = time.perf_counter()
    with pytest.raises(ConfigurationParseError):
        parse("\n".join(levels) + "\n")

    assert time.perf_counter() - started < 1.0


# ---- Unsupported tags ----


@pytest.mark.parametrize(
    "text",
    [
        "a: !!set {x, y}\n",
        "a: !!omap [{x: 1}]\n",
        "a: !!pairs [{x: '${env:X}'}]\n",
        "a: !!binary aGVsbG8=\n",
        "a: !!timestamp 2024-01-01\n",
        "a: !custom 1\n",
    ],
)
def test_unsupported_tags_are_rejected(text: str) -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        parse(text)

    assert "unsupported tag" in caught.value.message
    assert caught.value.details["line"] == 1
