"""System health and capability metadata."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from ..config import Settings
from ..core.models import DataClass, iso
from ..providers.registry import ProviderRegistry
from .deps import get_registry, get_settings

router = APIRouter(prefix="/api/v1", tags=["system"])


@router.get("/health")
async def health(settings: Settings = Depends(get_settings), registry: ProviderRegistry = Depends(get_registry)):
    return {
        "status": "ok",
        "app": settings.app_name,
        "version": settings.version,
        "time": iso(),
        "providers_enabled": len(registry.enabled()),
        "price_provider": registry.price_provider().id if registry.price_provider() else None,
        "database": str(settings.db_path),
        "bind": f"{settings.host}:{settings.port}",
    }


@router.get("/meta")
async def meta(settings: Settings = Depends(get_settings), registry: ProviderRegistry = Depends(get_registry)):
    return {
        "app": settings.app_name,
        "version": settings.version,
        "data_classes": [c.value for c in DataClass],
        "capabilities": {
            "company_profile": True,
            "financial_statements": True,
            "sec_filings": True,
            "insider_transactions": True,
            "economic_dashboard": True,
            "news": True,
            "screener_reference": True,
            "portfolio": True,
            "watchlists": True,
            "alerts": True,
            "quotes": registry.price_provider() is not None,
            "historical_prices": registry.price_provider() is not None,
            "market_movers": False,
            "sector_performance": False,
            "economic_calendar": False,
            "institutional_holdings_parsed": False,
        },
        "commands": ["MARKET", "NEWS", "ECON", "SCREEN", "COMPARE", "PORT", "WATCH", "SOURCES", "HELP"],
        "notes": [
            "Default sources do not provide a real-time US equity quote feed.",
            "FRED index values are end-of-day observations.",
            "Optional free-tier price providers can be enabled with environment keys.",
        ],
    }


@router.get("/config")
async def config(settings: Settings = Depends(get_settings), registry: ProviderRegistry = Depends(get_registry)):
    return {
        "host": settings.host,
        "port": settings.port,
        "cors_origin": settings.cors_origin,
        "background_tasks": settings.enable_background,
        "price_provider": registry.price_provider().id if registry.price_provider() else None,
        "optional_keys_configured": {
            "alphavantage": bool(settings.alphavantage_key),
            "finnhub": bool(settings.finnhub_key),
            "twelvedata": bool(settings.twelvedata_key),
            "bls": bool(settings.bls_key),
        },
        "ttl_seconds": settings.ttl,
    }
