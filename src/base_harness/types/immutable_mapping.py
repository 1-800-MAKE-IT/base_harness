"""``ImmutableMapping``: a read-only, hashable mapping that survives deepcopy and pickle.

Contract
--------
Public names:
- ``ImmutableMapping[K, V]``: a read-only ``Mapping`` over a private copy of its items.
  - ``ImmutableMapping(items=None)`` copies ``items`` (any mapping), so later changes to
    the source do not leak in.
  - It compares equal to any mapping with the same items, plain dicts included.
  - It is hashable when its values are hashable (``TypeError`` otherwise).
  - It survives ``copy.copy``, ``copy.deepcopy`` (which detaches nested values) and
    ``pickle``, keeping its type.
  - Its Pydantic schema is a ``dict[K, V]`` schema that stores an ``ImmutableMapping``
    and dumps a plain dict. It accepts a ``dict`` (what a JSON object parses to) or an
    ``ImmutableMapping`` (its own stored form, whose items are validated again); in
    strict mode (every settings model) any other mapping is rejected, never converted.
    ``base_harness.config.FrozenMapping`` uses this schema; annotate model fields with
    ``FrozenMapping``, not with this class.

Users: ``ToolCall.arguments``, ``FrozenMapping`` fields in settings and data models.

Invariants:
- Item assignment, item deletion and attribute assignment or deletion raise
  ``TypeError``. The mutating dict methods (``update``, ``pop``, ``clear``...) do not
  exist.
- Immutability is shallow, like a tuple: a list stored as a value stays a list.
- This module imports nothing from ``base_harness``. Even so, ``base_harness.errors``
  must not import it: importing any ``types`` module first runs ``types/__init__.py``,
  which imports ``errors``, so the two packages would form an import cycle.

This module does NOT define the ``FrozenMapping`` field type (``config/frozen_mapping.py``).
"""

from collections.abc import Iterator, Mapping
from typing import Any, NoReturn, get_args

from pydantic import GetCoreSchemaHandler
from pydantic_core import CoreSchema, core_schema

# ---- Runtime value ----


class ImmutableMapping[KeyT, ValueT](Mapping[KeyT, ValueT]):
    """A read-only, hashable, picklable mapping over a private copy of its items."""

    __slots__ = ("_items",)
    _items: dict[KeyT, ValueT]

    def __init__(self, items: Mapping[KeyT, ValueT] | None = None) -> None:
        copied_items = dict(items) if items is not None else {}

        # Normal attribute assignment is blocked below, so set the slot directly.
        object.__setattr__(self, "_items", copied_items)

    def __getitem__(self, key: KeyT) -> ValueT:
        return self._items[key]

    def __iter__(self) -> Iterator[KeyT]:
        return iter(self._items)

    def __len__(self) -> int:
        return len(self._items)

    def __hash__(self) -> int:
        return hash(frozenset(self._items.items()))

    def __repr__(self) -> str:
        return f"ImmutableMapping({self._items!r})"

    def __reduce__(
        self,
    ) -> tuple[type["ImmutableMapping[KeyT, ValueT]"], tuple[dict[KeyT, ValueT]]]:
        # Used by pickle, copy.copy and copy.deepcopy (which deep-copies the items).
        return (type(self), (self._items,))

    def __setattr__(self, name: str, value: object) -> NoReturn:
        raise TypeError(f"ImmutableMapping is read-only; cannot set attribute {name!r}.")

    def __delattr__(self, name: str) -> NoReturn:
        raise TypeError(f"ImmutableMapping is read-only; cannot delete attribute {name!r}.")

    # ---- Pydantic schema ----

    @classmethod
    def __get_pydantic_core_schema__(
        cls, source_type: Any, handler: GetCoreSchemaHandler
    ) -> CoreSchema:
        """Validate as ``dict[K, V]``, store an ``ImmutableMapping``, and dump a plain dict."""
        key_type, value_type = _key_and_value_types(source_type)

        plain_dict_schema = core_schema.dict_schema(
            keys_schema=handler.generate_schema(key_type),
            values_schema=handler.generate_schema(value_type),
        )
        immutable_mapping_schema = core_schema.no_info_after_validator_function(
            cls, plain_dict_schema
        )

        # JSON input goes straight to the dict schema, which keeps Pydantic's JSON-key
        # handling ("1" for an int key); only Python input may be the stored form itself.
        return core_schema.json_or_python_schema(
            json_schema=immutable_mapping_schema,
            python_schema=core_schema.no_info_before_validator_function(
                _items_of_own_stored_form, immutable_mapping_schema
            ),
            serialization=core_schema.plain_serializer_function_ser_schema(
                dict, return_schema=plain_dict_schema
            ),
        )


def _items_of_own_stored_form(value: object) -> object:
    """Unwrap an ``ImmutableMapping`` into a dict for re-validation; leave all else as is."""
    if isinstance(value, ImmutableMapping):
        return dict(value)

    return value


def _key_and_value_types(source_type: Any) -> tuple[Any, Any]:
    """Return ``(K, V)`` from ``Mapping[K, V]``, or ``(Any, Any)`` when unparameterised."""
    type_arguments = get_args(source_type)

    if len(type_arguments) != 2:
        return (Any, Any)

    return (type_arguments[0], type_arguments[1])
