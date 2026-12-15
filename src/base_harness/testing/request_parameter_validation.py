"""Validate the non-conversation parameters of a Messages API request body.

Contract
--------
- ``find_parameter_violations(body) -> list[str]``, one readable message per violation:
  - ``temperature``, ``top_p`` or ``top_k`` present (removed from the API version the
    ``anthropic`` 2.20 SDK targets);
  - ``tool_choice`` of type ``any`` or ``tool`` (forced tool use: the harness never
    forces tools, and the API rejects it together with extended thinking);
  - ``thinking`` that is not an object with ``type: "adaptive"``. The real API rejects
    ``"enabled"`` on every current model; the fake refuses every other type on purpose
    (``"disabled"``, ``"between_tools"``, ...), stricter than the API, because the
    harness only ever sends adaptive thinking (or omits ``thinking``);
  - a custom tool (no ``type``, or ``type: "custom"``) whose ``name`` does not match
    ``^[a-zA-Z0-9_-]{1,64}$``; a tool whose string ``name`` repeats an earlier tool's.
    Other tool types (server tools, toolsets) are not name-checked.
- ``declared_tool_names(body) -> frozenset[str] | None``: the string names of the
  declared tools; empty when ``tools`` is absent or empty, so a ``tool_use`` in the
  history of a request without tools is reported. ``None`` (unknown) when a non-custom
  tool without a name is declared (for example ``mcp_toolset`` or a computer toolset):
  the fake cannot know the tools such a toolset provides.

Invariants
----------
- Pure; never raises on odd shapes.

Cache markers are checked in ``cache_marker_validation``; conversation structure in
``message_structure_validation`` and its siblings.
"""

import re
from collections.abc import Mapping

from base_harness.testing.conversation_turns import json_objects

TOOL_NAME_PATTERN = re.compile(r"^[a-zA-Z0-9_-]{1,64}$")
REMOVED_SAMPLING_PARAMETERS = ("temperature", "top_p", "top_k")
FORCING_TOOL_CHOICE_TYPES = ("any", "tool")
SUPPORTED_THINKING_TYPE = "adaptive"
CUSTOM_TOOL_TYPES = (None, "custom")


# ---- Parameters ------------------------------------------------------------------------


def find_parameter_violations(body: Mapping[str, object]) -> list[str]:
    """Return one message per parameter violation in ``body``."""
    violations: list[str] = []

    for parameter in REMOVED_SAMPLING_PARAMETERS:
        if parameter in body:
            violations.append(f"{parameter!r} is not supported by this API version; remove it.")

    tool_choice = body.get("tool_choice")
    if isinstance(tool_choice, Mapping) and tool_choice.get("type") in FORCING_TOOL_CHOICE_TYPES:
        violations.append(
            f"tool_choice type {tool_choice.get('type')!r} forces tool use; use 'auto' (the "
            "harness never forces tool_choice)."
        )

    if "thinking" in body:
        thinking = body["thinking"]
        thinking_type = thinking.get("type") if isinstance(thinking, Mapping) else None

        if thinking_type != SUPPORTED_THINKING_TYPE:
            violations.append(
                f"thinking type {thinking_type!r} is refused by the fake on purpose (stricter "
                "than the API): the harness only sends {'type': 'adaptive'}; use it or omit "
                "'thinking'."
            )

    violations.extend(_tool_definition_violations(body))

    return violations


# ---- Tools ----------------------------------------------------------------------------


def declared_tool_names(body: Mapping[str, object]) -> frozenset[str] | None:
    """The declared tool names; ``None`` when a nameless toolset makes them unknown."""
    names: set[str] = set()

    for tool in json_objects(body.get("tools")):
        name = tool.get("name")

        if isinstance(name, str):
            names.add(name)
        elif not _is_custom_tool(tool):
            return None

    return frozenset(names)


def _tool_definition_violations(body: Mapping[str, object]) -> list[str]:
    """Invalid custom tool names, and names repeating an earlier tool's."""
    violations: list[str] = []
    seen_names: set[str] = set()

    for index, tool in enumerate(json_objects(body.get("tools"))):
        name = tool.get("name")
        is_valid_name = isinstance(name, str) and TOOL_NAME_PATTERN.fullmatch(name) is not None

        if _is_custom_tool(tool) and not is_valid_name:
            violations.append(
                f"tools[{index}] name {name!r} is invalid; it must match ^[a-zA-Z0-9_-]{{1,64}}$."
            )
            continue

        if not isinstance(name, str):
            continue

        if name in seen_names:
            violations.append(f"tools[{index}] name {name!r} duplicates an earlier tool's name.")

        seen_names.add(name)

    return violations


def _is_custom_tool(tool: Mapping[str, object]) -> bool:
    """A user-defined tool: no ``type``, or ``type: "custom"``."""
    return tool.get("type") in CUSTOM_TOOL_TYPES
