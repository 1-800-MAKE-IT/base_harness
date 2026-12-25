"""The tool registry: every tool definition an application offers, each under its own name.

Contract
--------
Public name:
- ``ToolRegistry(definitions: Iterable[ToolDefinition])``: built once by the
  composition root, immutable after construction.
  - A repeated name raises ``DuplicateToolError("Tool '<name>' is registered twice.")``.
  - ``get(name) -> ToolDefinition`` returns the definition registered under ``name``,
    or raises ``ToolNotRegisteredError("Tool '<name>' is not registered.")`` with the
    detail ``registered_tool_names`` (the sorted names, joined by ``", "``).
  - ``names -> tuple[ToolName, ...]``: the registered names, sorted.

Agents never look tools up here while running: ``tool_binding.bind_tools`` resolves the
names of an agent's YAML once, at construction. An unknown name there is a setup error,
so ``ToolNotRegisteredError`` is not recoverable by the model.

This module does NOT bind configurations (``tool_binding.py``) or run tools
(``agent_tool.py``, ``tool_executor.py``).
"""

from collections.abc import Iterable
from typing import Any

from base_harness.errors import DuplicateToolError, ToolNotRegisteredError
from base_harness.tools.tool_definition import ToolDefinition
from base_harness.types import ToolName

# ---- Registry ----


class ToolRegistry:
    """The registered tool definitions by name; immutable after construction."""

    def __init__(self, definitions: Iterable[ToolDefinition[Any, Any]]) -> None:
        definitions_by_name: dict[ToolName, ToolDefinition[Any, Any]] = {}

        for definition in definitions:
            if definition.name in definitions_by_name:
                raise DuplicateToolError(f"Tool '{definition.name}' is registered twice.")

            definitions_by_name[definition.name] = definition

        self._definitions_by_name = definitions_by_name
        self._names = tuple(sorted(definitions_by_name))

    @property
    def names(self) -> tuple[ToolName, ...]:
        """The registered tool names, sorted."""
        return self._names

    def get(self, name: str) -> ToolDefinition[Any, Any]:
        """Return the definition registered under ``name``.

        Raises:
            ToolNotRegisteredError: No tool is registered under ``name``.
        """
        definition = self._definitions_by_name.get(ToolName(name))

        if definition is None:
            raise ToolNotRegisteredError(
                f"Tool '{name}' is not registered.",
                details={"registered_tool_names": ", ".join(self._names)},
            )

        return definition
