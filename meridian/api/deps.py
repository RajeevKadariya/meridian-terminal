"""FastAPI dependencies."""

from __future__ import annotations

from fastapi import Request

from ..config import Settings
from ..core.aggregator import StockAggregator
from ..core.alerts import AlertService
from ..core.cache import Cache
from ..core.db import Database
from ..core.portfolio import PortfolioService
from ..providers.registry import ProviderRegistry


def get_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_cache(request: Request) -> Cache:
    return request.app.state.cache


def get_registry(request: Request) -> ProviderRegistry:
    return request.app.state.registry


def get_aggregator(request: Request) -> StockAggregator:
    return request.app.state.aggregator


def get_portfolio_service(request: Request) -> PortfolioService:
    return request.app.state.portfolio_service


def get_alert_service(request: Request) -> AlertService:
    return request.app.state.alert_service


def parse_groups(raw: str | None) -> set[str] | None:
    if not raw:
        return None
    groups = {g.strip() for g in raw.split(",") if g.strip()}
    return groups or None


def parse_symbols(raw: str) -> list[str]:
    return [s.strip().upper() for s in raw.split(",") if s.strip()]
