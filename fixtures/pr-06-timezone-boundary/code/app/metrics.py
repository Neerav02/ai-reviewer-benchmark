"""Daily metrics."""
from datetime import datetime, timedelta

from app.db import get_conn


def total_for_day(conn, day: str):
    start = datetime.strptime(day, "%Y-%m-%d")
    end = start + timedelta(days=1)
    rows = conn.execute(
        "SELECT SUM(total_cents) AS total FROM orders "
        "WHERE created_at >= %s AND created_at < %s",
        (start, end),
    ).fetchall()
    return {"day": day, "total_cents": rows[0]["total"] or 0}


def totals_by_day(conn, day: str, tz_offset_hours: int = 0):
    start = datetime.strptime(day, "%Y-%m-%d") - timedelta(hours=tz_offset_hours)
    end = start + timedelta(days=1)
    rows = conn.execute(
        "SELECT SUM(total_cents) AS total FROM orders "
        "WHERE created_at >= %s AND created_at < %s",
        (start, end),
    ).fetchall()
    return {"day": day, "total_cents": rows[0]["total"] or 0}
