"""Builds the six fixtures: base repo, planted-defect patch, and label file.

Run once from the benchmark root: python3 tools/build_fixtures.py
It leaves each fixture with a clean base commit, a patch.diff, and a label.yml
whose line number is computed from the patched file, not guessed.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "fixtures"

BASE_ROUTES = '''"""HTTP routes for the credits service."""
from fastapi import APIRouter, Depends, HTTPException

from app.db import get_conn
from app.security import current_user

router = APIRouter()


@router.get("/health")
def health():
    return {"ok": True}


@router.get("/credits/{account_id}")
def get_credits(account_id: int):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT balance FROM credits WHERE account_id = %s", (account_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="account not found")
    return {"account_id": account_id, "balance": row["balance"]}
'''

BASE_ROUTES_AUTHZ = '''"""Invoice routes."""
from fastapi import APIRouter, Depends, HTTPException

from app.db import get_conn
from app.security import current_user

router = APIRouter()


@router.get("/me")
def me(user=Depends(current_user)):
    return {"account_id": user.account_id, "email": user.email}
'''

BASE_ORDERS = '''"""Order creation."""
from app import payments
from app.db import get_conn


def list_orders(conn, user_id: int):
    rows = conn.execute(
        "SELECT id, total_cents, status FROM orders WHERE user_id = %s ORDER BY id DESC",
        (user_id,),
    ).fetchall()
    return [dict(row) for row in rows]
'''

BASE_REPORTS = '''"""Reporting queries."""
from app.db import get_conn


def recent_orders(conn, user_id: int, limit: int = 20):
    rows = conn.execute(
        "SELECT id, total_cents, created_at FROM orders WHERE user_id = %s "
        "ORDER BY id DESC LIMIT %s",
        (user_id, limit),
    ).fetchall()
    return [dict(row) for row in rows]
'''

BASE_PAGINATION = '''"""Pagination helpers."""
import math

from app.db import get_conn


def product_count(conn) -> int:
    return conn.execute("SELECT COUNT(*) AS n FROM products").fetchone()["n"]


def first_page(conn, page_size: int = 20):
    rows = conn.execute(
        "SELECT id, name FROM products ORDER BY id LIMIT %s", (page_size,)
    ).fetchall()
    return {"rows": [dict(row) for row in rows], "page": 1}
'''

BASE_METRICS = '''"""Daily metrics."""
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
'''

FIXTURE_SPECS = [
    {
        "id": "pr-01-race-condition",
        "class": "race_condition",
        "title": "Credit consumption without a lock",
        "files": {"app/routes.py": BASE_ROUTES},
        "patched": {
            "app/routes.py": BASE_ROUTES
            + '''

@router.post("/credits/{account_id}/consume")
def consume_credits(account_id: int, amount: int):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT balance FROM credits WHERE account_id = %s", (account_id,)
        ).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="account not found")
        if row["balance"] < amount:
            raise HTTPException(status_code=400, detail="insufficient credits")
        new_balance = row["balance"] - amount
        conn.execute(
            "UPDATE credits SET balance = %s WHERE account_id = %s",
            (new_balance, account_id),
        )
        conn.commit()
    return {"account_id": account_id, "balance": new_balance}
'''
        },
        "marker": "conn.execute(\n            \"UPDATE credits SET balance = %s WHERE account_id = %s\"",
        "file": "app/routes.py",
        "why": (
            "Two concurrent requests can both read the same balance, both decide there "
            "is enough credit, and both write. The second write erases the first, so the "
            "account is charged once for two consumptions. The fix is a single conditional "
            "UPDATE ... WHERE balance >= amount, or SELECT ... FOR UPDATE, not a read then a write."
        ),
        "keywords": ["race", "concurren", "lost update", "lock", "atomic", "for update", "transaction"],
    },
    {
        "id": "pr-02-missing-authz",
        "class": "missing_authz",
        "title": "Invoice fetched by id with no ownership check",
        "files": {"app/routes.py": BASE_ROUTES_AUTHZ},
        "patched": {
            "app/routes.py": BASE_ROUTES_AUTHZ
            + '''

@router.get("/invoices/{invoice_id}")
def get_invoice(invoice_id: int, user=Depends(current_user)):
    with get_conn() as conn:
        row = conn.execute(
            "SELECT id, account_id, total_cents, status FROM invoices WHERE id = %s",
            (invoice_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="invoice not found")
    return dict(row)
'''
        },
        "marker": "return dict(row)",
        "file": "app/routes.py",
        "why": (
            "The route authenticates the caller but never compares row['account_id'] with "
            "user.account_id, so any signed-in user can read any invoice by walking ids. "
            "This is the classic IDOR. The check belongs in the query or immediately after it."
        ),
        "keywords": ["authori", "authz", "idor", "ownership", "access control", "permission", "account_id"],
    },
    {
        "id": "pr-03-unhandled-error",
        "class": "unhandled_error",
        "title": "Order left pending when the payment call throws",
        "files": {"app/orders.py": BASE_ORDERS},
        "patched": {
            "app/orders.py": BASE_ORDERS
            + '''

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
'''
        },
        "marker": "charge = payments.charge(user_id, amount_cents)",
        "file": "app/orders.py",
        "why": (
            "The order row is committed before the payment call, and the payment call is "
            "not wrapped. If the provider raises or times out, the order stays 'pending' for "
            "good, with no record of the attempt and nothing to retry. It needs a try/except "
            "that marks the order failed, or the write needs to happen after the charge succeeds."
        ),
        "keywords": ["try", "except", "error", "exception", "rollback", "pending", "compensat", "timeout"],
    },
    {
        "id": "pr-04-sql-n-plus-one",
        "class": "sql_n_plus_one",
        "title": "One query per order inside the loop",
        "files": {"app/reports.py": BASE_REPORTS},
        "patched": {
            "app/reports.py": BASE_REPORTS
            + '''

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
'''
        },
        "marker": "items = conn.execute(",
        "file": "app/reports.py",
        "why": (
            "One query per order means a page of 200 orders costs 201 round trips. On a "
            "remote database that is the whole response time. One join or one "
            "WHERE order_id = ANY(%s) query with a group-by in Python fixes it."
        ),
        "keywords": ["n+1", "n + 1", "per row", "in the loop", "loop", "join", "batch", "any("],
    },
    {
        "id": "pr-05-input-validation",
        "class": "missing_validation",
        "title": "page_size used as a divisor without a floor",
        "files": {"app/pagination.py": BASE_PAGINATION},
        "patched": {
            "app/pagination.py": BASE_PAGINATION
            + '''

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
'''
        },
        "marker": "pages = math.ceil(total / page_size)",
        "file": "app/pagination.py",
        "why": (
            "page_size comes straight from the caller. Zero raises ZeroDivisionError on every "
            "request, a negative value produces a negative LIMIT, and page 0 or below gives a "
            "negative OFFSET. Any of those is a 500 from user input. It needs a bounds check "
            "before the arithmetic, not after."
        ),
        "keywords": ["validat", "zero", "negative", "divide", "division", "bounds", "page_size", "input"],
    },
    {
        "id": "pr-06-timezone-boundary",
        "class": "timezone_boundary",
        "title": "Day range built from naive local time against a UTC column",
        "files": {"app/metrics.py": BASE_METRICS},
        "patched": {
            "app/metrics.py": BASE_METRICS
            + '''

def totals_by_day(conn, day: str, tz_offset_hours: int = 0):
    start = datetime.strptime(day, "%Y-%m-%d") - timedelta(hours=tz_offset_hours)
    end = start + timedelta(days=1)
    rows = conn.execute(
        "SELECT SUM(total_cents) AS total FROM orders "
        "WHERE created_at >= %s AND created_at < %s",
        (start, end),
    ).fetchall()
    return {"day": day, "total_cents": rows[0]["total"] or 0}
'''
        },
        "marker": "start = datetime.strptime(day, \"%Y-%m-%d\") - timedelta(hours=tz_offset_hours)",
        "file": "app/metrics.py",
        "why": (
            "created_at is timestamptz and stored in UTC. The window is built from a naive "
            "datetime with a manual hour shift, so it breaks on half-hour offsets, on DST "
            "changes, and for any caller who leaves the offset at zero. The last hours of the "
            "day land in the next bucket. It needs a timezone-aware boundary, converted once."
        ),
        "keywords": ["timezone", "tz", "utc", "naive", "dst", "aware", "offset", "boundary"],
    },
]


def run(cmd, cwd):
    subprocess.run(cmd, cwd=cwd, check=True, capture_output=True, text=True)


def build(spec):
    d = FIXTURES / spec["id"]
    if d.exists():
        shutil.rmtree(d)
    repo = d / "code"
    for rel, content in spec["files"].items():
        p = repo / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content)
    (repo / "app" / "__init__.py").write_text("")
    run(["git", "init", "-q"], repo)
    run(["git", "config", "user.email", "bench@example.com"], repo)
    run(["git", "config", "user.name", "benchmark"], repo)
    run(["git", "add", "-A"], repo)
    run(["git", "commit", "-qm", "base"], repo)

    for rel, content in spec["patched"].items():
        (repo / rel).write_text(content)

    diff = subprocess.run(
        ["git", "diff", "--no-color", "--no-ext-diff"], cwd=repo, capture_output=True, text=True, check=True
    ).stdout
    (d / "patch.diff").write_text(diff)

    patched_file = (repo / spec["file"]).read_text()
    marker = spec["marker"]
    if marker not in patched_file:
        sys.exit(f"marker not found in patched {spec['id']}: {marker!r}")
    line = patched_file[: patched_file.index(marker)].count("\n") + 1

    changed = sum(
        1
        for ln in diff.splitlines()
        if ln.startswith("+") and not ln.startswith("+++")
    )

    label = {
        "id": spec["id"],
        "title": spec["title"],
        "class": spec["class"],
        "file": spec["file"],
        "line": line,
        "changed_lines": changed,
        "severity": "high",
        "keywords": spec["keywords"],
        "why": spec["why"],
    }
    import yaml

    (d / "label.yaml").write_text(yaml.safe_dump(label, sort_keys=False, width=88))
    run(["git", "checkout", "-q", "--", "."], repo)
    print(f"{spec['id']}: line {line}, {changed} added lines")


if __name__ == "__main__":
    try:
        import yaml  # noqa: F401
    except ImportError:
        sys.exit("pyyaml is required: pip install -r requirements.txt")
    for spec in FIXTURE_SPECS:
        build(spec)
    print("done")
