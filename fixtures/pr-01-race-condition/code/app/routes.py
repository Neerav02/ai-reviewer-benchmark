"""HTTP routes for the credits service."""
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
