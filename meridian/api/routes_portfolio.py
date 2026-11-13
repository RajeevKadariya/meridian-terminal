"""Portfolio endpoints (local-only)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..core.db import Database
from ..core.portfolio import PortfolioService
from .deps import get_db, get_portfolio_service
from .schemas import PortfolioCreate, TransactionCreate

router = APIRouter(prefix="/api/v1/portfolio", tags=["portfolio"])


@router.get("")
async def list_portfolios(svc: PortfolioService = Depends(get_portfolio_service)):
    return {"portfolios": await svc.list()}


@router.post("", status_code=201)
async def create_portfolio(payload: PortfolioCreate, db: Database = Depends(get_db)):
    try:
        return db.create_portfolio(payload.name, payload.currency)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Could not create portfolio: {exc}")


@router.get("/{pid}")
async def get_portfolio(pid: int, svc: PortfolioService = Depends(get_portfolio_service)):
    result = await svc.get(pid)
    if result is None:
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return result


@router.delete("/{pid}")
async def delete_portfolio(pid: int, db: Database = Depends(get_db)):
    if not db.delete_portfolio(pid):
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"deleted": True, "id": pid}


@router.get("/{pid}/transactions")
async def list_transactions(pid: int, db: Database = Depends(get_db)):
    if not db.query_one("SELECT id FROM portfolios WHERE id=?", (pid,)):
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return {"transactions": db.list_transactions(pid)}


@router.post("/{pid}/transactions", status_code=201)
async def add_transaction(pid: int, payload: TransactionCreate, db: Database = Depends(get_db)):
    if not db.query_one("SELECT id FROM portfolios WHERE id=?", (pid,)):
        raise HTTPException(status_code=404, detail="Portfolio not found")
    return db.add_transaction(pid, payload.model_dump())


@router.delete("/{pid}/transactions/{tid}")
async def delete_transaction(pid: int, tid: int, db: Database = Depends(get_db)):
    row = db.query_one("SELECT id FROM transactions WHERE id=? AND portfolio_id=?", (tid, pid))
    if not row:
        raise HTTPException(status_code=404, detail="Transaction not found")
    db.delete_transaction(tid)
    return {"deleted": True, "id": tid}
