"""Unit tests for ``run_sqlite_query``, against a real SQLite file built in ``tmp_path``.

Contract under test
-------------------
- A query returns JSON ``{"columns", "rows", "truncated"}``: at most ``max_rows`` rows,
  and ``truncated`` only when more rows existed (``fetchmany(max_rows + 1)``).
- A relative database path works, and a value JSON cannot hold is written with ``str``.
- Only a ``SELECT`` is allowed: a write, a statement that creates a file and a ``PRAGMA``
  that changes the process fail as ``ToolExecutionError("SQL error: ...")`` and leave no
  file behind.
- A missing database is a setup error: it propagates raw, and no file is created.
- SQL without a statement gives no columns and no rows.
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


def test_a_relative_path_and_a_blob_value_work(
    sales_database: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(sales_database.parent)
    arguments = SqliteQueryArguments(sql="SELECT x'41' AS value")

    result = json.loads(run_sqlite_query(arguments, configuration(Path(sales_database.name))))

    assert result["rows"] == [["b'A'"]]


@pytest.mark.parametrize(
    "sql_template",
    [
        "INSERT INTO sales VALUES ('west', 1.0)",
        "VACUUM INTO '{new_path}'",
        "ATTACH '{new_path}' AS other",
        "PRAGMA hard_heap_limit = 100000000",
        "PRAGMA temp_store_directory = 'C:/'",
    ],
    ids=["insert", "vacuum_into", "attach", "pragma_limit", "pragma_directory"],
)
def test_anything_but_a_select_is_refused(
    sales_database: Path, tmp_path: Path, sql_template: str
) -> None:
    sql = sql_template.format(new_path=(tmp_path / "copy.sqlite").as_posix())

    with pytest.raises(ToolExecutionError, match=r"SQL error: (not authorized|authorization den)"):
        run_sqlite_query(SqliteQueryArguments(sql=sql), configuration(sales_database))

    assert list(tmp_path.iterdir()) == [sales_database]


def test_bad_sql_gives_tool_execution_error(sales_database: Path) -> None:
    arguments = SqliteQueryArguments(sql="SELEC region FROM sales")

    with pytest.raises(ToolExecutionError, match="SQL error: near"):
        run_sqlite_query(arguments, configuration(sales_database))


def test_a_missing_database_raises_and_is_not_created(tmp_path: Path) -> None:
    with pytest.raises(sqlite3.OperationalError, match="unable to open"):
        run_sqlite_query(
            SqliteQueryArguments(sql="SELECT 1"), configuration(tmp_path / "missing.sqlite")
        )

    assert list(tmp_path.iterdir()) == []


def test_sql_without_a_statement_gives_an_empty_result(sales_database: Path) -> None:
    result = run_sqlite_query(SqliteQueryArguments(sql="-- a"), configuration(sales_database))

    assert json.loads(result) == {"columns": [], "rows": [], "truncated": False}
