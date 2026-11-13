"""Shared helpers for optional price providers."""

from __future__ import annotations

from typing import Any

from ..core.indicators import compute_all
from ..core.models import (
    DataClass,
    Field,
    HistorySeries,
    OHLCVBar,
    Quote,
    SectionStatus,
)
from .base import Provider

QUOTE_KEYS = [
    "price",
    "change",
    "change_percent",
    "open",
    "high",
    "low",
    "previous_close",
    "volume",
    "market_cap",
    "fifty_two_week_high",
    "fifty_two_week_low",
    "pe_ratio",
    "eps",
    "beta",
    "currency",
    "exchange",
    "quote_time",
]


class PriceProvider(Provider):
    """Base class for providers that can supply quotes and OHLCV history."""

    capabilities = frozenset({"quote", "history"})
    data_class = DataClass.DELAYED

    def build_quote(
        self,
        symbol: str,
        values: dict[str, Any],
        *,
        url: str,
        observed_at: str | None,
        data_class: DataClass,
        delay_seconds: int | None,
        notes: str | None = None,
    ) -> Quote:
        fields: dict[str, Field] = {}
        for key in QUOTE_KEYS:
            value = values.get(key)
            if value is None:
                fields[key] = self.unavailable(
                    "Field not supplied by this price provider.",
                    data_class=DataClass.UNAVAILABLE,
                )
            else:
                fields[key] = self.field(
                    value,
                    url=url,
                    observed_at=observed_at,
                    data_class=data_class,
                    delay_seconds=delay_seconds,
                    transformations=[f"provider_field:{key}"],
                    notes=notes,
                )
        return Quote(
            symbol=symbol,
            **fields,
            status=SectionStatus(
                ok=True,
                data_class=data_class,
                sources=[self.id],
                reason=notes,
            ),
        )

    def build_history(
        self,
        symbol: str,
        bars: list[OHLCVBar],
        *,
        period: str,
        interval: str,
        url: str,
        data_class: DataClass,
    ) -> HistorySeries:
        bars = sorted(bars, key=lambda b: b.date)
        return HistorySeries(
            symbol=symbol,
            period=period,
            interval=interval,
            bars=bars,
            indicators=compute_all(bars),
            status=SectionStatus(
                ok=bool(bars),
                data_class=data_class,
                sources=[self.id],
                reason=None if bars else "Provider returned no bars.",
            ),
        )

    @staticmethod
    def slice_period(bars: list[OHLCVBar], period: str) -> list[OHLCVBar]:
        lookback = {
            "1d": 2,
            "5d": 6,
            "1m": 22,
            "3m": 66,
            "6m": 126,
            "1y": 252,
            "2y": 504,
            "5y": 1260,
            "max": None,
        }.get(period, 252)
        return bars if lookback is None else bars[-lookback:]

    @staticmethod
    def resample(bars: list[OHLCVBar], interval: str) -> list[OHLCVBar]:
        if interval == "daily" or not bars:
            return bars
        buckets: dict[str, list[OHLCVBar]] = {}
        for bar in bars:
            if interval == "weekly":
                key = bar.date[:7] + "-W" + bar.date[8:10]
                # Group by ISO week for correctness.
                from datetime import date

                try:
                    y, m, d = map(int, bar.date.split("-"))
                    iso = date(y, m, d).isocalendar()
                    key = f"{iso.year}-W{iso.week:02d}"
                except ValueError:
                    key = bar.date[:7]
            elif interval == "monthly":
                key = bar.date[:7]
            else:
                key = bar.date
            buckets.setdefault(key, []).append(bar)
        out: list[OHLCVBar] = []
        for key in sorted(buckets):
            group = buckets[key]
            out.append(
                OHLCVBar(
                    date=group[-1].date,
                    open=group[0].open,
                    high=max(g.high for g in group),
                    low=min(g.low for g in group),
                    close=group[-1].close,
                    volume=sum(g.volume or 0 for g in group) or None,
                )
            )
        return out
