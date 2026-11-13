"""FRED provider — keyless CSV endpoint for EOD market and macro series.

FRED data is not real-time. Market index series are end-of-day observations.
Attribution to FRED and the series id is preserved on every value.
"""

from __future__ import annotations

import csv
import io
import logging
from dataclasses import dataclass

from ..core.models import (
    DataClass,
    EconomicPoint,
    EconomicSeries,
    MarketIndex,
    SectionStatus,
)
from ..core.normalize import parse_number
from .base import Provider

log = logging.getLogger("meridian.fred")


@dataclass(frozen=True)
class FredSeries:
    id: str
    name: str
    units: str
    frequency: str
    category: str
    data_class: DataClass
    notes: str | None = None


SERIES: dict[str, FredSeries] = {
    # Market indices (EOD)
    "SP500": FredSeries("SP500", "S&P 500", "index", "daily", "index", DataClass.EOD, "S&P Dow Jones Indices; 10-year history via FRED."),
    "NASDAQCOM": FredSeries("NASDAQCOM", "Nasdaq Composite", "index", "daily", "index", DataClass.EOD),
    "DJIA": FredSeries("DJIA", "Dow Jones Industrial Average", "index", "daily", "index", DataClass.EOD),
    "VIXCLS": FredSeries("VIXCLS", "CBOE Volatility Index (VIX)", "index", "daily", "index", DataClass.EOD),
    # Rates
    "DGS10": FredSeries("DGS10", "10-year Treasury yield", "percent", "daily", "rate", DataClass.EOD),
    "DGS2": FredSeries("DGS2", "2-year Treasury yield", "percent", "daily", "rate", DataClass.EOD),
    "DGS3MO": FredSeries("DGS3MO", "3-month Treasury yield", "percent", "daily", "rate", DataClass.EOD),
    "T10Y2Y": FredSeries("T10Y2Y", "10Y–2Y Treasury spread", "percent", "daily", "rate", DataClass.EOD),
    "FEDFUNDS": FredSeries("FEDFUNDS", "Effective federal funds rate", "percent", "monthly", "rate", DataClass.HISTORICAL),
    "DFF": FredSeries("DFF", "Effective federal funds rate (daily)", "percent", "daily", "rate", DataClass.EOD),
    "MORTGAGE30US": FredSeries("MORTGAGE30US", "30-year fixed mortgage rate", "percent", "weekly", "rate", DataClass.HISTORICAL),
    "T10YIE": FredSeries("T10YIE", "10-year breakeven inflation rate", "percent", "daily", "rate", DataClass.EOD),
    # Macro
    "GDP": FredSeries("GDP", "Gross domestic product", "billions of dollars (SAAR)", "quarterly", "macro", DataClass.HISTORICAL),
    "GDPC1": FredSeries("GDPC1", "Real GDP", "billions of chained 2017 dollars (SAAR)", "quarterly", "macro", DataClass.HISTORICAL),
    "CPIAUCSL": FredSeries("CPIAUCSL", "Consumer price index (CPI-U)", "index 1982-84=100", "monthly", "macro", DataClass.HISTORICAL),
    "CPILFESL": FredSeries("CPILFESL", "Core CPI", "index 1982-84=100", "monthly", "macro", DataClass.HISTORICAL),
    "UNRATE": FredSeries("UNRATE", "Unemployment rate", "percent", "monthly", "macro", DataClass.HISTORICAL),
    "PAYEMS": FredSeries("PAYEMS", "Nonfarm payroll employment", "thousands of persons", "monthly", "macro", DataClass.HISTORICAL),
    "INDPRO": FredSeries("INDPRO", "Industrial production index", "index 2017=100", "monthly", "macro", DataClass.HISTORICAL),
    "RSAFS": FredSeries("RSAFS", "Retail sales", "millions of dollars", "monthly", "macro", DataClass.HISTORICAL),
    "HOUST": FredSeries("HOUST", "Housing starts", "thousands of units (SAAR)", "monthly", "macro", DataClass.HISTORICAL),
    "UMCSENT": FredSeries("UMCSENT", "Consumer sentiment", "index 1966Q1=100", "monthly", "macro", DataClass.HISTORICAL),
    "WALCL": FredSeries("WALCL", "Federal Reserve total assets", "millions of dollars", "weekly", "macro", DataClass.HISTORICAL),
    "M2SL": FredSeries("M2SL", "M2 money stock", "billions of dollars", "monthly", "macro", DataClass.HISTORICAL),
    # FX (FRED daily)
    "DEXUSEU": FredSeries("DEXUSEU", "US dollars per euro", "USD per EUR", "daily", "fx", DataClass.EOD),
    "DEXJPUS": FredSeries("DEXJPUS", "Japanese yen per US dollar", "JPY per USD", "daily", "fx", DataClass.EOD),
    "DEXCHUS": FredSeries("DEXCHUS", "Chinese yuan per US dollar", "CNY per USD", "daily", "fx", DataClass.EOD),
    "DEXUSUK": FredSeries("DEXUSUK", "US dollars per pound sterling", "USD per GBP", "daily", "fx", DataClass.EOD),
    # Commodities (EOD)
    "DCOILWTICO": FredSeries("DCOILWTICO", "WTI crude oil", "USD per barrel", "daily", "commodity", DataClass.EOD),
}


