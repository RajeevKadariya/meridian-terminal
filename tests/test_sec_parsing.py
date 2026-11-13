"""SEC EDGAR pure parsing tests using synthetic company-facts payloads."""

from __future__ import annotations

from meridian.providers.base import SourceConfig
from meridian.providers.sec_edgar import (
    ANNUAL_FORMS,
    INCOME_LINES,
    SecEdgarProvider,
    sic_sector,
)


def make_provider() -> SecEdgarProvider:
    cfg = SourceConfig(
        id="sec_edgar",
        name="SEC EDGAR",
        status="PERMITTED_PUBLIC_ACCESS",
        enabled=True,
    )
    return SecEdgarProvider(http=object(), settings=object(), db=object(), config=cfg)


def annual_row(start: str, end: str, value: float, filed: str = "2024-02-01"):
    return {"start": start, "end": end, "val": value, "form": "10-K", "filed": filed, "fy": 2023, "fp": "FY"}


def instant_row(end: str, value: float, filed: str = "2024-02-01"):
    return {"end": end, "val": value, "form": "10-K", "filed": filed, "fy": 2023, "fp": "FY"}


def test_sic_sector_mapping():
    assert sic_sector(None) is None
    assert sic_sector(3571) == "Industrial Machinery"
    assert sic_sector(3672) == "Technology Hardware"
    assert sic_sector(6022) == "Banking & Credit"
    assert sic_sector(7372) == "Business Services & Software"
    assert sic_sector(2834) == "Chemicals & Pharmaceuticals"
    assert sic_sector(9999) == "Other"


def test_extract_series_latest_filing_wins():
    provider = make_provider()
    us_gaap = {
        "Revenues": {
            "units": {
                "USD": [
                    annual_row("2023-01-01", "2023-12-31", 1000, "2024-02-01"),
                    annual_row("2023-01-01", "2023-12-31", 1111, "2024-03-01"),
                    annual_row("2022-01-01", "2022-12-31", 900, "2023-02-01"),
                ]
            }
        }
    }
    series = provider._extract_series(us_gaap, ["Revenues"], "USD", ANNUAL_FORMS, span=(330, 400))
    assert series["2023-12-31"][0] == 1111
    assert series["2022-12-31"][0] == 900
    assert series["2023-12-31"][2] == "Revenues"


def test_extract_series_filters_wrong_span_and_form():
    provider = make_provider()
    us_gaap = {
        "Revenues": {
            "units": {
                "USD": [
                    annual_row("2023-01-01", "2023-03-31", 100),  # quarterly span
                    annual_row("2023-01-01", "2023-12-31", 1000),
                    {**annual_row("2022-01-01", "2022-12-31", 800), "form": "10-Q"},
                ]
            }
        }
    }
    series = provider._extract_series(us_gaap, ["Revenues"], "USD", ANNUAL_FORMS, span=(330, 400))
    assert set(series) == {"2023-12-31"}


def test_extract_series_instant_requires_no_start():
    provider = make_provider()
    us_gaap = {
        "Assets": {
            "units": {
                "USD": [
                    instant_row("2023-12-31", 5000),
                    annual_row("2023-01-01", "2023-12-31", 9999),
                ]
            }
        }
    }
    series = provider._extract_series(us_gaap, ["Assets"], "USD", ANNUAL_FORMS, span=None)
    assert series["2023-12-31"][0] == 5000


def test_build_statements_derives_gross_profit_and_fcf():
    provider = make_provider()
    us_gaap = {
        "Revenues": {"units": {"USD": [annual_row("2023-01-01", "2023-12-31", 1000)]}},
        "CostOfRevenue": {"units": {"USD": [annual_row("2023-01-01", "2023-12-31", 400)]}},
        "NetCashProvidedByUsedInOperatingActivities": {
            "units": {"USD": [annual_row("2023-01-01", "2023-12-31", 300)]}
        },
        "PaymentsToAcquirePropertyPlantAndEquipment": {
            "units": {"USD": [annual_row("2023-01-01", "2023-12-31", 100)]}
        },
        "Assets": {"units": {"USD": [instant_row("2023-12-31", 5000)]}},
    }
    periods, data = provider._build_statements(us_gaap, ANNUAL_FORMS, span=(330, 400), limit=5)
    assert periods == ["2023-12-31"]
    assert data["gross_profit"]["2023-12-31"].value == 600
    assert data["free_cash_flow"]["2023-12-31"].value == 200
    assert data["gross_profit"]["2023-12-31"].form == "derived"


def test_extract_dei_shares_latest_filed_wins():
    provider = make_provider()
    dei = {
        "EntityCommonStockSharesOutstanding": {
            "units": {
                "shares": [
                    {"end": "2023-12-31", "val": 100, "filed": "2024-02-01"},
                    {"end": "2023-12-31", "val": 120, "filed": "2024-03-01"},
                ]
            }
        }
    }
    assert provider._extract_dei_shares(dei) == {"2023-12-31": 120}


def test_assemble_statements_includes_derived_lines():
    provider = make_provider()
    periods = ["2023-12-31"]
    _, data = provider._build_statements(
        {
            "Revenues": {"units": {"USD": [annual_row("2023-01-01", "2023-12-31", 1000)]}},
            "CostOfRevenue": {"units": {"USD": [annual_row("2023-01-01", "2023-12-31", 400)]}},
            "NetCashProvidedByUsedInOperatingActivities": {
                "units": {"USD": [annual_row("2023-01-01", "2023-12-31", 300)]}
            },
            "PaymentsToAcquirePropertyPlantAndEquipment": {
                "units": {"USD": [annual_row("2023-01-01", "2023-12-31", 100)]}
            },
        },
        ANNUAL_FORMS,
        span=(330, 400),
        limit=5,
    )
    statements = provider._assemble_statements(periods, data, "https://data.sec.gov/example.json")
    names = {st.name for st in statements}
    assert names == {"Income statement", "Balance sheet", "Cash-flow statement"}
    cash = next(st for st in statements if st.name == "Cash-flow statement")
    assert any(line.key == "free_cash_flow" for line in cash.lines)
    income = next(st for st in statements if st.name == "Income statement")
    assert {line.key for line in income.lines} >= {"revenue", "cost_of_revenue", "gross_profit"}
    assert all(label for _key, label, _tags, _unit, _kind in INCOME_LINES)
