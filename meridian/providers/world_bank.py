"""World Bank Open Data — keyless country indicators (historical)."""

from __future__ import annotations

import logging
from dataclasses import dataclass

from ..core.models import DataClass, EconomicPoint, EconomicSeries
from ..core.normalize import parse_number
from .base import Provider

log = logging.getLogger("meridian.worldbank")


@dataclass(frozen=True)
class WBIndicator:
    id: str
    name: str
    units: str
    category: str


INDICATORS: dict[str, WBIndicator] = {
    "NY.GDP.MKTP.CD": WBIndicator("NY.GDP.MKTP.CD", "GDP (current US$)", "USD", "output"),
    "NY.GDP.PCAP.CD": WBIndicator("NY.GDP.PCAP.CD", "GDP per capita (current US$)", "USD", "output"),
    "NY.GDP.MKTP.KD.ZG": WBIndicator("NY.GDP.MKTP.KD.ZG", "GDP growth (annual %)", "percent", "output"),
    "FP.CPI.TOTL.ZG": WBIndicator("FP.CPI.TOTL.ZG", "Inflation, consumer prices (annual %)", "percent", "prices"),
    "SL.UEM.TOTL.ZS": WBIndicator("SL.UEM.TOTL.ZS", "Unemployment (% of labour force)", "percent", "labour"),
    "SP.POP.TOTL": WBIndicator("SP.POP.TOTL", "Population, total", "persons", "demography"),
    "NE.EXP.GNFS.ZS": WBIndicator("NE.EXP.GNFS.ZS", "Exports (% of GDP)", "percent", "trade"),
    "NE.IMP.GNFS.ZS": WBIndicator("NE.IMP.GNFS.ZS", "Imports (% of GDP)", "percent", "trade"),
    "GC.DOD.TOTL.GD.ZS": WBIndicator("GC.DOD.TOTL.GD.ZS", "Central government debt (% of GDP)", "percent", "fiscal"),
    "SH.XPD.CHEX.GD.ZS": WBIndicator("SH.XPD.CHEX.GD.ZS", "Health expenditure (% of GDP)", "percent", "social"),
    "SE.XPD.TOTL.GD.ZS": WBIndicator("SE.XPD.TOTL.GD.ZS", "Education expenditure (% of GDP)", "percent", "social"),
    "IT.NET.USER.ZS": WBIndicator("IT.NET.USER.ZS", "Internet users (% of population)", "percent", "technology"),
}

COUNTRIES = {
    "USA": "United States",
    "CHN": "China",
    "DEU": "Germany",
    "JPN": "Japan",
    "GBR": "United Kingdom",
    "IND": "India",
    "FRA": "France",
    "BRA": "Brazil",
    "CAN": "Canada",
    "AUS": "Australia",
    "KOR": "South Korea",
    "MEX": "Mexico",
}


class WorldBankProvider(Provider):
    id = "world_bank"
    name = "World Bank Open Data"
    data_class = DataClass.HISTORICAL
    capabilities = frozenset({"global_macro"})
    key_env = None

    async def get_indicator(
        self,
        indicator: str,
        *,
        countries: str = "USA;CHN;DEU;JPN;GBR;IND",
        date_range: str = "2015:2026",
    ) -> list[EconomicSeries]:
        meta = INDICATORS.get(indicator)
        if meta is None:
            raise ValueError(f"Unknown World Bank indicator: {indicator}")
        url = (
            f"https://api.worldbank.org/v2/country/{countries}/indicator/{indicator}"
            f"?format=json&per_page=1000&date={date_range}"
        )
        result = await self.http.fetch(
            self.id, url, category="macro", ttl_seconds=86400
        )
        import json

        payload = json.loads(result.body)
        if not isinstance(payload, list) or len(payload) < 2 or payload[1] is None:
            return []
        rows = payload[1]
        by_country: dict[str, list[EconomicPoint]] = {}
        for row in rows:
            iso3 = row.get("countryiso3code") or ""
            value = parse_number(row.get("value"))
            year = str(row.get("date") or "")
            if not iso3 or not year or value is None:
                continue
            by_country.setdefault(iso3, []).append(EconomicPoint(date=year, value=value))
        out: list[EconomicSeries] = []
        for iso3, points in by_country.items():
            points.sort(key=lambda p: p.date)
            out.append(
                EconomicSeries(
                    id=f"{indicator}:{iso3}",
                    name=f"{COUNTRIES.get(iso3, iso3)} — {meta.name}",
                    units=meta.units,
                    frequency="annual",
                    source=self.name,
                    source_url=url,
                    data_class=DataClass.HISTORICAL,
                    points=points,
                    status=self.status(ok=bool(points)),
                )
            )
        return out

    def catalog(self) -> list[dict]:
        return [
            {"id": i.id, "name": i.name, "units": i.units, "category": i.category, "source": self.name}
            for i in INDICATORS.values()
        ]
