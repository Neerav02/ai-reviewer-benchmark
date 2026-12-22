"""Invoice routes."""
from fastapi import APIRouter, Depends, HTTPException

from app.db import get_conn
from app.security import current_user

router = APIRouter()


@router.get("/me")
def me(user=Depends(current_user)):
    return {"account_id": user.account_id, "email": user.email}
