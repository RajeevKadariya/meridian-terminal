"""Watchlist and local alert endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException

from ..core.alerts import AlertService
from ..core.db import Database
from .deps import get_alert_service, get_db
from .schemas import AlertCreate, WatchlistCreate, WatchlistItemCreate

router = APIRouter(prefix="/api/v1", tags=["watchlists"])


@router.get("/watchlists")
async def list_watchlists(db: Database = Depends(get_db)):
    return {"watchlists": db.list_watchlists()}


@router.post("/watchlists", status_code=201)
async def create_watchlist(payload: WatchlistCreate, db: Database = Depends(get_db)):
    try:
        return db.create_watchlist(payload.name)
    except Exception as exc:
        raise HTTPException(status_code=409, detail=f"Could not create watchlist: {exc}")


@router.delete("/watchlists/{wid}")
async def delete_watchlist(wid: int, db: Database = Depends(get_db)):
    if not db.delete_watchlist(wid):
        raise HTTPException(status_code=404, detail="Watchlist not found")
    return {"deleted": True, "id": wid}


@router.post("/watchlists/{wid}/items", status_code=201)
async def add_watchlist_item(wid: int, payload: WatchlistItemCreate, db: Database = Depends(get_db)):
    if not db.query_one("SELECT id FROM watchlists WHERE id=?", (wid,)):
        raise HTTPException(status_code=404, detail="Watchlist not found")
    db.add_watchlist_item(wid, payload.symbol, payload.note)
    return {"added": True, "watchlist_id": wid, "symbol": payload.symbol.upper()}


@router.delete("/watchlists/{wid}/items/{symbol}")
async def remove_watchlist_item(wid: int, symbol: str, db: Database = Depends(get_db)):
    if not db.remove_watchlist_item(wid, symbol):
        raise HTTPException(status_code=404, detail="Item not found")
    return {"deleted": True, "watchlist_id": wid, "symbol": symbol.upper()}


@router.get("/alerts")
async def list_alerts(db: Database = Depends(get_db)):
    return {"alerts": db.list_alerts()}


@router.post("/alerts", status_code=201)
async def create_alert(payload: AlertCreate, db: Database = Depends(get_db)):
    return db.create_alert(payload.model_dump())


@router.delete("/alerts/{aid}")
async def delete_alert(aid: int, db: Database = Depends(get_db)):
    if not db.delete_alert(aid):
        raise HTTPException(status_code=404, detail="Alert not found")
    return {"deleted": True, "id": aid}


@router.post("/alerts/evaluate")
async def evaluate_alerts(svc: AlertService = Depends(get_alert_service)):
    return await svc.evaluate()
