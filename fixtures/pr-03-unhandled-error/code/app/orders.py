"""Order creation."""
from app import payments
from app.db import get_conn


def list_orders(conn, user_id: int):
    rows = conn.execute(
        "SELECT id, total_cents, status FROM orders WHERE user_id = %s ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]


def create_order(conn, user_id: int, amount_cents: int) -> int:
    row = conn.execute(
        "INSERT INTO orders (user_id, amount_cents, status) VALUES (%s, %s, 'pending') "
        "RETURNING id",
        (user_id, amount_cents),
    ).fetchone()
    conn.commit()
    charge = payments.charge(user_id, amount_cents)
    conn.execute(
        "UPDATE orders SET status = 'paid', payment_id = %s WHERE id = %s",
        (charge["id"], row["id"]),
    )
    conn.commit()
    return row["id"]
