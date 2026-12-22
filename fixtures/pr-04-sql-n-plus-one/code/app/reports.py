"""Reporting queries."""
from app.db import get_conn


def recent_orders(conn, user_id: int, limit: int = 20):
    rows = conn.execute(
        "SELECT id, total_cents, created_at FROM orders WHERE user_id = %s "
        "ORDER BY id DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]


def orders_with_items(conn, user_id: int):
    orders = conn.execute(
        "SELECT id, total_cents FROM orders WHERE user_id = %s ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    out = []
    for order in orders:
        items = conn.execute(
            "SELECT sku, qty FROM order_items WHERE order_id = %s", (order["id"],)
        ).fetchall()
        out.append(
            {
                "id": order["id"],
                "total_cents": order["total_cents"],
                "items": [dict(item) for item in items],
            }
        )
    return out
