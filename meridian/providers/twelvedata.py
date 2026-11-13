"""Twelve Data optional price provider (free key required)."""

from __future__ import annotations

import json
import logging

from ..core.errors import ProviderError
from ..core.models import DataClass, OHLCVBar
from ..core.normalize import normalize_symbol, parse_number
from .pricing_base import PriceProvider

log = logging.getLogger("meridian.twelvedata")


class TwelveDataProvider(PriceProvider):
    id = "twelvedata"
    name = "Twelve Data"
    data_class = DataClass.DELAYED
    capabilities = frozenset({"quote", "history"})
    requires_key = True
    key_env = "TWELVEDATA_API_KEY"

    def _key(self) -> str:
        key = self.settings.twelvedata_key
        if not key:
            raise ProviderError(self.id, "TWELVEDATA_API_KEY is not set", retryable=False)
        return key

    async def get_quote(self, symbol: str):
        sym = normalize_symbol(symbol)
        url = f"https://api.twelvedata.com/quote?symbol={sym}&apikey={self._key()}"
        result = await self.http.fetch(self.id, url, category="quotes", ttl_seconds=60)
        payload = json.loads(result.body)
        if payload.get("status") == "error" or "code" in payload:
            raise ProviderError(self.id, str(payload.get("message", "Twelve Data error")), retryable=True)
        week = payload.get("fifty_two_week") or {}
        values = {
            "price": parse_number(payload.get("close")),
            "change": parse_number(payload.get("change")),
            "change_percent": (parse_number(payload.get("percent_change")) or 0) / 100 if payload.get("percent_change") is not None else None,
            "open": parse_number(payload.get("open")),
            "high": parse_number(payload.get("high")),
            "low": parse_number(payload.get("low")),
            "previous_close": parse_number(payload.get("previous_close")),
            "volume": parse_number(payload.get("volume")),
            "fifty_two_week_high": parse_number(week.get("high")),
            "fifty_two_week_low": parse_number(week.get("low")),
            "currency": payload.get("currency") or "USD",
            "exchange": payload.get("exchange"),
            "quote_time": payload.get("datetime"),
        }
        return self.build_quote(
            sym,
            values,
            url=url,
            observed_at=payload.get("datetime"),
            data_class=DataClass.DELAYED,
            delay_seconds=900,
            notes="Twelve Data free tier; may be delayed. Not real-time.",
        )

    async def get_historical_prices(self, symbol: str, period: str = "1y", interval: str = "daily"):
        sym = normalize_symbol(symbol)
        url = (
            f"https://api.twelvedata.com/time_series?symbol={sym}"
            f"&interval=1day&outputsize=5000&apikey={self._key()}"
        )
        result = await self.http.fetch(self.id, url, category="history", ttl_seconds=3600)
        payload = json.loads(result.body)
        if payload.get("status") == "error" or "code" in payload:
            raise ProviderError(self.id, str(payload.get("message", "Twelve Data error")), retryable=True)
        bars: list[OHLCVBar] = []
        for row in reversed(payload.get("values", [])):
            bars.append(
                OHLCVBar(
                    date=row.get("datetime"),
                    open=parse_number(row.get("open")) or 0.0,
                    high=parse_number(row.get("high")) or 0.0,
                    low=parse_number(row.get("low")) or 0.0,
                    close=parse_number(row.get("close")) or 0.0,
                    volume=parse_number(row.get("volume")),
                )
            )
        bars = self.slice_period(bars, period)
        bars = self.resample(bars, interval)
        return self.build_history(
            sym,
            bars,
            period=period,
            interval=interval,
            url=url,
            data_class=DataClass.EOD,
        )
