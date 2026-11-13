"""U.S. Treasury daily par yield curve (official CSV, public domain)."""

from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timezone

from ..core.models import DataClass
from ..core.normalize import parse_number
from .base import Provider

log = logging.getLogger("meridian.treasury")

MATURITIES = ["1 Mo", "2 Mo", "3 Mo", "4 Mo", "6 Mo", "1 Yr", "2 Yr", "3 Yr", "5 Yr", "7 Yr", "10 Yr", "20 Yr", "30 Yr"]


class TreasuryProvider(Provider):
    id = "us_treasury"
    name = "U.S. Department of the Treasury"
    data_class = DataClass.EOD
    capabilities = frozenset({"yield_curve", "rates"})
    key_env = None

    async def get_yield_curve(self, year: int | None = None) -> dict:
        year = year or datetime.now(timezone.utc).year
        url = (
            "https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            f"daily-treasury-rates.csv/{year}/all"
            f"?type=daily_treasury_yield_curve&field_tdr_date_value={year}&page&_format=csv"
        )
        result = await self.http.fetch(
            self.id, url, category="yield_curve", ttl_seconds=21600
        )
        rows: list[dict] = []
        reader = csv.DictReader(io.StringIO(result.body))
        for raw in reader:
            date_raw = raw.get("Date") or raw.get("DATE") or ""
            try:
                dt = datetime.strptime(date_raw.strip(), "%m/%d/%Y").date().isoformat()
            except ValueError:
                continue
            point = {"date": dt}
            for m in MATURITIES:
                value = parse_number(raw.get(m))
                if value is not None:
                    point[m] = value
            rows.append(point)
        rows.sort(key=lambda r: r["date"], reverse=True)
        if not rows:
            return {
                "as_of": None,
                "points": [],
                "previous": None,
                "change_bps": {},
                "source": self.id,
                "source_url": url,
                "data_class": DataClass.EOD.value,
                "status": self.status(ok=False, reason="Treasury returned no yield rows.").model_dump(),
            }
        latest = rows[0]
        previous = rows[1] if len(rows) > 1 else None
        change = {}
        if previous:
            for m in MATURITIES:
                if m in latest and m in previous:
                    change[m] = round((latest[m] - previous[m]) * 100, 1)
        return {
            "as_of": latest["date"],
            "points": [{"maturity": m, "yield": latest[m]} for m in MATURITIES if m in latest],
            "previous": previous,
            "change_bps": change,
            "history": rows[:60],
            "source": self.id,
            "source_name": self.name,
            "source_url": url,
            "data_class": DataClass.EOD.value,
            "status": self.status(ok=True).model_dump(),
        }
