"""The ``FrozenMapping[K, V]`` field type for every mapping field in settings and data models.

Contract
--------
Public names:
- ``FrozenMapping[K, V]``: a Pydantic field type, ``Annotated[Mapping[K, V], ...]``.
  - Validation accepts a JSON object in JSON mode, and in Python mode a ``dict`` or an
    ``ImmutableMapping`` (its own stored form, so validated defaults and values copied
    from another model work). Any other type, other ``Mapping``s such as
    ``MappingProxyType`` included, is rejected, never converted. Keys and values are
    validated as ``K`` and ``V``, nested ``FrozenMapping`` values included.
  - The stored value is a ``base_harness.types.ImmutableMapping``: read-only, hashable
    when its values are, and safe under ``copy.deepcopy`` and ``pickle``.
  - ``model_dump()`` and ``model_dump_json()`` give a plain dict / JSON object, nested
    values included.
  - The JSON schema is a plain object schema, with no extra ``$defs`` entries.
  - The static type is ``Mapping[K, V]``, so mypy accepts a dict literal when a model is
    built in code and rejects item assignment.
  - For an empty default, write ``Field(default={}, description=...)``: it is validated
    into an ``ImmutableMapping`` like any default and appears as ``{}`` in JSON schemas.
    Not ``ImmutableMapping()``: ``validate_settings`` validates in JSON mode, and
    Pydantic validates defaults through the JSON-mode schema, which accepts only a
    JSON object (a ``dict``).
- ``ImmutableMapping`` is re-exported from ``base_harness.config`` for convenience; it
  is defined in ``base_harness.types.immutable_mapping`` (layer 0).

Invariants:
- Every mapping field in every settings or data model uses ``FrozenMapping``.
- Immutability is shallow: nest ``FrozenMapping`` or use tuples for deep immutability.

This module does NOT load configuration; ``settings_loading.py`` does.
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Annotated, Any, TypeVar

from pydantic import GetCoreSchemaHandler
from pydantic_core import CoreSchema

from base_harness.types.immutable_mapping import ImmutableMapping


@dataclass(frozen=True, slots=True)
class _ImmutableMappingSchema:
    """``Annotated`` marker that gives ``FrozenMapping`` fields the ``ImmutableMapping`` schema."""

    def __get_pydantic_core_schema__(
        self, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        return ImmutableMapping.__get_pydantic_core_schema__(source_type, handler)


_KeyT = TypeVar("_KeyT")
_ValueT = TypeVar("_ValueT")

# A classic generic alias (not a PEP 695 ``type`` alias): Pydantic inlines it, so JSON
# schemas stay plain objects without one ``$defs`` entry per parameterisation.
FrozenMapping = Annotated[Mapping[_KeyT, _ValueT], _ImmutableMappingSchema()]
