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


def paginate(conn, page_size: int, page: int):
    offset = (page - 1) * page_size
    rows = conn.execute(
        "SELECT id, name FROM products ORDER BY id LIMIT %s OFFSET %s",
        (page_size, offset),
    ).fetchall()
    total = product_count(conn)
    pages = math.ceil(total / page_size)
    return {
        "rows": [dict(row) for row in rows],
        "page": page,
        "pages": pages,
        "page_size": page_size,
    }
