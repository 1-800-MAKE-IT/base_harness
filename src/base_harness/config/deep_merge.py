"""Deep-merge override mappings into configuration data, without sharing or mutating inputs.

Contract
--------
Public names:
- ``deep_merge(base, override) -> dict[str, object]``: a new dict holding ``base``
  with ``override`` laid on top.

Merge rules:
- When both sides hold a mapping under the same key, the two mappings merge
  recursively.
- Otherwise the override value replaces the base value: lists and scalars are never
  merged element by element, and an explicit ``None`` replaces the value too.
- Keys only in ``base`` or only in ``override`` are kept.

Invariants:
- The inputs are never mutated.
- The output shares no mutable containers with the inputs: every mapping is rebuilt as
  a new ``dict``, every list as a new ``list``, and other values are deep-copied.

This module does NOT interpolate or validate; ``settings_loading.py`` does both around
the merge.
"""

import copy
from collections.abc import Mapping

# ---- Public merge ----


def deep_merge(base: Mapping[str, object], override: Mapping[str, object]) -> dict[str, object]:
    """Return a new dict with ``override`` merged recursively on top of ``base``.

    Args:
        base: The lower-priority data.
        override: The higher-priority data.

    Returns:
        A new, fully detached dict.
    """
    merged: dict[str, object] = {}

    for key, base_value in base.items():
        merged[key] = _detached_copy(base_value)

    for key, override_value in override.items():
        base_value = base.get(key)

        if isinstance(base_value, Mapping) and isinstance(override_value, Mapping):
            merged[key] = deep_merge(base_value, override_value)
            continue

        merged[key] = _detached_copy(override_value)

    return merged


# ---- Copying ----


def _detached_copy(value: object) -> object:
    """Copy ``value`` so that the result shares no mutable container with it."""
    if isinstance(value, Mapping):
        return {key: _detached_copy(item) for key, item in value.items()}

    if isinstance(value, list):
        return [_detached_copy(item) for item in value]

    return copy.deepcopy(value)
