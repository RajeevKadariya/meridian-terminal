"""Shared domain models and provenance helpers.

The central rule: a value is either present with provenance, or explicitly
unavailable with a reason. Nothing is fabricated.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field as PField


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def iso(dt: datetime | None = None) -> str:
    return (dt or utcnow()).astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


class DataClass(str, Enum):
    REALTIME = "realtime"
    DELAYED = "delayed"
    EOD = "eod"
    HISTORICAL = "historical"
    REGULATORY = "regulatory"
    DERIVED = "derived"
    ESTIMATED = "estimated"
    REFERENCE = "reference"
    UNAVAILABLE = "unavailable"


class Freshness(str, Enum):
    FRESH = "fresh"
    STALE = "stale"
    UNKNOWN = "unknown"


class Provenance(BaseModel):
    source_id: str
    source_name: str
    source_url: str | None = None
    retrieved_at: str = PField(default_factory=iso)
    observed_at: str | None = None
    data_class: DataClass = DataClass.UNAVAILABLE
    freshness: Freshness = Freshness.UNKNOWN
    delay_seconds: int | None = None
    transformations: list[str] = PField(default_factory=list)
    notes: str | None = None
    upstream: str | None = None


class Field(BaseModel):
    """A scalar value with provenance. `available=False` means no value."""

    value: Any | None = None
    unit: str | None = None
    currency: str | None = None
    available: bool = True
    reason: str | None = None
    data_class: DataClass = DataClass.UNAVAILABLE
    provenance: Provenance | None = None

    @classmethod
    def of(
        cls,
        value: Any,
        *,
        source_id: str,
        source_name: str,
        source_url: str | None = None,
        unit: str | None = None,
        currency: str | None = None,
        data_class: DataClass = DataClass.UNAVAILABLE,
        observed_at: str | None = None,
        retrieved_at: str | None = None,
        freshness: Freshness = Freshness.UNKNOWN,
        transformations: list[str] | None = None,
        notes: str | None = None,
        upstream: str | None = None,
        delay_seconds: int | None = None,
    ) -> "Field":
        prov = Provenance(
            source_id=source_id,
            source_name=source_name,
            source_url=source_url,
            retrieved_at=retrieved_at or iso(),
            observed_at=observed_at,
            data_class=data_class,
            freshness=freshness,
            delay_seconds=delay_seconds,
            transformations=transformations or [],
            notes=notes,
            upstream=upstream,
        )
        return cls(
            value=value,
            unit=unit,
            currency=currency,
            available=value is not None,
            reason=None if value is not None else "Source returned no value.",
            data_class=data_class,
            provenance=prov,
        )

    @classmethod
    def unavailable(
        cls,
        reason: str,
        *,
        source_id: str = "meridian",
        source_name: str = "Meridian",
        data_class: DataClass = DataClass.UNAVAILABLE,
        notes: str | None = None,
    ) -> "Field":
        return cls(
            value=None,
            available=False,
            reason=reason,
            data_class=data_class,
            provenance=Provenance(
                source_id=source_id,
                source_name=source_name,
                data_class=data_class,
                notes=notes,
            ),
        )


class ProviderError(BaseModel):
    provider: str
    message: str
    retryable: bool = False


class SectionStatus(BaseModel):
    ok: bool = True
    partial: bool = False
    data_class: DataClass = DataClass.UNAVAILABLE
    sources: list[str] = PField(default_factory=list)
    errors: list[ProviderError] = PField(default_factory=list)
    reason: str | None = None
    cached: bool = False


class CompanyProfile(BaseModel):
    symbol: str
    cik: str | None = None
    name: Field
    exchange: Field
    sector: Field
    industry: Field
    sic_code: Field
    description: Field
    headquarters: Field
    website: Field
    phone: Field
    fiscal_year_end: Field
    state_of_incorporation: Field
    lei: Field
    former_names: Field
    category: Field
    status: SectionStatus


class Quote(BaseModel):
    symbol: str
    price: Field
    change: Field
    change_percent: Field
    open: Field
    high: Field
    low: Field
    previous_close: Field
    volume: Field
    market_cap: Field
    fifty_two_week_high: Field
    fifty_two_week_low: Field
    pe_ratio: Field
    eps: Field
    beta: Field
    currency: Field
    exchange: Field
    quote_time: Field
    status: SectionStatus


class OHLCVBar(BaseModel):
    date: str
    open: float
    high: float
    low: float
    close: float
    volume: float | None = None


class IndicatorSeries(BaseModel):
    name: str
    values: list[float | None]


class HistorySeries(BaseModel):
    symbol: str
    period: str
    interval: str
    bars: list[OHLCVBar]
    indicators: dict[str, IndicatorSeries] = PField(default_factory=dict)
    status: SectionStatus


class StatementValue(BaseModel):
    period_end: str
    period_start: str | None = None
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    form: str | None = None
    value: float
    unit: str | None = None


class StatementLine(BaseModel):
    key: str
    label: str
    values: list[StatementValue]


class Statement(BaseModel):
    name: str
    lines: list[StatementLine]


class Financials(BaseModel):
    symbol: str
    currency: str | None = None
    annual: list[Statement] = PField(default_factory=list)
    quarterly: list[Statement] = PField(default_factory=list)
    periods_annual: list[str] = PField(default_factory=list)
    periods_quarterly: list[str] = PField(default_factory=list)
    status: SectionStatus


class RatioValue(BaseModel):
    key: str
    label: str
    value: Field
    formula: str | None = None


class Ratios(BaseModel):
    symbol: str
    as_of: str | None = None
    ratios: list[RatioValue]
    status: SectionStatus


class Filing(BaseModel):
    accession: str
    form: str
    filing_date: str
    report_date: str | None = None
    acceptance_datetime: str | None = None
    primary_document: str | None = None
    description: str | None = None
    items: str | None = None
    is_xbrl: bool | None = None
    url: str


class InsiderTransaction(BaseModel):
    filing_date: str
    transaction_date: str | None = None
    owner: str
    relationship: str | None = None
    security: str | None = None
    code: str | None = None
    shares: float | None = None
    price: float | None = None
    acquired_disposed: str | None = None
    shares_after: float | None = None
    url: str


class OwnershipFiling(BaseModel):
    form: str
    filing_date: str
    report_date: str | None = None
    filer: str | None = None
    url: str
    parsed_holdings: bool = False
    note: str | None = None


class NewsItem(BaseModel):
    id: str
    title: str
    url: str
    source: str
    published_at: str | None = None
    summary: str | None = None
    category: str = "markets"
    symbols: list[str] = PField(default_factory=list)


class EconomicPoint(BaseModel):
    date: str
    value: float | None


class EconomicSeries(BaseModel):
    id: str
    name: str
    units: str | None = None
    frequency: str | None = None
    source: str
    source_url: str | None = None
    data_class: DataClass = DataClass.HISTORICAL
    points: list[EconomicPoint] = PField(default_factory=list)
    status: SectionStatus


class MarketIndex(BaseModel):
    id: str
    name: str
    symbol: str
    value: Field
    change: Field
    change_percent: Field
    observed_at: str | None = None
    history: list[EconomicPoint] = PField(default_factory=list)


class MarketOverview(BaseModel):
    generated_at: str
    indices: list[MarketIndex]
    rates: list[EconomicSeries]
    fx: list[EconomicSeries]
    fx_spot: dict[str, Any] | None = None
    treasury: dict[str, Any] | None = None
    macro: list[EconomicSeries] = PField(default_factory=list)
    movers: dict[str, Any]
    sectors: dict[str, Any]
    breadth: dict[str, Any] | None = None
    calendar: dict[str, Any] | None = None
    news: list[NewsItem]
    status: dict[str, SectionStatus]
    notes: list[str] = PField(default_factory=list)


class StockFull(BaseModel):
    symbol: str
    generated_at: str
    profile: CompanyProfile | None = None
    quote: Quote | None = None
    history: HistorySeries | None = None
    financials: Financials | None = None
    ratios: Ratios | None = None
    filings: list[Filing] = PField(default_factory=list)
    insiders: list[InsiderTransaction] = PField(default_factory=list)
    ownership: list[OwnershipFiling] = PField(default_factory=list)
    news: list[NewsItem] = PField(default_factory=list)
    events: dict[str, Any] = PField(default_factory=dict)
    sections: dict[str, SectionStatus] = PField(default_factory=dict)


class SearchResult(BaseModel):
    symbol: str
    name: str
    exchange: str | None = None
    cik: str | None = None
    source: str
    score: float = 0.0


class SourceInfo(BaseModel):
    id: str
    name: str
    status: str
    enabled: bool
    auth_required: bool
    env_key: str | None = None
    data_categories: list[str] = PField(default_factory=list)
    data_class: str | None = None
    real_time: bool = False
    rate_limit: dict[str, Any] | None = None
    refresh_seconds: int | None = None
    redistribution: str | None = None
    notes: str | None = None
    docs_url: str | None = None
    terms_url: str | None = None


SortDir = Literal["asc", "desc"]