class FredProvider(Provider):
    id = "fred"
    name = "FRED (Federal Reserve Bank of St. Louis)"
    data_class = DataClass.EOD
    capabilities = frozenset({"economic", "market_indices", "rates"})
    key_env = None

    async def _fetch_csv(self, series_id: str) -> tuple[list[EconomicPoint], str]:
        series = SERIES.get(series_id)
        if series is None:
            raise ValueError(f"Unknown FRED series: {series_id}")
        url = f"https://fred.stlouisfed.org/graph/fredgraph.csv?id={series_id}"
        result = await self.http.fetch(
            self.id,
            url,
            category="macro",
            ttl_seconds=self.settings.ttl["macro"],
        )
        points: list[EconomicPoint] = []
        reader = csv.reader(io.StringIO(result.body))
        header = next(reader, None)
        if not header or len(header) < 2:
            return [], url
        for row in reader:
            if len(row) < 2:
                continue
            value = parse_number(row[1])
            if value is None:
                continue
            points.append(EconomicPoint(date=row[0].strip(), value=value))
        points.sort(key=lambda p: p.date)
        return points, url

    async def get_economic_data(self, series_id: str, *, limit: int | None = None) -> EconomicSeries:
        series = SERIES.get(series_id)
        if series is None:
            raise ValueError(f"Unknown FRED series: {series_id}")
        points, url = await self._fetch_csv(series_id)
        if limit:
            points = points[-limit:]
        return EconomicSeries(
            id=series.id,
            name=series.name,
            units=series.units,
            frequency=series.frequency,
            source=self.name,
            source_url=url,
            data_class=series.data_class,
            points=points,
            status=self.status(ok=bool(points), reason=None if points else "No observations returned."),
        )

    async def get_indices(self) -> list[MarketIndex]:
        out: list[MarketIndex] = []
        for series_id in ("SP500", "NASDAQCOM", "DJIA", "VIXCLS"):
            series = SERIES[series_id]
            try:
                points, url = await self._fetch_csv(series_id)
            except Exception as exc:
                log.warning("FRED index %s failed: %s", series_id, exc)
                continue
            if not points:
                continue
            last = points[-1]
            prev = points[-2] if len(points) > 1 else None
            change = (last.value - prev.value) if prev and prev.value is not None and last.value is not None else None
            change_pct = (
                change / prev.value
                if change is not None and prev and prev.value not in (None, 0)
                else None
            )
            out.append(
                MarketIndex(
                    id=series_id,
                    name=series.name,
                    symbol=series_id,
                    value=self.field(
                        last.value,
                        url=url,
                        observed_at=last.date,
                        data_class=DataClass.EOD,
                        unit=series.units,
                        transformations=["last_observation"],
                        notes=series.notes,
                    ),
                    change=self.field(
                        change,
                        url=url,
                        observed_at=last.date,
                        data_class=DataClass.DERIVED,
                        unit=series.units,
                        transformations=["last - previous"],
                    ),
                    change_percent=self.field(
                        change_pct,
                        url=url,
                        observed_at=last.date,
                        data_class=DataClass.DERIVED,
                        unit="ratio",
                        transformations=["(last - previous) / previous"],
                    ),
                    observed_at=last.date,
                    history=points[-90:],
                )
            )
        return out

    async def get_rates(self) -> list[EconomicSeries]:
        out: list[EconomicSeries] = []
        for series_id in ("DGS10", "DGS2", "DGS3MO", "T10Y2Y", "DFF", "T10YIE"):
            try:
                out.append(await self.get_economic_data(series_id, limit=180))
            except Exception as exc:
                log.warning("FRED rate %s failed: %s", series_id, exc)
        return out

    async def get_macro(self) -> list[EconomicSeries]:
        out: list[EconomicSeries] = []
        for series_id in ("GDP", "CPIAUCSL", "UNRATE", "PAYEMS", "INDPRO", "RSAFS", "HOUST", "UMCSENT"):
            try:
                out.append(await self.get_economic_data(series_id, limit=180))
            except Exception as exc:
                log.warning("FRED macro %s failed: %s", series_id, exc)
        return out

    async def get_fx(self) -> list[EconomicSeries]:
        out: list[EconomicSeries] = []
        for series_id in ("DEXUSEU", "DEXJPUS", "DEXCHUS", "DEXUSUK"):
            try:
                out.append(await self.get_economic_data(series_id, limit=180))
            except Exception as exc:
                log.warning("FRED fx %s failed: %s", series_id, exc)
        return out

    def catalog(self) -> list[dict]:
        return [
            {
                "id": s.id,
                "name": s.name,
                "units": s.units,
                "frequency": s.frequency,
                "category": s.category,
                "data_class": s.data_class.value,
                "source": self.name,
            }
            for s in SERIES.values()
        ]

    def status(self, **kwargs) -> SectionStatus:
        return super().status(**kwargs)
