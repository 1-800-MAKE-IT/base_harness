"""Unit tests for ``base_harness.types.immutable_mapping.ImmutableMapping``.

Contract under test
-------------------
- It copies its input, so later changes to the source do not leak in.
- Item and attribute assignment and deletion raise ``TypeError``.
- It equals a plain dict with the same items; equal mappings hash equal.
- ``copy.copy``, ``copy.deepcopy`` (which detaches nested values) and ``pickle`` keep its
  type and items.

The Pydantic field behaviour is covered in ``test_config_frozen_mapping_fields.py``.
"""

import copy
import pickle

import pytest

from base_harness.types import ImmutableMapping


def test_copies_its_input() -> None:
    source = {"a": 1}
    mapping = ImmutableMapping(source)

    source["a"] = 2

    assert mapping == {"a": 1}
    assert repr(mapping) == "ImmutableMapping({'a': 1})"


def test_every_mutation_raises_type_error() -> None:
    mapping = ImmutableMapping({"a": 1})

    with pytest.raises(TypeError):
        mapping["a"] = 2  # type: ignore[index]  # proving immutability
    with pytest.raises(TypeError):
        del mapping["a"]  # type: ignore[attr-defined]  # proving immutability
    with pytest.raises(TypeError, match="read-only"):
        mapping._items = {}
    with pytest.raises(TypeError, match="read-only"):
        del mapping._items


def test_hash_is_consistent_with_equality() -> None:
    first = ImmutableMapping({"a": 1, "b": 2})
    second = ImmutableMapping({"b": 2, "a": 1})

    assert first == second
    assert hash(first) == hash(second)


def test_copies_and_pickles_keep_the_type() -> None:
    mapping = ImmutableMapping({"items": [1, 2]})

    deep_copy = copy.deepcopy(mapping)

    for restored in [copy.copy(mapping), deep_copy, pickle.loads(pickle.dumps(mapping))]:
        assert type(restored) is ImmutableMapping
        assert restored == mapping
    assert deep_copy["items"] is not mapping["items"]
