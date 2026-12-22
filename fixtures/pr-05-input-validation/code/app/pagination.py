"""Pagination helpers."""
import math

from app.db import get_conn


def product_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"]


def first_page(conn, page_size: int = 20):
    rows = conn.execute(
        "SELECT id, name FROM products ORDER BY id LIMIT %s", (page_size,)
    ).fetchall()
    return {"rows": [dict(row) for row in rows], "page": 1}
