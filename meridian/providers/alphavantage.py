"""Alpha Vantage optional price provider (free key required)."""

from __future__ import annotations

import json
import logging

from ..core.errors import ProviderError
from ..core.models import DataClass, OHLCVBar
from ..core.normalize import normalize_symbol, parse_number
from .pricing_base import PriceProvider

log = logging.getLogger("meridian.alphavantage")


class AlphaVantageProvider(PriceProvider):
    id = "alphavantage"
    name = "Alpha Vantage"
    data_class = DataClass.DELAYED
    capabilities = frozenset({"quote", "history"})
    requires_key = True
    key_env = "ALPHAVANTAGE_API_KEY"

    def _key(self) -> str:
        key = self.settings.alphavantage_key
        if not key:
            raise ProviderError(self.id, "ALPHAVANTAGE_API_KEY is not set", retryable=False)
        return key

    async def get_quote(self, symbol: str):
        sym = normalize_symbol(symbol)
        url = (
            "https://www.alphavantage.co/query?function=GLOBAL_QUOTE"
            f"&symbol={sym}&apikey={self._key()}"
        )
        result = await self.http.fetch(self.id, url, category="quotes", ttl_seconds=60)
        payload = json.loads(result.body)
        if "Note" in payload or "Information" in payload:
            raise ProviderError(self.id, str(payload.get("Note") or payload.get("Information")), retryable=True)
        q = payload.get("Global Quote") or {}
        if not q:
            raise ProviderError(self.id, "Alpha Vantage returned no quote", retryable=True)
        change_pct = parse_number(str(q.get("10. change percent", "")).replace("%", ""))
        values = {
            "price": parse_number(q.get("05. price")),
            "change": parse_number(q.get("09. change")),
            "change_percent": change_pct / 100 if change_pct is not None else None,
            "open": parse_number(q.get("02. open")),
            "high": parse_number(q.get("03. high")),
            "low": parse_number(q.get("04. low")),
            "previous_close": parse_number(q.get("08. previous close")),
            "volume": parse_number(q.get("06. volume")),
            "quote_time": q.get("07. latest trading day"),
            "currency": "USD",
        }
        return self.build_quote(
            sym,
            values,
            url=url,
            observed_at=q.get("07. latest trading day"),
            data_class=DataClass.DELAYED,
            delay_seconds=900,
            notes="Alpha Vantage free tier; may be delayed. Not real-time.",
        )

    async def get_historical_prices(self, symbol: str, period: str = "1y", interval: str = "daily"):
        sym = normalize_symbol(symbol)
        url = (
            "https://www.alphavantage.co/query?function=TIME_SERIES_DAILY_ADJUSTED"
            f"&symbol={sym}&outputsize=full&apikey={self._key()}"
        )
        result = await self.http.fetch(self.id, url, category="history", ttl_seconds=3600)
        payload = json.loads(result.body)
        if "Note" in payload or "Information" in payload:
            raise ProviderError(self.id, str(payload.get("Note") or payload.get("Information")), retryable=True)
        series = payload.get("Time Series (Daily)") or {}
        bars: list[OHLCVBar] = []
        for day, row in sorted(series.items()):
            bars.append(
                OHLCVBar(
                    date=day,
                    open=parse_number(row.get("1. open")) or 0.0,
                    high=parse_number(row.get("2. high")) or 0.0,
                    low=parse_number(row.get("3. low")) or 0.0,
                    close=parse_number(row.get("4. close")) or 0.0,
                    volume=parse_number(row.get("6. volume")),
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
