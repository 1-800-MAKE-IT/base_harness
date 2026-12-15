"""Deep-freeze parsed JSON so recorded requests can never be mutated.

Contract
--------
- ``freeze_json_object(mapping) -> Mapping[str, object]``: a read-only deep copy of a
  parsed JSON object. Nested objects become ``MappingProxyType`` instances over fresh
  dicts, arrays (lists or tuples) become tuples, scalars are kept as they are.

Invariants
----------
- The result shares no mutable container with the input: mutating the input afterwards
  never changes the frozen copy, and the frozen copy cannot be mutated at all.
- Read-only mappings still compare equal to the equivalent dicts, so tests can compare
  a frozen body with plain JSON literals (tuples compare equal only to tuples).

This module does not parse or validate JSON (see ``request_body_parsing``).
"""

from collections.abc import Mapping
from types import MappingProxyType

# ---- Freezing -------------------------------------------------------------------------


def freeze_json_object(mapping: Mapping[str, object]) -> Mapping[str, object]:
    """Return a read-only deep copy of a parsed JSON object.

    Args:
        mapping: A JSON object as produced by ``json.loads`` (or already frozen).

    Returns:
        A ``MappingProxyType`` whose nested objects are read-only and arrays are tuples.
    """
    frozen_items = {str(key): _freeze_json_value(value) for key, value in mapping.items()}

    return MappingProxyType(frozen_items)


def _freeze_json_value(value: object) -> object:
    """Freeze one JSON value recursively."""
    if isinstance(value, Mapping):
        return freeze_json_object(value)

    if isinstance(value, list | tuple):
        return tuple(_freeze_json_value(item) for item in value)

    return value
