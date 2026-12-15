"""Unit tests for ``base_harness.types.immutable_mapping.ImmutableMapping``.

Contract under test
-------------------
- It is re-exported, as the same class, from ``base_harness.types`` and
  ``base_harness.config``.
- It copies its input, so later changes to the source do not leak in.
- Item assignment and deletion, and attribute assignment and deletion, raise
  ``TypeError``; the mutating dict methods do not exist.
- It compares equal to plain dicts with the same items (both directions).
- It is hashable when its values are hashable, with equal mappings hashing equal; an
  unhashable value makes ``hash`` raise ``TypeError``.
- It survives ``copy.copy``, ``copy.deepcopy`` (which detaches nested values) and
  ``pickle``, keeping its type.

The Pydantic field behaviour is covered in ``test_config_frozen_mapping_fields.py``.
"""

import copy
import pickle

import pytest

import base_harness.config
from base_harness.types import ImmutableMapping
from base_harness.types.immutable_mapping import ImmutableMapping as DefiningModuleClass

# ---- Re-exports ----


def test_types_and_config_re_export_the_same_class() -> None:
    assert ImmutableMapping is DefiningModuleClass
    assert base_harness.config.ImmutableMapping is DefiningModuleClass


# ---- Construction ----


def test_copies_its_input() -> None:
    source = {"a": 1}
    mapping = ImmutableMapping(source)

    source["a"] = 2
    source["b"] = 3

    assert dict(mapping) == {"a": 1}


def test_empty_construction_and_mapping_protocol() -> None:
    empty: ImmutableMapping[str, int] = ImmutableMapping()
    mapping = ImmutableMapping({"a": 1, "b": 2})

    assert len(empty) == 0
    assert list(mapping) == ["a", "b"]
    assert mapping["b"] == 2
    assert mapping.get("missing") is None
    assert repr(mapping) == "ImmutableMapping({'a': 1, 'b': 2})"


# ---- Mutation attempts ----


def test_item_assignment_and_deletion_raise_type_error() -> None:
    mapping = ImmutableMapping({"a": 1})

    with pytest.raises(TypeError):
        mapping["a"] = 2  # type: ignore[index]  # proving immutability
    with pytest.raises(TypeError):
        del mapping["a"]  # type: ignore[attr-defined]  # proving immutability

    assert dict(mapping) == {"a": 1}


def test_attribute_assignment_and_deletion_raise_type_error() -> None:
    mapping = ImmutableMapping({"a": 1})

    with pytest.raises(TypeError, match="read-only"):
        mapping._items = {}
    with pytest.raises(TypeError, match="read-only"):
        del mapping._items
    with pytest.raises(TypeError, match="read-only"):
        mapping.extra = 1

    assert dict(mapping) == {"a": 1}


def test_mutating_dict_methods_do_not_exist() -> None:
    mapping = ImmutableMapping({"a": 1})

    for method_name in ["update", "pop", "popitem", "clear", "setdefault", "__setitem__"]:
        assert not hasattr(mapping, method_name)


# ---- Equality and hashing ----


def test_equal_to_plain_dicts_in_both_directions() -> None:
    mapping = ImmutableMapping({"a": 1})
    plain_dict = {"a": 1}

    assert mapping == plain_dict
    assert plain_dict == mapping  # dict.__eq__ defers to the reflected Mapping.__eq__
    assert mapping != {"a": 2}
    assert mapping == ImmutableMapping({"a": 1})


def test_hash_is_consistent_with_equality() -> None:
    first = ImmutableMapping({"a": 1, "b": (2, 3)})
    second = ImmutableMapping({"b": (2, 3), "a": 1})

    assert hash(first) == hash(second)
    assert len({first, second}) == 1


def test_unhashable_values_make_hash_fail() -> None:
    mapping = ImmutableMapping({"a": [1, 2]})

    with pytest.raises(TypeError):
        hash(mapping)


# ---- Copying and pickling ----


def test_shallow_copy_keeps_type_and_items() -> None:
    mapping = ImmutableMapping({"a": 1})

    copied = copy.copy(mapping)

    assert type(copied) is ImmutableMapping
    assert copied == mapping


def test_deepcopy_detaches_nested_values() -> None:
    mapping = ImmutableMapping({"items": [1, 2]})

    copied = copy.deepcopy(mapping)

    assert type(copied) is ImmutableMapping
    assert copied == mapping
    assert copied["items"] is not mapping["items"]


def test_pickle_round_trip() -> None:
    mapping = ImmutableMapping({"a": 1, "nested": ImmutableMapping({"b": 2})})

    restored = pickle.loads(pickle.dumps(mapping))

    assert restored == mapping
    assert type(restored) is ImmutableMapping
    assert type(restored["nested"]) is ImmutableMapping
