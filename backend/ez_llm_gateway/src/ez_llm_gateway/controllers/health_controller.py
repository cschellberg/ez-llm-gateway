"""Health endpoint: reports service and database status."""
from fastapi import APIRouter

from ez_llm_gateway.db import check_connection

router = APIRouter(tags=["health"])


@router.get("/health")
def health() -> dict:
    try:
        db_ok = check_connection()
    except Exception:
        db_ok = False
    return {"status": "ok" if db_ok else "degraded", "database": db_ok}
