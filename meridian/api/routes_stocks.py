"""Stock research endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..core.aggregator import StockAggregator
from ..core.models import DataClass, SectionStatus
from ..core.normalize import normalize_symbol
from .deps import get_aggregator, parse_groups, parse_symbols

router = APIRouter(prefix="/api/v1/stocks", tags=["stocks"])


@router.get("/search")
async def search(
    q: str = Query(min_length=1, max_length=80),
    limit: int = Query(default=20, ge=1, le=100),
    agg: StockAggregator = Depends(get_aggregator),
):
    return {"query": q, "results": await agg.search(q, limit)}


@router.get("/compare")
async def compare(
    symbols: str = Query(min_length=1, max_length=120),
    period: str = Query(default="1y"),
    agg: StockAggregator = Depends(get_aggregator),
):
    parsed = parse_symbols(symbols)
    if not parsed:
        return {"symbols": [], "companies": []}
    companies = await agg.compare(parsed, period=period)
    return {"symbols": parsed, "companies": companies}


@router.get("/{symbol}/full")
async def stock_full(
    symbol: str,
    groups: str | None = Query(default=None),
    period: str = Query(default="1y", pattern=r"^(1d|5d|1m|3m|6m|1y|2y|5y|max)$"),
    interval: str = Query(default="daily", pattern=r"^(daily|weekly|monthly)$"),
    refresh: bool = Query(default=False),
    agg: StockAggregator = Depends(get_aggregator),
):
    return await agg.full(
        symbol,
        period=period,
        interval=interval,
        groups=parse_groups(groups),
        refresh=refresh,
    )


@router.get("/{symbol}")
async def stock_profile(symbol: str, agg: StockAggregator = Depends(get_aggregator)):
    data = await agg.full(symbol, groups={"profile"})
    return {
        "symbol": data.symbol,
        "profile": data.profile,
        "status": data.sections.get("profile"),
    }


@router.get("/{symbol}/quote")
async def stock_quote(symbol: str, agg: StockAggregator = Depends(get_aggregator)):
    value, status = await agg.quote(symbol)
    return {"symbol": normalize_symbol(symbol), "quote": value, "status": status}


@router.get("/{symbol}/history")
async def stock_history(
    symbol: str,
    period: str = Query(default="1y", pattern=r"^(1d|5d|1m|3m|6m|1y|2y|5y|max)$"),
    interval: str = Query(default="daily", pattern=r"^(daily|weekly|monthly)$"),
    agg: StockAggregator = Depends(get_aggregator),
):
    value, status = await agg.history(symbol, period, interval)
    return {"symbol": normalize_symbol(symbol), "history": value, "status": status}


@router.get("/{symbol}/financials")
async def stock_financials(symbol: str, agg: StockAggregator = Depends(get_aggregator)):
    value, status = await agg.financials(symbol)
    return {"symbol": normalize_symbol(symbol), "financials": value, "status": status}


@router.get("/{symbol}/ratios")
async def stock_ratios(symbol: str, agg: StockAggregator = Depends(get_aggregator)):
    value, status = await agg.ratios(symbol)
    return {"symbol": normalize_symbol(symbol), "ratios": value, "status": status}


@router.get("/{symbol}/news")
async def stock_news(
    symbol: str,
    limit: int = Query(default=40, ge=1, le=200),
    agg: StockAggregator = Depends(get_aggregator),
):
    items, status = await agg.stock_news(symbol, limit)
    return {"symbol": normalize_symbol(symbol), "news": items, "status": status}


@router.get("/{symbol}/filings")
async def stock_filings(
    symbol: str,
    limit: int = Query(default=40, ge=1, le=200),
    agg: StockAggregator = Depends(get_aggregator),
):
    items, status = await agg.filings(symbol, limit)
    return {"symbol": normalize_symbol(symbol), "filings": items, "status": status}


@router.get("/{symbol}/insiders")
async def stock_insiders(
    symbol: str,
    limit: int = Query(default=25, ge=1, le=100),
    agg: StockAggregator = Depends(get_aggregator),
):
    items, status = await agg.insiders(symbol, limit)
    return {"symbol": normalize_symbol(symbol), "insiders": items, "status": status}


@router.get("/{symbol}/ownership")
async def stock_ownership(
    symbol: str,
    limit: int = Query(default=25, ge=1, le=100),
    agg: StockAggregator = Depends(get_aggregator),
):
    items, status = await agg.ownership(symbol, limit)
    return {
        "symbol": normalize_symbol(symbol),
        "ownership": items,
        "status": status,
        "note": "Issuer submissions only. Parsed 13F/13D/13G holdings are not implemented.",
    }


@router.get("/{symbol}/events")
async def stock_events(symbol: str, agg: StockAggregator = Depends(get_aggregator)):
    data = await agg.full(symbol, groups={"filings"})
    return {"symbol": data.symbol, "events": data.events, "status": data.sections.get("filings")}
