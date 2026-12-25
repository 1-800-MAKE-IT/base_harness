"""Unit test for ``harness_graphs.sample_database``.

Contract under test
-------------------
``create_sample_database`` creates the 8 products and 48 sales; a known sale's quantity
follows the fixed formula. The eval suite's expected facts depend on these exact rows, so
the test also pins one of them: the units sold per region.

The database is a real SQLite file under ``tmp_path``.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

from harness_graphs.sample_database import create_sample_database


def test_the_sample_database_holds_the_fixed_rows(tmp_path: Path) -> None:
    path = tmp_path / "sales.sqlite"

    create_sample_database(path)

    with closing(sqlite3.connect(path)) as connection:
        products = connection.execute("SELECT * FROM products ORDER BY id").fetchall()
        sale_count = connection.execute("SELECT count(*) FROM sales").fetchone()
        february_monitors_in_east = connection.execute(
            "SELECT quantity FROM sales "
            "WHERE product_id = 7 AND region = 'east' AND sale_date = '2026-02-15'"
        ).fetchone()
        units_by_region = connection.execute(
            "SELECT region, sum(quantity) FROM sales GROUP BY region ORDER BY region"
        ).fetchall()

    assert products == [
        (1, "Desk Lamp", "lighting", 24.0),
        (2, "Floor Lamp", "lighting", 59.0),
        (3, "Office Chair", "furniture", 149.0),
        (4, "Standing Desk", "furniture", 399.0),
        (5, "Notebook", "stationery", 3.5),
        (6, "Gel Pen", "stationery", 1.5),
        (7, "Monitor", "electronics", 189.0),
        (8, "Keyboard", "electronics", 49.0),
    ]
    assert sale_count == (48,)
    assert february_monitors_in_east == ((7 * 7 + 2 * 3 + 1 * 5) % 20 + 1,)
    assert units_by_region == [("east", 156), ("north", 160), ("south", 188)]
