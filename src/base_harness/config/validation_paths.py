"""Readable field paths for Pydantic error locations, guided by the model's type annotations.

Contract
--------
Public names (used inside ``base_harness.config``; not re-exported by the package):
- ``display_path(root_type, location) -> str``: renders one Pydantic error location
  (``loc``) of a value validated against ``root_type`` (also used for the locations of
  JSON-incompatible values, which follow the same shape):
  - a model field (by name or alias) or an identifier-like mapping key: ``.name`` (no
    dot at the start of the path);
  - a list or tuple item, or an integer mapping key: ``[index]``;
  - any other mapping key: ``["key"]`` (JSON-quoted, for example
    ``headers["X-Api-Key"]``);
  - a union member label or discriminator tag that Pydantic adds after a union-typed
    field: `` (as <label>)``, for example ``plain_union (as int)`` or
    ``item (as first).size``;
  - Pydantic's key-validation marker ``[key]``: `` (key)``, for example
    ``token_map[1] (key)``;
  - an empty location: ``<root>``.
- The walk follows annotations through ``Annotated``, ``Optional``, unions, model
  fields, mappings and sequences. Where it cannot follow (an unknown type), each part is
  rendered by its shape: ints as ``[index]``, identifiers as ``.name``, other strings as
  ``["key"]``.

This module does NOT build reasons (``validation_reasons.py``) and raises nothing.
"""

import json
from collections.abc import Mapping, Sequence, Set
from types import NoneType, UnionType
from typing import Annotated, Any, Literal, TypeIs, Union, get_args, get_origin

from pydantic import BaseModel

_ROOT_PATH = "<root>"
_KEY_MARKER = "[key]"


# ---- Public function ----


def display_path(root_type: object, location: Sequence[int | str]) -> str:
    """Render a Pydantic error location as a readable path (``<root>`` when empty)."""
    path = ""
    current_type = root_type

    for part in location:
        segment, current_type = _step(_unwrapped(current_type), part)

        # A path starts with the field name itself, not with a dot.
        path = segment.removeprefix(".") if path == "" else path + segment

    return path if path != "" else _ROOT_PATH


# ---- One location part ----


def _step(current_type: object, part: int | str) -> tuple[str, object]:
    """Render one location part; return it with the type found under it (``Any`` if unknown)."""
    if part == _KEY_MARKER:
        return (" (key)", Any)

    if isinstance(part, str) and _is_model(current_type):
        field_type = _field_annotation(current_type, part)
        if field_type is not None:
            return (_key_segment(part), field_type)

    union_members = _non_none_union_members(current_type)
    if len(union_members) >= 2:
        return (f" (as {part})", _matching_member(union_members, part))

    origin = get_origin(current_type)
    arguments = get_args(current_type)

    if _is_subclass(origin, Mapping) and len(arguments) == 2:
        return (_key_segment(part), arguments[1])

    if _is_subclass(origin, Sequence | Set) and isinstance(part, int):
        return (f"[{part}]", _item_type(origin, arguments, part))

    return (_key_segment(part), Any)


def _key_segment(part: int | str) -> str:
    """Render a key by its shape: ``[1]``, ``.name`` or ``["other key"]``."""
    if isinstance(part, int):
        return f"[{part}]"

    if part.isidentifier():
        return f".{part}"

    return f"[{json.dumps(part, ensure_ascii=False)}]"


# ---- Type introspection ----


def _unwrapped(annotation: object) -> object:
    """Strip ``Annotated`` and ``Optional`` wrappers, which add no location part."""
    while True:
        if get_origin(annotation) is Annotated:
            annotation = get_args(annotation)[0]
            continue

        union_members = _non_none_union_members(annotation)
        if len(union_members) == 1:
            annotation = union_members[0]
            continue

        return annotation


def _non_none_union_members(annotation: object) -> list[object]:
    """Return a union's members other than ``None`` (``[]`` when it is not a union)."""
    if get_origin(annotation) not in (Union, UnionType):
        return []

    return [member for member in get_args(annotation) if member is not NoneType]


def _matching_member(union_members: list[object], label: int | str) -> object:
    """Return the member Pydantic labelled ``label`` (a type name or a tag), else ``Any``."""
    for member in union_members:
        unwrapped_member = _unwrapped(member)

        names = {getattr(unwrapped_member, "__name__", None), str(unwrapped_member)}
        if label in names or label in _literal_tags(unwrapped_member):
            return unwrapped_member

    return Any


def _literal_tags(annotation: object) -> set[object]:
    """Return every ``Literal`` value of a model's fields (its possible discriminator tags)."""
    if not _is_model(annotation):
        return set()

    tags: set[object] = set()
    for field_info in annotation.model_fields.values():
        field_type = _unwrapped(field_info.annotation)
        if get_origin(field_type) is Literal:
            tags.update(get_args(field_type))

    return tags


def _field_annotation(model_type: type[BaseModel], part: str) -> object | None:
    """Return the annotation of the field named or aliased ``part``, or ``None``."""
    for field_name, field_info in model_type.model_fields.items():
        if part in (field_name, field_info.alias, field_info.validation_alias):
            return field_info.annotation

    return None


def _item_type(origin: object, arguments: tuple[Any, ...], index: int) -> object:
    """Return the item type at ``index`` of a sequence type (``tuple[A, B]`` by position)."""
    if origin is tuple and not (len(arguments) == 2 and arguments[1] is Ellipsis):
        return arguments[index] if index < len(arguments) else Any

    return arguments[0] if len(arguments) >= 1 else Any


def _is_model(annotation: object) -> TypeIs[type[BaseModel]]:
    """Return whether ``annotation`` is a Pydantic model class."""
    return isinstance(annotation, type) and issubclass(annotation, BaseModel)


def _is_subclass(origin: object, base: Any) -> bool:
    """Return whether a generic's origin is a class deriving from ``base``."""
    return isinstance(origin, type) and issubclass(origin, base)
