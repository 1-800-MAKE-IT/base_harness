"""Unit tests for ``base_harness.config.deep_merge.deep_merge``.

Contract under test
-------------------
- Mappings under the same key merge recursively; keys from either side are kept.
- Lists and scalars from the override replace the base value; an explicit ``None``
  replaces too; a mapping replaced by a scalar (or the reverse) is replaced whole.
- The inputs are never mutated.
- The output shares no mutable containers with either input (read-only mappings
  included); other values, such as a tuple holding a list or a set, are deep-copied.

Every test checks real nested data, not just top-level keys.
"""

import copy
from types import MappingProxyType

from base_harness.config import deep_merge

# ---- Merge rules ----


def test_nested_mappings_merge_recursively() -> None:
    base: dict[str, object] = {"model": {"effort": "low", "caching": {"enabled": True}}, "a": 1}
    override: dict[str, object] = {"model": {"caching": {"time_to_live": "1h"}}, "b": 2}

    assert deep_merge(base, override) == {
        "model": {"effort": "low", "caching": {"enabled": True, "time_to_live": "1h"}},
        "a": 1,
        "b": 2,
    }


def test_lists_and_scalars_are_replaced() -> None:
    base: dict[str, object] = {"tools": ["calculator", "files"], "retries": 3}
    override: dict[str, object] = {"tools": ["time"], "retries": 5}

    assert deep_merge(base, override) == {"tools": ["time"], "retries": 5}


def test_explicit_none_replaces_the_value() -> None:
    base: dict[str, object] = {"model": {"effort": "low"}, "user": "me"}
    override: dict[str, object] = {"model": None, "user": None}

    assert deep_merge(base, override) == {"model": None, "user": None}


def test_mapping_and_scalar_replace_each_other() -> None:
    base: dict[str, object] = {"first": {"nested": 1}, "second": "scalar"}
    override: dict[str, object] = {"first": "scalar", "second": {"nested": 2}}

    assert deep_merge(base, override) == {"first": "scalar", "second": {"nested": 2}}


# ---- Isolation ----


def test_inputs_are_never_mutated() -> None:
    base: dict[str, object] = {"model": {"effort": "low", "tags": ["a"]}}
    override: dict[str, object] = {"model": {"effort": "high", "tags": ["b"]}}
    base_before = copy.deepcopy(base)
    override_before = copy.deepcopy(override)

    deep_merge(base, override)

    assert base == base_before
    assert override == override_before


def test_output_shares_no_containers_with_inputs() -> None:
    kept_list = ["kept"]
    replacing_list = ["new"]
    base: dict[str, object] = {"only_base": {"items": kept_list}, "both": {"x": 1}}
    override: dict[str, object] = {"only_override": {"items": replacing_list}, "both": {"y": 2}}

    merged = deep_merge(base, override)

    only_base = merged["only_base"]
    only_override = merged["only_override"]
    assert isinstance(only_base, dict)
    assert isinstance(only_override, dict)
    assert only_base is not base["only_base"]
    assert only_base["items"] is not kept_list
    assert only_override["items"] is not replacing_list

    only_base["items"].append("changed")
    assert kept_list == ["kept"]


def test_read_only_mappings_are_copied_into_dicts() -> None:
    base = MappingProxyType({"model": MappingProxyType({"effort": "low"})})
    override = MappingProxyType({"extra": MappingProxyType({"key": "value"})})

    merged = deep_merge(base, override)

    assert merged == {"model": {"effort": "low"}, "extra": {"key": "value"}}
    assert type(merged["model"]) is dict
    assert type(merged["extra"]) is dict


def test_other_values_are_deep_copied() -> None:
    shared_list = ["inner"]
    shared_set = {"member"}
    base: dict[str, object] = {"pair": ("label", shared_list)}
    override: dict[str, object] = {"members": shared_set}

    merged = deep_merge(base, override)

    pair = merged["pair"]
    assert isinstance(pair, tuple)
    assert pair == ("label", ["inner"])
    assert pair[1] is not shared_list
    assert merged["members"] == {"member"}
    assert merged["members"] is not shared_set
