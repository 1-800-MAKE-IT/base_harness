"""The tool library: the tools the library ships, ready to register.

Contract
--------
The library ships one tool (L14): ``sqlite_query``, the brief's config-injection
example, which the example graph reuses.

This package defines ``LIBRARY_TOOLS``, the tuple of every shipped ``ToolDefinition``
(today only ``SQLITE_QUERY_TOOL``), for ``ToolRegistry(LIBRARY_TOOLS)``, and re-exports
exactly, from ``sqlite_query.py``: ``SqliteQueryArguments``, ``SqliteQueryConfiguration``,
``run_sqlite_query`` and ``SQLITE_QUERY_TOOL``.

Layering: layer 3, beside ``tools``, which it may import (the one same-layer import it
has); it also imports lower layers and the standard library.

This package does NOT register or bind tools: the composition root builds the registry
and provides run-time configurations such as the database path.
"""

from typing import Final

from base_harness.tool_library.sqlite_query import (
    SQLITE_QUERY_TOOL,
    SqliteQueryArguments,
    SqliteQueryConfiguration,
    run_sqlite_query,
)

LIBRARY_TOOLS: Final = (SQLITE_QUERY_TOOL,)

__all__ = [
    "LIBRARY_TOOLS",
    "SQLITE_QUERY_TOOL",
    "SqliteQueryArguments",
    "SqliteQueryConfiguration",
    "run_sqlite_query",
]
