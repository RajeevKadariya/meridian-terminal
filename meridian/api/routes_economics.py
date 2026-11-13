"""Economic dashboard endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Query

from ..core.aggregator import StockAggregator
from ..providers.bls import SERIES as BLS_SERIES
from ..providers.fred import SERIES as FRED_SERIES
from ..providers.registry import ProviderRegistry
from .deps import get_aggregator, get_registry

router = APIRouter(prefix="/api/v1/economics", tags=["economics"])


@router.get("/dashboard")
async def dashboard(agg: StockAggregator = Depends(get_aggregator)):
    return await agg.economics()


@router.get("/indicators")
async def indicators(registry: ProviderRegistry = Depends(get_registry)):
    fred = registry.fred()
    bls = registry.get("bls")
    world_bank = registry.get("world_bank")
    dbnomics = registry.get("dbnomics")
    return {
        "fred": fred.catalog() if fred else [],
        "bls": bls.catalog() if bls else [],
        "world_bank": world_bank.catalog() if world_bank else [],
        "dbnomics": dbnomics.catalog() if dbnomics else [],
    }


@router.get("/series")
async def series_generic(
    provider: str = Query(pattern=r"^(fred|bls|dbnomics|world_bank|ecb)$"),
    id: str = Query(min_length=1, max_length=200),
    limit: int = Query(default=180, ge=1, le=5000),
    registry: ProviderRegistry = Depends(get_registry),
):
    if provider == "fred":
        p = registry.fred()
        if p is None:
            raise HTTPException(status_code=503, detail="FRED provider is not enabled")
        try:
            return await p.get_economic_data(id, limit=limit)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
    if provider == "bls":
        p = registry.get("bls")
        if p is None or not p.enabled:
            raise HTTPException(status_code=503, detail="BLS provider is not enabled")
        try:
            return await p.get_economic_data(id)
        except ValueError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
    if provider == "dbnomics":
        p = registry.get("dbnomics")
        if p is None or not p.enabled:
            raise HTTPException(status_code=503, detail="DBnomics provider is not enabled")
        parts = id.split("/")
        if len(parts) != 3:
            raise HTTPException(status_code=400, detail="DBnomics id must be provider/dataset/series")
        result = await p.get_series(parts[0], parts[1], parts[2])
        if result is None:
            raise HTTPException(status_code=404, detail="Series not found")
        return result
    if provider == "world_bank":
        p = registry.get("world_bank")
        if p is None or not p.enabled:
            raise HTTPException(status_code=503, detail="World Bank provider is not enabled")
        return await p.get_indicator(id)
    if provider == "ecb":
        p = registry.get("ecb")
        if p is None or not p.enabled:
            raise HTTPException(status_code=503, detail="ECB provider is not enabled")
        return await p.get_series(id, observations=limit)
    raise HTTPException(status_code=400, detail="Unknown provider")


@router.get("/series/{series_id}")
async def series_path(
    series_id: str,
    limit: int = Query(default=180, ge=1, le=5000),
    registry: ProviderRegistry = Depends(get_registry),
):
    if series_id in FRED_SERIES:
        provider = registry.fred()
        if provider is None:
            raise HTTPException(status_code=503, detail="FRED provider is not enabled")
        return await provider.get_economic_data(series_id, limit=limit)
    if series_id in BLS_SERIES:
        provider = registry.get("bls")
        if provider is None or not provider.enabled:
            raise HTTPException(status_code=503, detail="BLS provider is not enabled")
        return await provider.get_economic_data(series_id)
    raise HTTPException(status_code=404, detail=f"Unknown series id: {series_id}")


@router.get("/yield-curve")
async def yield_curve(registry: ProviderRegistry = Depends(get_registry)):
    provider = registry.get("us_treasury")
    if provider is None or not provider.enabled:
        raise HTTPException(status_code=503, detail="US Treasury provider is not enabled")
    return await provider.get_yield_curve()


@router.get("/global")
async def global_macro(registry: ProviderRegistry = Depends(get_registry)):
    world_bank = registry.get("world_bank")
    dbnomics = registry.get("dbnomics")
    ecb = registry.get("ecb")
    out = {"world_bank": [], "dbnomics": [], "ecb": []}
    if world_bank and world_bank.enabled:
        out["world_bank"] = await world_bank.get_indicator("NY.GDP.MKTP.KD.ZG")
    if dbnomics and dbnomics.enabled:
        out["dbnomics"] = await dbnomics.get_curated()
    if ecb and ecb.enabled:
        out["ecb"] = await ecb.get_curated()
    return out


@router.get("/labour")
async def labour(registry: ProviderRegistry = Depends(get_registry)):
    provider = registry.get("bls")
    if provider is None or not provider.enabled:
        raise HTTPException(status_code=503, detail="BLS provider is not enabled")
    return {"series": await provider.get_labour_dashboard()}
