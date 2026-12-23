"""The request-level rules of the Messages protocol that catch our agent loop's bugs.

Contract
--------
``request_violations(body, *, surface) -> tuple[str, ...]`` returns one sentence per broken rule
(describing its first offence), in rule order:
1. ``model`` is a non-empty string, and ``max_tokens`` is a positive int.
2. Every ``tool_use`` name in the history is declared in ``tools``, and every declared
   name matches ``^[a-zA-Z0-9_-]{1,64}$``.
3. ``tool_choice``, if present, has ``type`` ``"auto"`` or ``"none"`` (forced choice is
   rejected).
4. There are at most 4 ``cache_control`` markers in total: top-level, system blocks,
   tools and top-level message content blocks.
5. ``thinking``, if present, equals ``{"type": "adaptive"}``. ``temperature``,
   ``top_p`` and ``top_k`` are absent.
6. On bedrock-runtime there is no top-level ``cache_control``: the real endpoint has no
   automatic caching and answers that field with a 400.

Invariants
----------
- Pure: it never mutates the body. A missing or malformed ``messages`` simply has no
  blocks here (``message_validation`` reports it).
- On bedrock-runtime the body carries no ``model``: the server passes the path model id
  in its place.
"""

import re
from collections.abc import Mapping, Sequence
from types import MappingProxyType
from typing import cast

from base_harness.testing.claude_surfaces import ClaudeSurface

TOOL_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
ALLOWED_TOOL_CHOICE_TYPES = ("auto", "none")
MAXIMUM_CACHE_MARKERS = 4
ADAPTIVE_THINKING = MappingProxyType({"type": "adaptive"})
SAMPLING_PARAMETERS = ("temperature", "top_p", "top_k")


# ---- Entry point ------------------------------------------------------------------------


def request_violations(body: Mapping[str, object], *, surface: ClaudeSurface) -> tuple[str, ...]:
    """One sentence per broken request rule; ``()`` when the request is valid."""
    sentences = (
        _model_and_max_tokens_violation(body),
        _tool_name_violation(body),
        _tool_choice_violation(body),
        _cache_marker_violation(body),
        _sampling_violation(body),
        _automatic_caching_violation(body, surface),
    )

    return tuple(sentence for sentence in sentences if sentence is not None)


# ---- Rules ------------------------------------------------------------------------------


def _model_and_max_tokens_violation(body: Mapping[str, object]) -> str | None:
    """Rule 1: a non-empty string ``model`` and a positive int ``max_tokens``."""
    model = body.get("model")
    if not isinstance(model, str) or not model:
        return f"model must be a non-empty string, got {model!r}."

    max_tokens = body.get("max_tokens")
    if not isinstance(max_tokens, int) or max_tokens <= 0:
        return f"max_tokens must be a positive int, got {max_tokens!r}."

    return None


def _tool_name_violation(body: Mapping[str, object]) -> str | None:
    """Rule 2: history tool names are declared, and declared names are well formed."""
    declared_names = [tool.get("name") for tool in _objects(body.get("tools"))]

    for name in declared_names:
        if not isinstance(name, str) or TOOL_NAME_PATTERN.fullmatch(name) is None:
            return f"tool name {name!r} must match {TOOL_NAME_PATTERN.pattern}."

    for message in _objects(body.get("messages")):
        for block in _objects(message.get("content")):
            if block.get("type") == "tool_use" and block.get("name") not in declared_names:
                return f"tool_use calls {block.get('name')!r}, which is not declared in tools."

    return None


def _tool_choice_violation(body: Mapping[str, object]) -> str | None:
    """Rule 3: ``tool_choice`` never forces a tool."""
    if "tool_choice" not in body:
        return None

    tool_choice = cast(Mapping[str, object], body["tool_choice"])
    if tool_choice.get("type") in ALLOWED_TOOL_CHOICE_TYPES:
        return None

    return f"tool_choice type {tool_choice.get('type')!r} forces tool use; use 'auto' or 'none'."


def _cache_marker_violation(body: Mapping[str, object]) -> str | None:
    """Rule 4: at most four ``cache_control`` markers in the whole request."""
    marked_objects: list[Mapping[str, object]] = [body]
    marked_objects.extend(_objects(body.get("system")))
    marked_objects.extend(_objects(body.get("tools")))

    for message in _objects(body.get("messages")):
        marked_objects.extend(_objects(message.get("content")))

    marker_count = sum(1 for item in marked_objects if item.get("cache_control") is not None)
    if marker_count <= MAXIMUM_CACHE_MARKERS:
        return None

    return (
        f"{marker_count} cache_control markers found; at most {MAXIMUM_CACHE_MARKERS} are allowed."
    )


def _sampling_violation(body: Mapping[str, object]) -> str | None:
    """Rule 5: adaptive thinking only, and no sampling parameters."""
    if "thinking" in body and body["thinking"] != ADAPTIVE_THINKING:
        return f"thinking must be {{'type': 'adaptive'}}, got {body['thinking']!r}."

    present_parameters = [name for name in SAMPLING_PARAMETERS if name in body]
    if present_parameters:
        return f"{', '.join(present_parameters)} must be absent."

    return None


def _automatic_caching_violation(body: Mapping[str, object], surface: ClaudeSurface) -> str | None:
    """Rule 6: no top-level ``cache_control`` on bedrock-runtime."""
    if surface is ClaudeSurface.BEDROCK_RUNTIME and "cache_control" in body:
        return "bedrock-runtime does not accept a top-level cache_control field."

    return None


# ---- JSON shapes ------------------------------------------------------------------------


def _objects(value: object) -> Sequence[Mapping[str, object]]:
    """The items of a JSON array of objects; ``()`` for anything else (a string, absent)."""
    if isinstance(value, list):
        return cast(list[Mapping[str, object]], value)

    return ()
