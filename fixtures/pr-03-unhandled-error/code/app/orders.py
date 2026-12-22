"""Order creation."""
from app import payments
from app.db import get_conn


def list_orders(conn, user_id: int):
    rows = conn.execute(
        "SELECT id, total_cents, status FROM orders WHERE user_id = %s ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]
