"""European Central Bank Data Portal — SDMX CSV (keyless)."""

from __future__ import annotations

import csv
import io
import logging

from ..core.models import DataClass, EconomicPoint, EconomicSeries
from ..core.normalize import parse_number
from .base import Provider

log = logging.getLogger("meridian.ecb")

CURATED = [
    ("EXR/D.USD.EUR.SP00.A", "US dollar / euro (ECB reference rate)", "USD per EUR", "daily"),
    ("FM/D.U2.EUR.4F.KR.MRR_FR.LEV", "ECB main refinancing rate", "percent", "daily"),
    ("ICP/M.U2.N.000000.4.ANR", "Euro area HICP inflation (annual rate)", "percent", "monthly"),
]


class EcbProvider(Provider):
    id = "ecb"
    name = "European Central Bank Data Portal"
    data_class = DataClass.HISTORICAL
    capabilities = frozenset({"global_macro", "rates", "fx"})
    key_env = None

    async def get_series(self, flow_key: str, *, observations: int = 60, name: str | None = None, units: str | None = None, frequency: str | None = None) -> EconomicSeries:
        url = (
            f"https://data-api.ecb.europa.eu/service/data/{flow_key}"
            f"?lastNObservations={observations}&format=csvdata"
        )
        result = await self.http.fetch(self.id, url, category="macro", ttl_seconds=86400)
        points: list[EconomicPoint] = []
        reader = csv.DictReader(io.StringIO(result.body))
        for row in reader:
            period = (row.get("TIME_PERIOD") or "").strip()
            value = parse_number(row.get("OBS_VALUE"))
            if period and value is not None:
                points.append(EconomicPoint(date=period, value=value))
        points.sort(key=lambda p: p.date)
        return EconomicSeries(
            id=flow_key,
            name=name or flow_key,
            units=units,
            frequency=frequency,
            source=self.name,
            source_url=url,
            data_class=DataClass.HISTORICAL,
            points=points,
            status=self.status(ok=bool(points), reason=None if points else "No observations returned."),
        )

    async def get_curated(self) -> list[EconomicSeries]:
        out: list[EconomicSeries] = []
        for key, name, units, freq in CURATED:
            try:
                out.append(
                    await self.get_series(key, observations=60, name=name, units=units, frequency=freq)
                )
            except Exception as exc:
                log.warning("ECB series %s failed: %s", key, exc)
        return out
