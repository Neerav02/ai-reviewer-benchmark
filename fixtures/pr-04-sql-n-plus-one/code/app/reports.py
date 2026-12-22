"""Reporting queries."""
from app.db import get_conn


def recent_orders(conn, user_id: int, limit: int = 20):
    rows = conn.execute(
        "SELECT id, total_cents, created_at FROM orders WHERE user_id = %s "
        "ORDER BY id DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]
