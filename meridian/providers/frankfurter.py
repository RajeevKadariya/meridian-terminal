"""Frankfurter — ECB daily reference rates (keyless, EOD)."""

from __future__ import annotations

import json
import logging
from datetime import date, timedelta

from ..core.models import DataClass, EconomicPoint, EconomicSeries
from .base import Provider

log = logging.getLogger("meridian.frankfurter")

TARGETS = ["EUR", "GBP", "JPY", "CHF", "CAD"]
NAMES = {
    "EUR": "Euro (EUR per USD)",
    "GBP": "British pound (GBP per USD)",
    "JPY": "Japanese yen (JPY per USD)",
    "CHF": "Swiss franc (CHF per USD)",
    "CAD": "Canadian dollar (CAD per USD)",
}


class FrankfurterProvider(Provider):
    id = "frankfurter"
    name = "Frankfurter / ECB reference rates"
    data_class = DataClass.EOD
    capabilities = frozenset({"fx"})
    key_env = None

    async def get_latest(self) -> dict:
        url = f"https://api.frankfurter.app/latest?from=USD&to={','.join(TARGETS)}"
        result = await self.http.fetch(self.id, url, category="fx", ttl_seconds=21600)
        payload = json.loads(result.body)
        return {
            "date": payload.get("date"),
            "base": payload.get("base", "USD"),
            "rates": payload.get("rates", {}),
            "source": self.id,
            "source_name": self.name,
            "source_url": url,
            "data_class": DataClass.EOD.value,
            "status": self.status(ok=bool(payload.get("rates"))).model_dump(),
        }

    async def get_history(self, days: int = 90) -> list[EconomicSeries]:
        end = date.today()
        start = end - timedelta(days=days)
        url = (
            f"https://api.frankfurter.app/{start.isoformat()}..{end.isoformat()}"
            f"?from=USD&to={','.join(TARGETS)}"
        )
        result = await self.http.fetch(self.id, url, category="fx", ttl_seconds=21600)
        payload = json.loads(result.body)
        rates = payload.get("rates", {})
        by_currency: dict[str, list[EconomicPoint]] = {c: [] for c in TARGETS}
        for day, values in sorted(rates.items()):
            for currency, value in values.items():
                if currency in by_currency and value is not None:
                    by_currency[currency].append(EconomicPoint(date=day, value=float(value)))
        out: list[EconomicSeries] = []
        for currency, points in by_currency.items():
            if not points:
                continue
            out.append(
                EconomicSeries(
                    id=f"USD/{currency}",
                    name=NAMES.get(currency, currency),
                    units=f"{currency} per USD",
                    frequency="daily",
                    source=self.name,
                    source_url=url,
                    data_class=DataClass.EOD,
                    points=points,
                    status=self.status(ok=True),
                )
            )
        return out
