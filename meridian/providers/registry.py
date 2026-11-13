"""Provider registry loaded from the machine-readable source registry."""

from __future__ import annotations

import json
import logging
import os
from typing import Any

from ..config import Settings
from ..core.db import Database
from ..core.http import HttpClient
from ..core.rate_limit import rate_limiter
from .alphavantage import AlphaVantageProvider
from .base import Provider, SourceConfig
from .bls import BlsProvider
from .dbnomics import DbnomicsProvider
from .ecb import EcbProvider
from .finnhub import FinnhubProvider
from .fred import FredProvider
from .nasdaq_trader import NasdaqTraderProvider
from .rss_news import RssNewsProvider
from .sec_edgar import SecEdgarProvider
from .treasury import TreasuryProvider
from .twelvedata import TwelveDataProvider
from .world_bank import WorldBankProvider

log = logging.getLogger("meridian.registry")

PROVIDER_CLASSES: dict[str, type[Provider]] = {
    "sec_edgar": SecEdgarProvider,
    "nasdaq_trader": NasdaqTraderProvider,
    "fred": FredProvider,
    "world_bank": WorldBankProvider,
    "dbnomics": DbnomicsProvider,
    "bls": BlsProvider,
    "us_treasury": TreasuryProvider,
    "ecb": EcbProvider,
    "rss_news": RssNewsProvider,
    "alphavantage": AlphaVantageProvider,
    "finnhub": FinnhubProvider,
    "twelvedata": TwelveDataProvider,
}

# Imported late to keep the mapping readable; Frankfurter lives in its own module.
from .frankfurter import FrankfurterProvider  # noqa: E402

PROVIDER_CLASSES["frankfurter"] = FrankfurterProvider


class ProviderRegistry:
    def __init__(self, settings: Settings, http: HttpClient, db: Database):
        self.settings = settings
        self.http = http
        self.db = db
        self.configs: dict[str, SourceConfig] = {}
        self.providers: dict[str, Provider] = {}
        self._load()

    def _load(self) -> None:
        raw = json.loads(self.settings.sources_path.read_text(encoding="utf-8"))
        for item in raw.get("sources", []):
            cfg = SourceConfig.from_dict(item)
            if cfg.status in {"PROHIBITED", "UNVERIFIED"} and cfg.enabled:
                log.warning("Registry entry %s is %s; forcing disabled.", cfg.id, cfg.status)
                cfg.enabled = False
            self.configs[cfg.id] = cfg
            cls = PROVIDER_CLASSES.get(cfg.id)
            if cls is None:
                continue
            provider = cls(self.http, self.settings, self.db, cfg)
            self.providers[cfg.id] = provider
            if cfg.rate_limit:
                rate_limiter.configure(
                    cfg.id,
                    int(cfg.rate_limit.get("requests", 1)),
                    float(cfg.rate_limit.get("per_seconds", 1)),
                )

    # ---- lookup ----------------------------------------------------------
    def get(self, provider_id: str) -> Provider | None:
        return self.providers.get(provider_id)

    def enabled(self) -> list[Provider]:
        return [p for p in self.providers.values() if p.enabled]

    def by_capability(self, capability: str, *, include_disabled: bool = False) -> list[Provider]:
        providers = self.providers.values() if include_disabled else self.enabled()
        return [p for p in providers if capability in p.capabilities]

    def price_provider(self) -> Provider | None:
        override = os.getenv("MERIDIAN_PRICE_PROVIDER", "").strip()
        if override:
            provider = self.providers.get(override)
            if provider and provider.enabled and "quote" in provider.capabilities:
                return provider
        priority = ["finnhub", "twelvedata", "alphavantage"]
        for pid in priority:
            provider = self.providers.get(pid)
            if provider and provider.enabled and "quote" in provider.capabilities:
                return provider
        return None

    def sec(self) -> SecEdgarProvider | None:
        provider = self.providers.get("sec_edgar")
        return provider if isinstance(provider, SecEdgarProvider) and provider.enabled else None

    def nasdaq(self) -> NasdaqTraderProvider | None:
        provider = self.providers.get("nasdaq_trader")
        return provider if isinstance(provider, NasdaqTraderProvider) and provider.enabled else None

    def fred(self) -> FredProvider | None:
        provider = self.providers.get("fred")
        return provider if isinstance(provider, FredProvider) and provider.enabled else None

    def news(self) -> RssNewsProvider | None:
        provider = self.providers.get("rss_news")
        return provider if isinstance(provider, RssNewsProvider) and provider.enabled else None

    # ---- source reporting ------------------------------------------------
    def source_info(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for cfg in sorted(self.configs.values(), key=lambda c: c.id):
            provider = self.providers.get(cfg.id)
            enabled = bool(provider and provider.enabled)
            out.append(
                {
                    "id": cfg.id,
                    "name": cfg.name,
                    "status": cfg.status,
                    "enabled": enabled,
                    "auth_required": cfg.auth_required,
                    "env_key": cfg.env_key,
                    "data_categories": cfg.data_categories,
                    "data_class": cfg.data_class,
                    "real_time": cfg.real_time,
                    "rate_limit": cfg.rate_limit,
                    "refresh_seconds": cfg.refresh_seconds,
                    "redistribution": cfg.redistribution,
                    "notes": provider.disabled_reason if provider and not enabled else cfg.notes,
                    "docs_url": cfg.docs_url,
                    "terms_url": cfg.terms_url,
                }
            )
        return out

    def status(self) -> list[dict[str, Any]]:
        health = {row["provider"]: row for row in self.db.provider_health()}
        out: list[dict[str, Any]] = []
        for cfg in sorted(self.configs.values(), key=lambda c: c.id):
            provider = self.providers.get(cfg.id)
            h = health.get(cfg.id, {})
            out.append(
                {
                    "id": cfg.id,
                    "name": cfg.name,
                    "status": cfg.status,
                    "enabled": bool(provider and provider.enabled),
                    "configured": bool(provider),
                    "last_ok": h.get("last_ok"),
                    "last_error": h.get("last_error"),
                    "last_error_at": h.get("last_error_at"),
                    "success_count": h.get("success_count", 0),
                    "error_count": h.get("error_count", 0),
                }
            )
        return out

    def assert_no_prohibited_enabled(self) -> None:
        for cfg in self.configs.values():
            if cfg.enabled and cfg.status in {"PROHIBITED", "UNVERIFIED"}:
                raise RuntimeError(f"Registry violation: {cfg.id} is {cfg.status} but enabled.")
