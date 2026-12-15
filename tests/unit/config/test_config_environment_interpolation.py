"""Unit tests for ``base_harness.config.environment_interpolation.interpolate_environment``.

Contract under test
-------------------
- Whole-string placeholders become the raw value; partial ones are substituted in place.
- ``${env:NAME:-default}`` uses the default when the variable is unset or empty.
- Every ``Mapping`` (read-only ones included) and every non-string sequence (lists,
  tuples) is walked, coming back as a new dict or list; keys, bytes and non-string
  scalars are untouched; the input is never mutated.
- ``$${`` is an escape for a literal ``${``; substituted values are never re-scanned;
  other ``${...}`` text is left alone.
- A missing variable without a default raises ``EnvironmentVariableMissingError`` naming
  the variable, the YAML path and the source; a malformed ``${env:`` placeholder, or a
  default holding ``${`` (nesting is not supported), raises ``ConfigurationParseError``.

The environment is always an injected dict: these tests never read ``os.environ``.
"""

import copy
from types import MappingProxyType

import pytest

from base_harness.config import ImmutableMapping, interpolate_environment
from base_harness.errors import ConfigurationParseError, EnvironmentVariableMissingError

ENVIRONMENT = {"REGION": "eu-west-1", "PORT": "8080", "EMPTY": "", "NESTED": "${env:REGION}"}


# ---- Substitution ----


def test_whole_string_placeholder_becomes_raw_value() -> None:
    assert interpolate_environment("${env:PORT}", ENVIRONMENT) == "8080"


def test_placeholders_inside_longer_strings_are_substituted() -> None:
    text = "https://models.${env:REGION}.example:${env:PORT}/v1"

    assert interpolate_environment(text, ENVIRONMENT) == "https://models.eu-west-1.example:8080/v1"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("${env:UNSET:-us-east-1}", "us-east-1"),
        ("${env:EMPTY:-fallback}", "fallback"),
        ("${env:REGION:-unused}", "eu-west-1"),
        ("${env:UNSET:-}", ""),
        ("${env:EMPTY}", ""),
    ],
)
def test_default_rules(text: str, expected: str) -> None:
    assert interpolate_environment(text, ENVIRONMENT) == expected


def test_substituted_values_are_not_rescanned() -> None:
    assert interpolate_environment("${env:NESTED}", ENVIRONMENT) == "${env:REGION}"


# ---- Escapes and other text ----


def test_escape_gives_literal_placeholder_without_lookup() -> None:
    assert interpolate_environment("$${env:UNSET}", {}) == "${env:UNSET}"


def test_escape_then_real_placeholder() -> None:
    assert interpolate_environment("$${ and ${env:PORT}", ENVIRONMENT) == "${ and 8080"


def test_non_environment_placeholders_are_left_alone() -> None:
    assert interpolate_environment("{{ jinja }} ${other} $HOME", {}) == "{{ jinja }} ${other} $HOME"


# ---- Structure walk ----


def test_nested_structures_are_walked_and_scalars_kept() -> None:
    data: dict[str, object] = {
        "model": {"region": "${env:REGION}", "retries": 3, "streaming": True, "user": None},
        "ports": ["${env:PORT}", 9090],
        "${env:REGION}": "keys are never interpolated",
    }
    original = copy.deepcopy(data)

    result = interpolate_environment(data, ENVIRONMENT)

    assert result == {
        "model": {"region": "eu-west-1", "retries": 3, "streaming": True, "user": None},
        "ports": ["8080", 9090],
        "${env:REGION}": "keys are never interpolated",
    }
    assert data == original
    assert isinstance(result, dict)
    assert result["ports"] is not data["ports"]


# ---- Missing variables ----


def test_missing_variable_names_variable_path_and_source() -> None:
    data = {"agents": [{"name": "a"}, {"model": {"region": "${env:MISSING_REGION}"}}]}

    with pytest.raises(EnvironmentVariableMissingError) as caught:
        interpolate_environment(data, {}, source_description="deployment.yaml")

    assert caught.value.details["variable_name"] == "MISSING_REGION"
    assert caught.value.details["yaml_path"] == "agents[1].model.region"
    assert caught.value.details["source"] == "deployment.yaml"
    assert "MISSING_REGION" in caught.value.message
    assert "deployment.yaml" in caught.value.message


def test_missing_variable_at_root_uses_root_path() -> None:
    with pytest.raises(EnvironmentVariableMissingError) as caught:
        interpolate_environment("${env:MISSING}", {})

    assert caught.value.details["yaml_path"] == "<root>"


# ---- Malformed placeholders ----


@pytest.mark.parametrize(
    "text",
    ["${env:bad-name}", "${env:NAME", "${env:NAME:default}", "${env:}", "x ${env:1ABC} y"],
)
def test_malformed_placeholders_raise(text: str) -> None:
    data = {"settings": {"value": text}}

    with pytest.raises(ConfigurationParseError) as caught:
        interpolate_environment(data, {"NAME": "set", "ABC": "set"})

    assert caught.value.details["yaml_path"] == "settings.value"
    assert "Malformed environment placeholder" in caught.value.message


@pytest.mark.parametrize("text", ["${env:A:-${env:B}}", "${env:A:-x${y}", "${env:A:-$${z}"])
@pytest.mark.parametrize("environment", [{}, {"A": ""}, {"B": "b"}])
def test_nested_placeholder_in_default_raises(text: str, environment: dict[str, str]) -> None:
    with pytest.raises(ConfigurationParseError) as caught:
        interpolate_environment({"value": text}, environment)

    assert "placeholders do not nest" in caught.value.message
    assert caught.value.details["yaml_path"] == "value"


# ---- Other containers ----


@pytest.mark.parametrize("read_only", [MappingProxyType, ImmutableMapping])
def test_read_only_mappings_are_walked_into_new_dicts(read_only: type) -> None:
    data = read_only({"region": "${env:REGION}", "inner": read_only({"port": "${env:PORT}"})})

    result = interpolate_environment(data, ENVIRONMENT)

    assert result == {"region": "eu-west-1", "inner": {"port": "8080"}}
    assert isinstance(result, dict)


def test_tuples_are_walked_into_new_lists_and_bytes_are_kept() -> None:
    data = {"pairs": ("${env:REGION}", ("${env:PORT}",)), "raw": b"${env:REGION}"}

    result = interpolate_environment(data, ENVIRONMENT)

    assert result == {"pairs": ["eu-west-1", ["8080"]], "raw": b"${env:REGION}"}
