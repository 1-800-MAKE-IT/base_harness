"""Compact JSON encoding for everything the fake Claude server writes to the wire.

Contract
--------
- ``encode_wire_json(value) -> str`` serialises a JSON-compatible value compactly
  (``separators=(",", ":")``, ASCII-only output, key order preserved).
- Read-only mappings (``MappingProxyType``, any ``collections.abc.Mapping``) and tuples
  are accepted, so values taken from a deep-frozen ``RecordedRequest`` body can be
  echoed back in a simulated response without thawing them first.

Errors
------
- ``TypeError`` (raised by ``json``) for values that are not JSON-compatible.

Invariants
----------
- The output is deterministic for a given input: insertion order is kept, so a
  response built twice from the same arguments encodes to the same bytes.
- ASCII-only output means the text never contains raw line separators, which keeps
  every Server-Sent Events ``data:`` line on a single line.

This module does not decode JSON and does not know about HTTP or SSE framing.
"""

import json
from collections.abc import Mapping


def encode_wire_json(value: object) -> str:
    """Serialise ``value`` as compact, deterministic, ASCII-only JSON text.

    Args:
        value: A JSON-compatible value; mappings and tuples may be read-only.

    Returns:
        The JSON text.
    """
    return json.dumps(value, separators=(",", ":"), default=_thaw_mapping)


def _thaw_mapping(value: object) -> object:
    """Turn a non-dict mapping into a dict so ``json`` can encode it."""
    if isinstance(value, Mapping):
        return dict(value)

    raise TypeError(f"Object of type {type(value).__name__} is not JSON serializable")
