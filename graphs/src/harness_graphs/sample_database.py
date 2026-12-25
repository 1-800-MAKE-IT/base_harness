"""``create_sample_database``: the small, fixed sales database the example workflow queries.

Contract
--------
``create_sample_database(path: Path) -> None`` creates a new SQLite file with two tables:
- ``products(id, name, category, unit_price)``: the 8 rows of ``PRODUCTS``;
- ``sales(id, product_id, region, sale_date, quantity)``: 48 rows, one per product,
  region and month, in that order, with a quantity from a fixed formula.

Errors: an existing file raises a raw ``FileExistsError``; nothing is overwritten.

Invariants: no randomness. The eval suite's expected facts are computed from these exact
rows, so changing a row or the formula means recomputing those facts.
"""

import sqlite3
from contextlib import closing
from pathlib import Path

PRODUCTS = (
    (1, "Desk Lamp", "lighting", 24.0),
    (2, "Floor Lamp", "lighting", 59.0),
    (3, "Office Chair", "furniture", 149.0),
    (4, "Standing Desk", "furniture", 399.0),
    (5, "Notebook", "stationery", 3.5),
    (6, "Gel Pen", "stationery", 1.5),
    (7, "Monitor", "electronics", 189.0),
    (8, "Keyboard", "electronics", 49.0),
)
REGIONS = ("north", "south", "east")
SALE_DATES = ("2026-01-15", "2026-02-15")

_SCHEMA = """
CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT, category TEXT, unit_price REAL);
CREATE TABLE sales (
    id INTEGER PRIMARY KEY,
    product_id INTEGER REFERENCES products(id),
    region TEXT,
    sale_date TEXT,
    quantity INTEGER
);
"""


def create_sample_database(path: Path) -> None:
    """Create the sample database at ``path``.

    Raises:
        FileExistsError: ``path`` already exists.
    """
    path.touch(exist_ok=False)

    sales = [
        (product[0], region, sale_date, _quantity(product[0], region_index, month_index))
        for product in PRODUCTS
        for region_index, region in enumerate(REGIONS)
        for month_index, sale_date in enumerate(SALE_DATES)
    ]

    with closing(sqlite3.connect(path)) as connection, connection:
        connection.executescript(_SCHEMA)
        connection.executemany("INSERT INTO products VALUES (?, ?, ?, ?)", PRODUCTS)
        connection.executemany(
            "INSERT INTO sales (product_id, region, sale_date, quantity) VALUES (?, ?, ?, ?)",
            sales,
        )


def _quantity(product_id: int, region_index: int, month_index: int) -> int:
    """Return the units sold: fixed, varied and between 1 and 20."""
    return (product_id * 7 + region_index * 3 + month_index * 5) % 20 + 1
