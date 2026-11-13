"""U.S. Bureau of Labor Statistics — keyless v2 API (reduced limits without a key)."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass

from ..core.models import DataClass, EconomicPoint, EconomicSeries
from ..core.normalize import parse_number
from .base import Provider

log = logging.getLogger("meridian.bls")


@dataclass(frozen=True)
class BlsSeries:
    id: str
    name: str
    units: str
    frequency: str


SERIES: dict[str, BlsSeries] = {
    "CUUR0000SA0": BlsSeries("CUUR0000SA0", "CPI-U, all items (NSA)", "index 1982-84=100", "monthly"),
    "CUSR0000SA0": BlsSeries("CUSR0000SA0", "CPI-U, all items (SA)", "index 1982-84=100", "monthly"),
    "LNS14000000": BlsSeries("LNS14000000", "Unemployment rate", "percent", "monthly"),
    "CES0000000001": BlsSeries("CES0000000001", "Total nonfarm payroll employment", "thousands", "monthly"),
    "CES0500000003": BlsSeries("CES0500000003", "Average hourly earnings, total private", "USD/hour", "monthly"),
    "LNS11300000": BlsSeries("LNS11300000", "Labor force participation rate", "percent", "monthly"),
}


class BlsProvider(Provider):
    id = "bls"
    name = "U.S. Bureau of Labor Statistics"
    data_class = DataClass.HISTORICAL
    capabilities = frozenset({"economic"})
    key_env = "BLS_API_KEY"

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.requires_key = False  # v2 works without a key at lower limits

    async def get_economic_data(self, series_id: str, *, start_year: int | None = None, end_year: int | None = None) -> EconomicSeries:
        meta = SERIES.get(series_id)
        if meta is None:
            raise ValueError(f"Unknown BLS series: {series_id}")
        from datetime import datetime, timezone

        now = datetime.now(timezone.utc)
        start = start_year or (now.year - 3)
        end = end_year or now.year
        payload = {
            "seriesid": [series_id],
            "startyear": str(start),
            "endyear": str(end),
        }
        if self.settings.bls_key:
            payload["registrationkey"] = self.settings.bls_key
        result = await self.http.fetch(
            self.id,
            "https://api.bls.gov/publicAPI/v2/timeseries/data/",
            category="macro",
            ttl_seconds=86400,
            method="POST",
            data=json.dumps(payload),
            headers={"Content-Type": "application/json"},
        )
        body = json.loads(result.body)
        if body.get("status") != "REQUEST_SUCCEEDED":
            return EconomicSeries(
                id=series_id,
                name=meta.name,
                units=meta.units,
                frequency=meta.frequency,
                source=self.name,
                source_url=result.url,
                data_class=DataClass.HISTORICAL,
                points=[],
                status=self.status(ok=False, reason=body.get("message", ["BLS request failed"])[0]),
            )
        points: list[EconomicPoint] = []
        series = body.get("Results", {}).get("series", [])
        if series:
            for row in series[0].get("data", []):
                period = str(row.get("period") or "")
                year = str(row.get("year") or "")
                if not year or not period.startswith("M") or period == "M13":
                    continue
                month = period[1:]
                value = parse_number(row.get("value"))
                if value is None:
                    continue
                points.append(EconomicPoint(date=f"{year}-{month}", value=value))
        points.sort(key=lambda p: p.date)
        return EconomicSeries(
            id=series_id,
            name=meta.name,
            units=meta.units,
            frequency=meta.frequency,
            source=self.name,
            source_url=result.url,
            data_class=DataClass.HISTORICAL,
            points=points,
            status=self.status(ok=bool(points), reason=None if points else "No observations returned."),
        )

    async def get_labour_dashboard(self) -> list[EconomicSeries]:
        out: list[EconomicSeries] = []
        for series_id in ("LNS14000000", "CES0000000001", "LNS11300000", "CES0500000003"):
            try:
                out.append(await self.get_economic_data(series_id))
            except Exception as exc:
                log.warning("BLS series %s failed: %s", series_id, exc)
        return out

    def catalog(self) -> list[dict]:
        return [
            {"id": s.id, "name": s.name, "units": s.units, "frequency": s.frequency, "source": self.name}
            for s in SERIES.values()
        ]
