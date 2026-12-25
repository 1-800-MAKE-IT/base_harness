"""Unit tests for ``run_sqlite_query``, against a real SQLite file built in ``tmp_path``.

Contract under test
-------------------
- A query returns JSON ``{"columns", "rows", "truncated"}``: at most ``max_rows`` rows,
  and ``truncated`` only when more rows existed (``fetchmany(max_rows + 1)``).
- The database is opened read-only with no attached databases allowed, so an ``INSERT``
  and a ``VACUUM INTO '<file>'`` fail as ``ToolExecutionError("SQL error: ...")`` and
  leave no file behind.
- Bad SQL fails as ``ToolExecutionError("SQL error: ...")``.

The database file name holds a space, so the ``file:///`` URI quoting is exercised on
every test.
"""

import json
import sqlite3
from pathlib import Path

import pytest

from base_harness.errors import ToolExecutionError
from base_harness.tool_library import (
    SqliteQueryArguments,
    SqliteQueryConfiguration,
    run_sqlite_query,
)

# ---- Database ----


@pytest.fixture
def sales_database(tmp_path: Path) -> Path:
    database_path = tmp_path / "sales data.sqlite"
    connection = sqlite3.connect(database_path)

    try:
        connection.executescript(
            "CREATE TABLE sales (region TEXT, total REAL);"
            "INSERT INTO sales VALUES ('north', 10.5), ('south', 20.0), ('east', 7.25);"
        )
        connection.commit()
    finally:
        connection.close()

    return database_path


def configuration(database_path: Path, max_rows: int = 50) -> SqliteQueryConfiguration:
    return SqliteQueryConfiguration(database_path=database_path, max_rows=max_rows)


# ---- Tests ----


def test_rows_and_truncation(sales_database: Path) -> None:
    arguments = SqliteQueryArguments(sql="SELECT region, total FROM sales ORDER BY total")

    truncated = json.loads(run_sqlite_query(arguments, configuration(sales_database, 2)))
    complete = json.loads(run_sqlite_query(arguments, configuration(sales_database, 3)))

    assert truncated == {
        "columns": ["region", "total"],
        "rows": [["east", 7.25], ["north", 10.5]],
        "truncated": True,
    }
    assert complete == {
        "columns": ["region", "total"],
        "rows": [["east", 7.25], ["north", 10.5], ["south", 20.0]],
        "truncated": False,
    }


@pytest.mark.parametrize(
    ("sql_template", "message"),
    [
        ("INSERT INTO sales VALUES ('west', 1.0)", "attempt to write a readonly database"),
        ("VACUUM INTO '{copy_path}'", "too many attached databases"),
    ],
    ids=["insert", "vacuum_into"],
)
def test_write_fails_and_leaves_no_file(
    sales_database: Path, tmp_path: Path, sql_template: str, message: str
) -> None:
    sql = sql_template.format(copy_path=(tmp_path / "copy.sqlite").as_posix())

    with pytest.raises(ToolExecutionError, match=f"SQL error: {message}"):
        run_sqlite_query(SqliteQueryArguments(sql=sql), configuration(sales_database))

    assert list(tmp_path.iterdir()) == [sales_database]


def test_bad_sql_gives_tool_execution_error(sales_database: Path) -> None:
    arguments = SqliteQueryArguments(sql="SELEC region FROM sales")

    with pytest.raises(ToolExecutionError, match="SQL error: near"):
        run_sqlite_query(arguments, configuration(sales_database))
