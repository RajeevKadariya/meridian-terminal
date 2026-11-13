"""Source registry, provider health and cache endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ..core.cache import Cache
from ..providers.registry import ProviderRegistry
from .deps import get_cache, get_registry

router = APIRouter(prefix="/api/v1", tags=["sources"])


@router.get("/sources")
async def sources(registry: ProviderRegistry = Depends(get_registry)):
    return {
        "sources": registry.source_info(),
        "policy": {
            "only_enabled_sources_are_used": True,
            "prohibited_or_unverified_sources_are_forced_disabled": True,
            "public_reachability_is_not_a_licence": True,
        },
    }


@router.get("/sources/status")
async def sources_status(
    registry: ProviderRegistry = Depends(get_registry),
    cache: Cache = Depends(get_cache),
):
    return {
        "sources": registry.status(),
        "cache": cache.stats(),
        "price_provider": registry.price_provider().id if registry.price_provider() else None,
    }


@router.get("/sources/{source_id}")
async def source_detail(source_id: str, registry: ProviderRegistry = Depends(get_registry)):
    for item in registry.source_info():
        if item["id"] == source_id:
            return item
    raise HTTPException(status_code=404, detail="Source not found")


@router.get("/cache/stats")
async def cache_stats(cache: Cache = Depends(get_cache)):
    return cache.stats()


@router.post("/cache/clear")
async def cache_clear(
    provider: str | None = Query(default=None),
    cache: Cache = Depends(get_cache),
):
    removed = cache.clear(provider)
    return {"cleared": removed, "provider": provider}
