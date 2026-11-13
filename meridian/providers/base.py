"""Provider contract and shared helpers."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from ..config import Settings
from ..core.db import Database
from ..core.http import HttpClient
from ..core.models import DataClass, Field, Freshness, ProviderError, SectionStatus
from ..core.normalize import freshness


@dataclass
class SourceConfig:
    id: str
    name: str
    status: str
    base_url: str | None = None
    docs_url: str | None = None
    terms_url: str | None = None
    auth_required: bool = False
    env_key: str | None = None
    data_categories: list[str] = field(default_factory=list)
    data_class: str | None = None
    real_time: bool = False
    redistribution: str | None = None
    rate_limit: dict[str, Any] | None = None
    timeout_seconds: int | None = None
    refresh_seconds: int | None = None
    enabled: bool = False
    optional: bool = False
    notes: str | None = None
    endpoints: list[dict[str, Any]] = field(default_factory=list)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SourceConfig":
        known = {f for f in cls.__dataclass_fields__}  # type: ignore[attr-defined]
        return cls(**{k: v for k, v in raw.items() if k in known})


class Provider:
    id: str = ""
    name: str = ""
    data_class: DataClass = DataClass.UNAVAILABLE
    capabilities: frozenset[str] = frozenset()
    requires_key: bool = False
    key_env: str | None = None

    def __init__(self, http: HttpClient, settings: Settings, db: Database, config: SourceConfig):
        self.http = http
        self.settings = settings
        self.db = db
        self.config = config

    # ---- availability ----------------------------------------------------
    def has_key(self) -> bool:
        if not self.requires_key or not self.key_env:
            return True
        return bool(getattr(self.settings, self.key_env.lower(), None) or __import__("os").getenv(self.key_env))

    @property
    def enabled(self) -> bool:
        if self.config.status in {"PROHIBITED", "UNVERIFIED"}:
            return False
        return self.config.enabled or (self.config.optional and self.has_key())

    @property
    def disabled_reason(self) -> str | None:
        if self.config.status == "PROHIBITED":
            return "Source is classified PROHIBITED in the registry."
        if self.config.status == "UNVERIFIED":
            return "Source is UNVERIFIED; enable only after reviewing terms and endpoints."
        if not self.config.enabled:
            if self.config.optional and not self.has_key():
                return f"Optional provider not configured. Set {self.key_env} to enable."
            return self.config.notes or "Source is disabled in the registry."
        return None

    # ---- provenance ------------------------------------------------------
    def field(
        self,
        value: Any,
        *,
        url: str | None = None,
        observed_at: str | None = None,
        data_class: DataClass | None = None,
        unit: str | None = None,
        currency: str | None = None,
        transformations: list[str] | None = None,
        notes: str | None = None,
        upstream: str | None = None,
        delay_seconds: int | None = None,
        ttl_seconds: int | None = None,
    ) -> Field:
        dc = data_class or self.data_class
        return Field.of(
            value,
            source_id=self.id,
            source_name=self.name,
            source_url=url,
            unit=unit,
            currency=currency,
            data_class=dc,
            observed_at=observed_at,
            freshness=Freshness(freshness(observed_at, ttl_seconds)),
            transformations=transformations,
            notes=notes,
            upstream=upstream,
            delay_seconds=delay_seconds,
        )

    def unavailable(
        self,
        reason: str,
        *,
        data_class: DataClass = DataClass.UNAVAILABLE,
    ) -> Field:
        return Field.unavailable(reason, source_id=self.id, source_name=self.name, data_class=data_class)

    def status(
        self,
        *,
        ok: bool = True,
        partial: bool = False,
        reason: str | None = None,
        errors: list[ProviderError] | None = None,
        cached: bool = False,
    ) -> SectionStatus:
        return SectionStatus(
            ok=ok,
            partial=partial,
            data_class=self.data_class,
            sources=[self.id],
            errors=errors or [],
            reason=reason,
            cached=cached,
        )

    # ---- interface (optional overrides) ----------------------------------
    async def get_company_profile(self, symbol: str):  # pragma: no cover - interface
        raise NotImplementedError

    async def get_quote(self, symbol: str):  # pragma: no cover - interface
        raise NotImplementedError

    async def get_historical_prices(self, symbol: str, period: str):  # pragma: no cover
        raise NotImplementedError

    async def get_financial_statements(self, symbol: str):  # pragma: no cover
        raise NotImplementedError

    async def get_company_filings(self, symbol: str, limit: int = 40):  # pragma: no cover
        raise NotImplementedError

    async def get_insider_transactions(self, symbol: str, limit: int = 25):  # pragma: no cover
        raise NotImplementedError

    async def get_ownership(self, symbol: str, limit: int = 25):  # pragma: no cover
        raise NotImplementedError

    async def get_economic_data(self, series_id: str):  # pragma: no cover
        raise NotImplementedError

    async def get_news(self, limit: int = 50, query: str | None = None):  # pragma: no cover
        raise NotImplementedError
