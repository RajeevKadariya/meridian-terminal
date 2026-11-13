"""Finnhub optional price provider (free key required)."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from ..core.errors import ProviderError
from ..core.models import DataClass, OHLCVBar
from ..core.normalize import normalize_symbol, parse_number
from .pricing_base import PriceProvider

log = logging.getLogger("meridian.finnhub")


class FinnhubProvider(PriceProvider):
    id = "finnhub"
    name = "Finnhub"
    data_class = DataClass.DELAYED
    capabilities = frozenset({"quote", "history"})
    requires_key = True
    key_env = "FINNHUB_API_KEY"

    def _key(self) -> str:
        key = self.settings.finnhub_key
        if not key:
            raise ProviderError(self.id, "FINNHUB_API_KEY is not set", retryable=False)
        return key

    async def get_quote(self, symbol: str):
        sym = normalize_symbol(symbol)
        url = f"https://finnhub.io/api/v1/quote?symbol={sym}&token={self._key()}"
        result = await self.http.fetch(self.id, url, category="quotes", ttl_seconds=60)
        payload = json.loads(result.body)
        if not payload or payload.get("c") in (None, 0):
            raise ProviderError(self.id, "Finnhub returned no quote", retryable=True)
        ts = payload.get("t")
        observed = (
            datetime.fromtimestamp(int(ts), tz=timezone.utc).isoformat().replace("+00:00", "Z")
            if ts
            else None
        )
        values = {
            "price": parse_number(payload.get("c")),
            "change": parse_number(payload.get("d")),
            "change_percent": (parse_number(payload.get("dp")) or 0) / 100 if payload.get("dp") is not None else None,
            "high": parse_number(payload.get("h")),
            "low": parse_number(payload.get("l")),
            "open": parse_number(payload.get("o")),
            "previous_close": parse_number(payload.get("pc")),
            "quote_time": observed,
            "currency": "USD",
        }
        return self.build_quote(
            sym,
            values,
            url=url,
            observed_at=observed,
            data_class=DataClass.DELAYED,
            delay_seconds=900,
            notes="Finnhub free tier; may be delayed. Not real-time.",
        )

    async def get_historical_prices(self, symbol: str, period: str = "1y", interval: str = "daily"):
        sym = normalize_symbol(symbol)
        now = int(datetime.now(timezone.utc).timestamp())
        start = now - 60 * 60 * 24 * 365 * 6
        url = (
            f"https://finnhub.io/api/v1/stock/candle?symbol={sym}"
            f"&resolution=D&from={start}&to={now}&token={self._key()}"
        )
        result = await self.http.fetch(self.id, url, category="history", ttl_seconds=3600)
        payload = json.loads(result.body)
        if payload.get("s") == "no_data":
            bars: list[OHLCVBar] = []
        elif payload.get("s") != "ok":
            raise ProviderError(self.id, f"Finnhub candle error: {payload}", retryable=True)
        else:
            bars = []
            for i, ts in enumerate(payload.get("t", [])):
                bars.append(
                    OHLCVBar(
                        date=datetime.fromtimestamp(int(ts), tz=timezone.utc).date().isoformat(),
                        open=float(payload["o"][i]),
                        high=float(payload["h"][i]),
                        low=float(payload["l"][i]),
                        close=float(payload["c"][i]),
                        volume=float(payload["v"][i]) if payload.get("v") else None,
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
