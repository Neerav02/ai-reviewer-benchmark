"""Invoice routes."""
from fastapi import APIRouter, Depends, HTTPException

from app.db import get_conn
from app.security import current_user

router = APIRouter()


@router.get("/me")
def me(user=Depends(current_user)):
    return {"account_id": user.account_id, "email": user.email}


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
