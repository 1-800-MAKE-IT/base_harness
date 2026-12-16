"""The JSON-compatibility rule for settings data, checked before strict validation.

Contract
--------
Public name (used inside ``base_harness.config``; not re-exported by the package):
- ``require_json_compatible(data, *, source_description, root_type=Any) -> None``
  returns only when ``data`` is JSON-compatible:
  - mappings whose keys are all ``str`` (any ``Mapping``: a frozen ``ImmutableMapping``
    is a JSON object too);
  - lists and tuples (JSON arrays);
  - ``str``, ``bool``, ``int``, finite ``float`` and ``None``. Subclasses such as
    ``StrEnum`` members count as their base type, which is how JSON writes them.
  Anything else raises ``ConfigurationParseError``: a YAML date or time, a set, bytes,
  a ``Path``, a model instance, a non-string key (``1:``, ``true:`` or ``null:`` in
  YAML), an infinite or NaN number.
- The error names the first offending location and the offending type, never the
  value, and hints to quote the value in YAML. The location is rendered by
  ``validation_paths.display_path`` against ``root_type`` (``<root>`` for the document
  itself). Details: ``source`` and ``field_path``.
- Data nested too deeply for the walk (a ``RecursionError``) raises
  ``too_deeply_nested_error(source_description)``: a ``ConfigurationParseError`` that
  ``yaml_loading.py`` also raises when the parser itself runs out of stack.

Why: ``settings_loading.validate_settings`` serialises the data with ``json.dumps`` for
strict JSON-mode validation, and ``json.dumps`` would silently turn the key ``1`` into
``"1"`` and fail on a date with a ``TypeError``. Checking first keeps every conversion
out and every failure explicit.

This module does NOT validate against a model and does NOT import ``yaml``.
"""

import math
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from base_harness.config.validation_paths import display_path
from base_harness.errors import ConfigurationParseError

_QUOTE_HINT = (
    "Settings data holds only mappings with string keys, lists, strings, finite numbers, "
    "booleans and null. In YAML, quote dates, times and keys such as 1, true or null."
)
_NESTING_HINT = "Flatten the structure: configuration needs only a few levels of nesting."


@dataclass(frozen=True, slots=True)
class _Incompatibility:
    """The first value that JSON cannot hold: where it is and what it is (never its value)."""

    location: tuple[int | str, ...]
    description: str


# ---- Public check ----


def require_json_compatible(
    data: object, *, source_description: str, root_type: object = Any
) -> None:
    """Raise ``ConfigurationParseError`` unless ``data`` is JSON-compatible."""
    try:
        found = _first_incompatibility(data, ())
    except RecursionError:
        raise too_deeply_nested_error(source_description) from None

    if found is None:
        return

    field_path = display_path(root_type, found.location)

    raise ConfigurationParseError(
        f"Configuration in {source_description} is not JSON-compatible data: "
        f"{field_path} holds {found.description}.",
        hint=_QUOTE_HINT,
        details={"source": source_description, "field_path": field_path},
    )


def too_deeply_nested_error(source_description: str) -> ConfigurationParseError:
    """The error for data nested too deeply to parse or walk."""
    return ConfigurationParseError(
        f"Configuration in {source_description} is nested too deeply to read.",
        hint=_NESTING_HINT,
        details={"source": source_description},
    )


# ---- The walk ----


def _first_incompatibility(
    value: object, location: tuple[int | str, ...]
) -> _Incompatibility | None:
    """Return the first value under ``value`` that JSON cannot hold, or ``None``."""
    if value is None or isinstance(value, str | bool | int):
        return None

    if isinstance(value, float):
        is_finite = math.isfinite(value)
        return None if is_finite else _Incompatibility(location, "an infinite or NaN number")

    if isinstance(value, Mapping):
        return _first_incompatibility_in_mapping(value, location)

    if isinstance(value, list | tuple):
        return _first_incompatibility_in_children(list(enumerate(value)), location)

    return _Incompatibility(location, f"a value of type {type(value).__name__}")


def _first_incompatibility_in_mapping(
    mapping: Mapping[object, object], location: tuple[int | str, ...]
) -> _Incompatibility | None:
    """Check that every key is a string, then check every value in order."""
    children: list[tuple[int | str, object]] = []

    for key, item in mapping.items():
        if not isinstance(key, str):
            description = f"a key of type {type(key).__name__} (keys must be strings)"
            return _Incompatibility(location, description)

        children.append((key, item))

    return _first_incompatibility_in_children(children, location)


def _first_incompatibility_in_children(
    children: list[tuple[int | str, object]], location: tuple[int | str, ...]
) -> _Incompatibility | None:
    """Walk ``(key or index, value)`` children in order; return the first problem found."""
    for part, item in children:
        found = _first_incompatibility(item, (*location, part))
        if found is not None:
            return found

    return None
