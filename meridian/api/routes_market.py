"""Market overview endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..core.aggregator import StockAggregator, unavailable_status
from ..core.models import DataClass, SectionStatus
from ..providers.registry import ProviderRegistry
from .deps import get_aggregator, get_registry

router = APIRouter(prefix="/api/v1/market", tags=["market"])


@router.get("/overview")
async def market_overview(agg: StockAggregator = Depends(get_aggregator)):
    return await agg.market_overview()


@router.get("/indices")
async def indices(
    agg: StockAggregator = Depends(get_aggregator),
    registry: ProviderRegistry = Depends(get_registry),
):
    fred = registry.fred()
    if fred is None:
        return {"indices": [], "status": unavailable_status("FRED provider is not enabled.", DataClass.EOD).model_dump()}
    try:
        data = await fred.get_indices()
        return {
            "indices": data,
            "status": SectionStatus(ok=True, data_class=DataClass.EOD, sources=["fred"]).model_dump(),
        }
    except Exception as exc:
        return {
            "indices": [],
            "status": SectionStatus(
                ok=False, data_class=DataClass.EOD, sources=["fred"], reason=str(exc)
            ).model_dump(),
        }


@router.get("/movers")
async def movers(registry: ProviderRegistry = Depends(get_registry)):
    price = registry.price_provider()
    return {
        "available": False,
        "reason": (
            "Gainers/losers/most-active require a broad quote feed. "
            + (
                f"A price provider ({price.id}) is configured, but broad-market scanning is not enabled in this release."
                if price
                else "Configure FINNHUB_API_KEY, TWELVEDATA_API_KEY or ALPHAVANTAGE_API_KEY to enable it."
            )
        ),
        "required_capability": "quote",
        "configured_price_provider": price.id if price else None,
    }


@router.get("/sectors")
async def sectors():
    return {
        "available": False,
        "reason": "Sector performance requires a broad quote feed plus a sector classification feed, which the default keyless sources do not provide.",
        "required_capability": "quote + sector_feed",
    }


@router.get("/breadth")
async def breadth():
    return {
        "available": False,
        "reason": "Market breadth (advancers/decliners, new highs/lows) requires a broad quote feed.",
    }


@router.get("/calendar")
async def calendar():
    return {
        "available": False,
        "reason": "A reliable keyless economic calendar is not available from the approved sources. FRED release dates require an API key.",
    }


@router.get("/treasury")
async def treasury(registry: ProviderRegistry = Depends(get_registry)):
    provider = registry.get("us_treasury")
    if provider is None or not provider.enabled:
        return {"available": False, "reason": "US Treasury provider is not enabled."}
    try:
        return await provider.get_yield_curve()
    except Exception as exc:
        return {"available": False, "reason": str(exc)}


@router.get("/fx")
async def fx(registry: ProviderRegistry = Depends(get_registry)):
    provider = registry.get("frankfurter")
    if provider is None or not provider.enabled:
        return {"available": False, "reason": "Frankfurter provider is not enabled."}
    try:
        latest = await provider.get_latest()
        history = await provider.get_history(90)
        return {"latest": latest, "history": history}
    except Exception as exc:
        return {"available": False, "reason": str(exc)}
