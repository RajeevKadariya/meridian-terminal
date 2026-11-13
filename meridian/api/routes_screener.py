"""Stock screener and saved screens."""

from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException, Query

from ..core.aggregator import StockAggregator
from ..core.db import Database
from .deps import get_aggregator, get_db
from .schemas import SavedScreenCreate

router = APIRouter(prefix="/api/v1/screener", tags=["screener"])


@router.get("")
async def screen(
    q: str | None = Query(default=None, max_length=60),
    exchange: str | None = Query(default=None, max_length=20),
    etf: bool | None = Query(default=None),
    include_test: bool = Query(default=False),
    sort: str = Query(default="symbol", pattern=r"^(symbol|name|exchange|etf)$"),
    direction: str = Query(default="asc", pattern=r"^(asc|desc)$"),
    limit: int = Query(default=50, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    enrich: bool = Query(default=False),
    enrich_limit: int = Query(default=25, ge=1, le=50),
    agg: StockAggregator = Depends(get_aggregator),
):
    return await agg.screener(
        q=q,
        exchange=exchange,
        etf=etf,
        include_test=include_test,
        sort=sort,
        direction=direction,
        limit=limit,
        offset=offset,
        enrich=enrich,
        enrich_limit=enrich_limit,
    )


@router.get("/saved")
async def list_saved(db: Database = Depends(get_db)):
    rows = db.list_screens()
    for row in rows:
        try:
            row["criteria"] = json.loads(row["criteria"])
        except (TypeError, ValueError):
            pass
    return {"screens": rows}


@router.post("/saved", status_code=201)
async def save_screen(payload: SavedScreenCreate, db: Database = Depends(get_db)):
    return db.save_screen(payload.name, json.dumps(payload.criteria))


@router.delete("/saved/{sid}")
async def delete_saved(sid: int, db: Database = Depends(get_db)):
    if not db.delete_screen(sid):
        raise HTTPException(status_code=404, detail="Saved screen not found")
    return {"deleted": True, "id": sid}
