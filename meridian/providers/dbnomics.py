"""DBnomics — keyless access to IMF and other statistical datasets."""

from __future__ import annotations

import json
import logging

from ..core.models import DataClass, EconomicPoint, EconomicSeries
from ..core.normalize import parse_number
from .base import Provider

log = logging.getLogger("meridian.dbnomics")

# Pinned dataset versions. DBnomics dataset codes include a vintage; update the
# constant (or set MERIDIAN_DBNOMICS_WEO) when a newer vintage is published.
WEO_DATASET = "WEO:2024-10"

CURATED = [
    ("IMF", WEO_DATASET, "USA.NGDP_RPCH", "United States — real GDP growth (IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "USA.PCPIPCH", "United States — inflation (IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "USA.LUR", "United States — unemployment rate (IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "USA.BCA_NGDPD", "United States — current account (% of GDP, IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "CHN.NGDP_RPCH", "China — real GDP growth (IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "DEU.NGDP_RPCH", "Germany — real GDP growth (IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "JPN.NGDP_RPCH", "Japan — real GDP growth (IMF WEO)", "percent"),
    ("IMF", WEO_DATASET, "IND.NGDP_RPCH", "India — real GDP growth (IMF WEO)", "percent"),
]


class DbnomicsProvider(Provider):
    id = "dbnomics"
    name = "DBnomics"
    data_class = DataClass.HISTORICAL
    capabilities = frozenset({"global_macro"})
    key_env = None

    async def get_series(self, provider: str, dataset: str, series: str) -> EconomicSeries | None:
        url = (
            f"https://api.db.nomics.world/v22/series/{provider}/{dataset}/{series}"
            "?observations=1"
        )
        result = await self.http.fetch(self.id, url, category="macro", ttl_seconds=86400)
        payload = json.loads(result.body)
        docs = payload.get("series", {}).get("docs", [])
        if not docs:
            return None
        doc = docs[0]
        periods = doc.get("period") or []
        values = doc.get("value") or []
        points: list[EconomicPoint] = []
        for period, raw in zip(periods, values):
            value = parse_number(raw)
            if value is not None:
                points.append(EconomicPoint(date=str(period), value=value))
        if not points:
            return None
        return EconomicSeries(
            id=f"{provider}/{dataset}/{series}",
            name=doc.get("series_name") or series,
            units=doc.get("dimensions", {}).get("unit"),
            frequency=doc.get("@frequency"),
            source=f"DBnomics / {provider}",
            source_url=url,
            data_class=DataClass.HISTORICAL,
            points=points,
            status=self.status(ok=True),
        )

    async def get_curated(self) -> list[EconomicSeries]:
        out: list[EconomicSeries] = []
        for provider, dataset, series, name, units in CURATED:
            try:
                item = await self.get_series(provider, dataset, series)
                if item:
                    item.name = name
                    item.units = item.units or units
                    out.append(item)
            except Exception as exc:
                log.warning("DBnomics series %s failed: %s", series, exc)
        return out

    def catalog(self) -> list[dict]:
        return [
            {
                "id": f"{p}/{d}/{s}",
                "name": name,
                "units": units,
                "frequency": "annual",
                "source": f"DBnomics / {p}",
            }
            for p, d, s, name, units in CURATED
        ]
