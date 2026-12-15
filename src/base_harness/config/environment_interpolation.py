"""Replace ``${env:NAME}`` placeholders in loaded configuration data with environment values.

Contract
--------
Public names:
- ``interpolate_environment(value, environment, *, source_description="configuration
  data") -> object``: returns a new structure in which every string inside mappings
  and sequences has its placeholders replaced. Every ``Mapping`` (dicts, read-only
  mappings) comes back as a new ``dict`` and every non-string ``Sequence`` (lists,
  tuples) as a new ``list``; keys and non-string scalars are returned unchanged.

Placeholder syntax inside strings:
- ``${env:NAME}``: the variable's value. ``NAME`` is a letter or underscore followed by
  letters, digits or underscores.
- ``${env:NAME:-default}``: the variable's value, or ``default`` when the variable is
  unset or empty (shell ``:-`` semantics). The default is literal text containing
  neither ``}`` nor ``${``: placeholders do not nest.
- ``$${``: an escaped, literal ``${``.
- A whole-string placeholder becomes the raw variable value; placeholders inside a
  longer string are substituted in place. Substituted values are never re-scanned.

Errors:
- ``EnvironmentVariableMissingError``: ``${env:NAME}`` names an unset variable and gives
  no default. Details: ``variable_name``, ``yaml_path`` and ``source``.
- ``ConfigurationParseError``: an unescaped ``${env:`` does not form a valid placeholder
  (bad name, missing ``}``, ``:`` instead of ``:-``), or a default contains ``${`` (a
  nested placeholder such as ``${env:A:-${env:B}}``), so typos never pass silently.

``yaml_path`` uses dots for keys and ``[index]`` for list items (``<root>`` for the top).
The environment is always injected: this module never reads ``os.environ``.

This module does NOT parse YAML and does NOT validate the result.
"""

import re
from collections.abc import Mapping, Sequence

from base_harness.errors import ConfigurationParseError, EnvironmentVariableMissingError

# ---- Placeholder grammar ----

# The alternatives are tried in order at each position: the escape, a well-formed
# placeholder, then any other "${env:" (which is malformed).
_TOKEN_PATTERN = re.compile(
    r"\$\$\{"
    r"|\$\{env:(?P<name>[A-Za-z_][A-Za-z0-9_]*)(?::-(?P<default>[^}]*))?\}"
    r"|\$\{env:"
)

_ESCAPED_OPENING = "$${"
_PLACEHOLDER_OPENING = "${"
_ROOT_PATH = "<root>"
_SYNTAX_REMINDER = "Use ${env:NAME} or ${env:NAME:-default}, and write $${ for a literal ${."


# ---- Public entry point ----


def interpolate_environment(
    value: object,
    environment: Mapping[str, str],
    *,
    source_description: str = "configuration data",
) -> object:
    """Return a copy of ``value`` with every ``${env:...}`` placeholder replaced.

    Args:
        value: Loaded configuration data (mappings, lists and scalars).
        environment: The variables available to placeholders.
        source_description: Where the data came from, for error messages.

    Raises:
        EnvironmentVariableMissingError: A variable without a default is unset.
        ConfigurationParseError: A ``${env:`` placeholder is malformed.
    """
    return _interpolate_at(value, environment, yaml_path="", source=source_description)


# ---- Structure walk ----


def _interpolate_at(
    value: object,
    environment: Mapping[str, str],
    *,
    yaml_path: str,
    source: str,
) -> object:
    """Interpolate one value found at ``yaml_path``, recursing into mappings and sequences."""
    if isinstance(value, str):
        return _interpolate_text(value, environment, yaml_path=yaml_path, source=source)

    if isinstance(value, Mapping):
        interpolated_mapping: dict[object, object] = {}
        for key, item in value.items():
            item_path = f"{yaml_path}.{key}" if yaml_path != "" else str(key)
            interpolated_mapping[key] = _interpolate_at(
                item, environment, yaml_path=item_path, source=source
            )
        return interpolated_mapping

    # Strings were handled above; bytes are scalars, not sequences of placeholders.
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        interpolated_list: list[object] = []
        for index, item in enumerate(value):
            item_path = f"{yaml_path}[{index}]"
            interpolated_list.append(
                _interpolate_at(item, environment, yaml_path=item_path, source=source)
            )
        return interpolated_list

    return value


# ---- String substitution ----


def _interpolate_text(
    text: str,
    environment: Mapping[str, str],
    *,
    yaml_path: str,
    source: str,
) -> str:
    """Replace every token in one string, scanning left to right."""

    def replace_token(match: re.Match[str]) -> str:
        return _resolve_token(match, environment, yaml_path=yaml_path, source=source)

    return _TOKEN_PATTERN.sub(replace_token, text)


def _resolve_token(
    match: re.Match[str],
    environment: Mapping[str, str],
    *,
    yaml_path: str,
    source: str,
) -> str:
    """Return the replacement text for one escape or placeholder token."""
    if match.group(0) == _ESCAPED_OPENING:
        return "${"

    display_path = yaml_path if yaml_path != "" else _ROOT_PATH
    variable_name = match.group("name")

    if variable_name is None:
        snippet = match.string[match.start() : match.start() + 40]
        raise ConfigurationParseError(
            f"Malformed environment placeholder {snippet!r} at {display_path} in {source}. "
            + _SYNTAX_REMINDER,
            details={"yaml_path": display_path, "source": source},
        )

    default = match.group("default")

    # The default stops at the first "}", so a nested placeholder would be cut in half.
    if default is not None and _PLACEHOLDER_OPENING in default:
        raise ConfigurationParseError(
            f"Nested environment placeholder in the default of {match.group(0)!r} at "
            f"{display_path} in {source}: placeholders do not nest. " + _SYNTAX_REMINDER,
            details={"yaml_path": display_path, "source": source},
        )

    if default is None:
        if variable_name not in environment:
            raise EnvironmentVariableMissingError(
                f"Environment variable {variable_name!r} is not set, and the placeholder at "
                f"{display_path} in {source} has no default.",
                details={
                    "variable_name": variable_name,
                    "yaml_path": display_path,
                    "source": source,
                },
            )
        return environment[variable_name]

    # A default exists: use it when the variable is unset or empty (shell ":-").
    variable_value = environment.get(variable_name, "")
    if variable_value == "":
        return default

    return variable_value
