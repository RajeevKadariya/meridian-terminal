"""Financial news endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query

from ..core.aggregator import StockAggregator
from ..providers.registry import ProviderRegistry
from .deps import get_aggregator, get_registry

router = APIRouter(prefix="/api/v1/news", tags=["news"])


@router.get("")
async def news(
    limit: int = Query(default=60, ge=1, le=300),
    category: str | None = Query(default=None),
    q: str | None = Query(default=None, max_length=120),
    symbol: str | None = Query(default=None, max_length=12),
    agg: StockAggregator = Depends(get_aggregator),
    registry: ProviderRegistry = Depends(get_registry),
):
    if symbol:
        items, status = await agg.stock_news(symbol, limit)
        return {"news": items, "status": status, "symbol": symbol.upper()}
    provider = registry.news()
    if provider is None:
        return {
            "news": [],
            "status": {"ok": False, "reason": "No news provider is enabled."},
        }
    try:
        items = await provider.get_news(limit=limit, query=q, category=category)
        return {
            "news": items,
            "status": {"ok": True, "sources": ["rss_news"], "reason": None},
            "note": "Headlines and short summaries only. Full articles remain with the publisher.",
        }
    except Exception as exc:
        return {"news": [], "status": {"ok": False, "reason": str(exc)}}


@router.get("/feeds")
async def feeds(registry: ProviderRegistry = Depends(get_registry)):
    provider = registry.news()
    if provider is None:
        return {"feeds": [], "enabled": False}
    return {"feeds": provider.list_feeds(), "enabled": True}
