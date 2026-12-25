"""The ``sqlite_query`` tool: one read-only SQL query on a configured SQLite database file.

Contract
--------
The brief's config-injection example (L14): the database path is a run-time value, so
the composition root provides the configuration object; graphs reuse this tool.

Public names:
- ``SqliteQueryArguments(HarnessDataModel)``: ``sql`` (one read-only SQL statement, not
  empty).
- ``SqliteQueryConfiguration(HarnessSettings)``: ``database_path`` (required) and
  ``max_rows`` (rows returned at most, at least 1, default 50).
- ``run_sqlite_query(arguments, configuration) -> str``:
  - opens the database read-only through a ``file:///`` URI
    (``database_path.resolve().as_uri() + "?mode=ro"``, correct on Windows and with
    spaces), sets ``SQLITE_LIMIT_ATTACHED`` to 0 (``mode=ro`` covers only the main
    database, so no ``ATTACH`` and no ``VACUUM INTO``) and closes it in ``finally``;
  - runs ``cursor.execute(sql)`` and ``cursor.fetchmany(max_rows + 1)``;
  - returns JSON ``{"columns": [...], "rows": [[...], ...], "truncated": bool}``: at
    most ``max_rows`` rows, ``truncated`` when more existed, and values JSON cannot
    hold written with ``str``.
- ``SQLITE_QUERY_TOOL``: the ``ToolDefinition`` named ``sqlite_query``.

Errors: a ``sqlite3.Error`` from the query (bad SQL, a write refused by the read-only
connection or the attach limit, more than one statement) becomes ``ToolExecutionError("SQL error:
<error>")``, which goes back to the model. Opening the database is not part of the
query: a database that cannot be opened is a setup error and propagates raw.

This module does NOT create or change databases and holds no connection between calls.
"""

import json
import sqlite3
from pathlib import Path
from typing import Final

from pydantic import Field

from base_harness.config import HarnessDataModel, HarnessSettings
from base_harness.errors import ToolExecutionError
from base_harness.tools import ToolDefinition
from base_harness.types import ToolName

# ---- Arguments and configuration ----


class SqliteQueryArguments(HarnessDataModel):
    """The model's arguments: one read-only SQL statement."""

    sql: str = Field(min_length=1, description="One read-only SQL statement.")


class SqliteQueryConfiguration(HarnessSettings):
    """The database to query and the row limit."""

    database_path: Path = Field(description="The SQLite database file.")
    max_rows: int = Field(default=50, ge=1, description="Rows returned at most.")


# ---- Function ----


def run_sqlite_query(
    arguments: SqliteQueryArguments,
    configuration: SqliteQueryConfiguration,
) -> str:
    """Run one read-only query and return its columns, rows and truncation flag as JSON.

    Raises:
        ToolExecutionError: The query raised a ``sqlite3.Error``.
    """
    connection = sqlite3.connect(
        configuration.database_path.resolve().as_uri() + "?mode=ro", uri=True
    )

    # mode=ro covers only the main database, so ATTACH or VACUUM INTO could otherwise create files.
    connection.setlimit(sqlite3.SQLITE_LIMIT_ATTACHED, 0)

    try:
        cursor = connection.cursor()
        cursor.execute(arguments.sql)
        rows = cursor.fetchmany(configuration.max_rows + 1)

        return json.dumps(
            {
                "columns": [column[0] for column in cursor.description or ()],
                "rows": [list(row) for row in rows[: configuration.max_rows]],
                "truncated": len(rows) > configuration.max_rows,
            },
            default=str,
        )

    except sqlite3.Error as error:
        raise ToolExecutionError(f"SQL error: {error}") from error

    finally:
        connection.close()


# ---- Definition ----

SQLITE_QUERY_TOOL: Final = ToolDefinition(
    name=ToolName("sqlite_query"),
    description=(
        "Run one read-only SQL query on the configured SQLite database. Use "
        "`SELECT sql FROM sqlite_master` to see the schema."
    ),
    arguments_model=SqliteQueryArguments,
    configuration_model=SqliteQueryConfiguration,
    function=run_sqlite_query,
)
