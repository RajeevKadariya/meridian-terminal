"""SEC EDGAR provider.

Documented endpoints only. A descriptive User-Agent with contact is required by
SEC fair-access policy; the shared HTTP client supplies it and the provider is
rate-limited below the published ceiling.
"""

from __future__ import annotations

import asyncio
import json
import logging
import xml.etree.ElementTree as ET
from collections import defaultdict
from datetime import date
from typing import Any, Iterable

from ..core.errors import NotFound, ProviderError
from ..core.models import (
    CompanyProfile,
    DataClass,
    Field,
    Filing,
    Financials,
    InsiderTransaction,
    OwnershipFiling,
    ProviderError as ProviderErrorModel,
    RatioValue,
    Ratios,
    SearchResult,
    SectionStatus,
    Statement,
    StatementLine,
    StatementValue,
)
from ..core.normalize import growth, normalize_symbol, pad_cik, parse_number, safe_div
from .base import Provider

log = logging.getLogger("meridian.sec")

ANNUAL_FORMS = {"10-K", "10-K/A", "10-KT", "20-F", "20-F/A", "40-F", "40-F/A"}
QUARTERLY_FORMS = {"10-Q", "10-Q/A", "6-K", "6-K/A"}

# Standardized statement lines. Each entry is (key, label, tags, unit, kind).
# kind: "flow" (period duration) or "instant" (point in time).
INCOME_LINES = [
    ("revenue", "Revenue", ["RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax", "Revenues", "SalesRevenueNet", "SalesRevenueGoodsNet"], "USD", "flow"),
    ("cost_of_revenue", "Cost of revenue", ["CostOfRevenue", "CostOfGoodsAndServicesSold", "CostOfGoodsSold"], "USD", "flow"),
    ("gross_profit", "Gross profit", ["GrossProfit"], "USD", "flow"),
    ("research_development", "Research & development", ["ResearchAndDevelopmentExpense"], "USD", "flow"),
    ("selling_general_admin", "Selling, general & admin", ["SellingGeneralAndAdministrativeExpense"], "USD", "flow"),
    ("operating_expenses", "Operating expenses", ["OperatingExpenses"], "USD", "flow"),
    ("operating_income", "Operating income", ["OperatingIncomeLoss"], "USD", "flow"),
    ("interest_expense", "Interest expense", ["InterestExpense", "InterestExpenseNonoperating"], "USD", "flow"),
    ("pretax_income", "Pre-tax income", ["IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest", "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments"], "USD", "flow"),
    ("income_tax", "Income tax", ["IncomeTaxExpenseBenefit"], "USD", "flow"),
    ("net_income", "Net income", ["NetIncomeLoss", "ProfitLoss"], "USD", "flow"),
    ("eps_basic", "EPS (basic)", ["EarningsPerShareBasic"], "USD/shares", "flow"),
    ("eps_diluted", "EPS (diluted)", ["EarningsPerShareDiluted"], "USD/shares", "flow"),
    ("shares_diluted", "Diluted shares", ["WeightedAverageNumberOfDilutedSharesOutstanding"], "shares", "flow"),
]

BALANCE_LINES = [
    ("cash_and_equivalents", "Cash & equivalents", ["CashAndCashEquivalentsAtCarryingValue", "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents"], "USD", "instant"),
    ("short_term_investments", "Short-term investments", ["ShortTermInvestments", "MarketableSecuritiesCurrent"], "USD", "instant"),
    ("accounts_receivable", "Accounts receivable", ["AccountsReceivableNetCurrent"], "USD", "instant"),
    ("inventory", "Inventory", ["InventoryNet"], "USD", "instant"),
    ("current_assets", "Current assets", ["AssetsCurrent"], "USD", "instant"),
    ("total_assets", "Total assets", ["Assets"], "USD", "instant"),
    ("current_liabilities", "Current liabilities", ["LiabilitiesCurrent"], "USD", "instant"),
    ("total_liabilities", "Total liabilities", ["Liabilities"], "USD", "instant"),
    ("long_term_debt", "Long-term debt", ["LongTermDebtNoncurrent", "LongTermDebt"], "USD", "instant"),
    ("stockholders_equity", "Stockholders' equity", ["StockholdersEquity", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"], "USD", "instant"),
]

CASHFLOW_LINES = [
    ("operating_cash_flow", "Operating cash flow", ["NetCashProvidedByUsedInOperatingActivities"], "USD", "flow"),
    ("investing_cash_flow", "Investing cash flow", ["NetCashProvidedByUsedInInvestingActivities"], "USD", "flow"),
    ("financing_cash_flow", "Financing cash flow", ["NetCashProvidedByUsedInFinancingActivities"], "USD", "flow"),
    ("capex", "Capital expenditure", ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsToAcquireProductiveAssets"], "USD", "flow"),
    ("dividends_paid", "Dividends paid", ["PaymentsOfDividendsCommonStock", "PaymentsOfDividends"], "USD", "flow"),
    ("share_repurchase", "Share repurchases", ["PaymentsForRepurchaseOfCommonStock"], "USD", "flow"),
]


def sic_sector(sic: int | None) -> str | None:
    if sic is None:
        return None
    if 100 <= sic <= 999:
        return "Agriculture"
    if 1000 <= sic <= 1499:
        return "Energy & Mining"
    if 1500 <= sic <= 1799:
        return "Construction"
    if 2000 <= sic <= 2199:
        return "Food & Beverage"
    if 2200 <= sic <= 2399:
        return "Textiles & Apparel"
    if 2400 <= sic <= 2799:
        return "Forestry & Paper"
    if 2800 <= sic <= 2899:
        return "Chemicals & Pharmaceuticals"
    if 2900 <= sic <= 3199:
        return "Petroleum & Coal"
    if 3200 <= sic <= 3399:
        return "Materials"
    if 3400 <= sic <= 3599:
        return "Industrial Machinery"
    if 3600 <= sic <= 3699:
        return "Technology Hardware"
    if 3700 <= sic <= 3799:
        return "Transportation Equipment"
    if 3800 <= sic <= 3899:
        return "Instruments & Medical Devices"
    if 3900 <= sic <= 3999:
        return "Manufacturing"
    if 4000 <= sic <= 4499:
        return "Transportation"
    if 4500 <= sic <= 4999:
        return "Utilities & Communications"
    if 5000 <= sic <= 5199:
        return "Wholesale"
    if 5200 <= sic <= 5999:
        return "Retail"
    if 6000 <= sic <= 6199:
        return "Banking & Credit"
    if 6200 <= sic <= 6299:
        return "Securities & Commodities"
    if 6300 <= sic <= 6499:
        return "Insurance"
    if 6500 <= sic <= 6599:
        return "Real Estate"
    if 6700 <= sic <= 6799:
        return "Holding Companies"
    if 7000 <= sic <= 7299:
        return "Consumer Services"
    if 7300 <= sic <= 7399:
        return "Business Services & Software"
    if 7400 <= sic <= 7999:
        return "Services"
    if 8000 <= sic <= 8099:
        return "Healthcare Services"
    if 8100 <= sic <= 8999:
        return "Professional Services"
    return "Other"


class SecEdgarProvider(Provider):
    id = "sec_edgar"
    name = "SEC EDGAR"
    data_class = DataClass.REGULATORY
    capabilities = frozenset(
        {"company_profile", "financials", "filings", "insiders", "ownership", "search"}
    )
    key_env = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._tickers: dict[str, dict[str, Any]] | None = None
        self._names: list[tuple[str, str, str]] | None = None

    # ---- reference data --------------------------------------------------
    async def _ticker_map(self) -> dict[str, dict[str, Any]]:
        if self._tickers is not None:
            return self._tickers
        result = await self.http.fetch(
            self.id,
            "https://www.sec.gov/files/company_tickers.json",
            category="reference",
            ttl_seconds=86400,
        )
        raw = json.loads(result.body)
        mapping: dict[str, dict[str, Any]] = {}
        names: list[tuple[str, str, str]] = []
        for entry in raw.values():
            ticker = str(entry.get("ticker", "")).upper()
            if not ticker:
                continue
            info = {
                "cik": pad_cik(entry["cik_str"]),
                "ticker": ticker,
                "title": entry.get("title", ""),
            }
            mapping[ticker] = info
            names.append((ticker, info["title"], info["cik"]))
        self._tickers = mapping
        self._names = names
        return mapping

    async def resolve(self, symbol: str) -> dict[str, Any]:
        sym = normalize_symbol(symbol)
        mapping = await self._ticker_map()
        info = mapping.get(sym)
        if not info:
            # Try the dot/dash variants used by some vendors.
            alt = sym.replace(".", "-")
            info = mapping.get(alt)
        if not info:
            raise NotFound(f"Ticker {sym} not found in SEC ticker map")
        return info

    async def search(self, query: str, limit: int = 20) -> list[SearchResult]:
        q = (query or "").strip().upper()
        if not q:
            return []
        mapping = await self._ticker_map()
        results: list[SearchResult] = []
        for ticker, info in mapping.items():
            title = info["title"].upper()
            score = 0.0
            if ticker == q:
                score = 100.0
            elif ticker.startswith(q):
                score = 80.0
            elif q in title:
                score = 60.0 if title.startswith(q) else 40.0
            if score:
                results.append(
                    SearchResult(
                        symbol=ticker,
                        name=info["title"],
                        cik=info["cik"],
                        source=self.id,
                        score=score,
                    )
                )
        results.sort(key=lambda r: (-r.score, len(r.symbol), r.symbol))
        return results[:limit]

    async def _submissions(self, symbol: str) -> tuple[dict[str, Any], str]:
        info = await self.resolve(symbol)
        url = f"https://data.sec.gov/submissions/CIK{info['cik']}.json"
        result = await self.http.fetch(self.id, url, category="company_profile")
        return json.loads(result.body), url

    async def _facts(self, symbol: str) -> tuple[dict[str, Any], str]:
        info = await self.resolve(symbol)
        url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{info['cik']}.json"
        result = await self.http.fetch(self.id, url, category="financials", ttl_seconds=86400)
        return json.loads(result.body), url

    # ---- profile ---------------------------------------------------------
    async def get_company_profile(self, symbol: str) -> CompanyProfile:
        sym = normalize_symbol(symbol)
        d, url = await self._submissions(sym)
        addresses = d.get("addresses") or {}
        business = addresses.get("business") or {}
        hq_parts = [
            business.get("street1"),
            business.get("city"),
            business.get("stateOrCountryDescription") or business.get("stateOrCountry"),
            business.get("zipCode"),
            business.get("countryCode"),
        ]
        hq = ", ".join(str(p) for p in hq_parts if p) or None
        exchanges = d.get("exchanges") or []
        sic = parse_number(d.get("sic"))
        former = d.get("formerNames") or []
        former_names = ", ".join(f.get("name", "") for f in former if f.get("name")) or None
        description = d.get("description") or None

        return CompanyProfile(
            symbol=sym,
            cik=d.get("cik"),
            name=self.field(d.get("name"), url=url, data_class=DataClass.REGULATORY),
            exchange=self.field(exchanges[0] if exchanges else None, url=url, data_class=DataClass.REFERENCE),
            sector=self.field(sic_sector(int(sic)) if sic is not None else None, url=url, data_class=DataClass.DERIVED, transformations=["sic_range_mapping"]),
            industry=self.field(d.get("sicDescription"), url=url, data_class=DataClass.REGULATORY),
            sic_code=self.field(d.get("sic"), url=url, data_class=DataClass.REGULATORY),
            description=self.field(description, url=url, data_class=DataClass.REGULATORY),
            headquarters=self.field(hq, url=url, data_class=DataClass.REGULATORY),
            website=self.field(d.get("website"), url=url, data_class=DataClass.REGULATORY),
            phone=self.field(d.get("phone"), url=url, data_class=DataClass.REGULATORY),
            fiscal_year_end=self.field(d.get("fiscalYearEnd"), url=url, data_class=DataClass.REGULATORY),
            state_of_incorporation=self.field(d.get("stateOfIncorporationDescription"), url=url, data_class=DataClass.REGULATORY),
            lei=self.field(d.get("lei"), url=url, data_class=DataClass.REGULATORY),
            former_names=self.field(former_names, url=url, data_class=DataClass.REGULATORY),
            category=self.field(d.get("category"), url=url, data_class=DataClass.REGULATORY),
            status=self.status(ok=True),
        )

    # ---- filings ---------------------------------------------------------
    async def get_company_filings(self, symbol: str, limit: int = 40) -> list[Filing]:
        d, _ = await self._submissions(symbol)
        cik = str(int(d["cik"]))
        recent = d.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        out: list[Filing] = []
        for i in range(min(len(forms), max(limit * 2, limit))):
            accession = recent["accessionNumber"][i]
            nodash = accession.replace("-", "")
            doc = recent.get("primaryDocument", [""])[i] or ""
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/{doc}" if doc else f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/"
            out.append(
                Filing(
                    accession=accession,
                    form=recent["form"][i],
                    filing_date=recent["filingDate"][i],
                    report_date=recent.get("reportDate", [None])[i] or None,
                    acceptance_datetime=recent.get("acceptanceDateTime", [None])[i] or None,
                    primary_document=doc or None,
                    description=recent.get("primaryDocDescription", [None])[i] or None,
                    items=recent.get("items", [None])[i] or None,
                    is_xbrl=bool(recent.get("isXBRL", [0])[i]),
                    url=url,
                )
            )
            if len(out) >= limit:
                break
        return out

    # ---- financial facts -------------------------------------------------
    async def get_financial_statements(self, symbol: str) -> Financials:
        sym = normalize_symbol(symbol)
        facts, url = await self._facts(sym)
        us_gaap = facts.get("facts", {}).get("us-gaap", {})
        dei = facts.get("facts", {}).get("dei", {})

        annual_periods, annual_data = self._build_statements(
            us_gaap, ANNUAL_FORMS, span=(330, 400), limit=5
        )
        quarterly_periods, quarterly_data = self._build_statements(
            us_gaap, QUARTERLY_FORMS, span=(75, 105), limit=8
        )

        shares = self._extract_dei_shares(dei)
        for period, value in shares.items():
            if period in annual_periods:
                annual_data.setdefault("shares_outstanding", {})[period] = StatementValue(
                    period_end=period,
                    value=value,
                    unit="shares",
                    form="10-K",
                )

        annual = self._assemble_statements(annual_periods, annual_data, url)
        quarterly = self._assemble_statements(quarterly_periods, quarterly_data, url)

        status = self.status(
            ok=bool(annual_periods or quarterly_periods),
            partial=not (annual_periods and quarterly_periods),
            reason=None if (annual_periods or quarterly_periods) else "No XBRL facts available for this filer.",
        )
        return Financials(
            symbol=sym,
            currency="USD",
            annual=annual,
            quarterly=quarterly,
            periods_annual=annual_periods,
            periods_quarterly=quarterly_periods,
            status=status,
        )

    def _extract_series(
        self,
        us_gaap: dict[str, Any],
        tags: Iterable[str],
        unit: str,
        forms: set[str],
        *,
        span: tuple[int, int] | None,
    ) -> dict[str, tuple[float, dict[str, Any], str]]:
        """Return {period_end: (value, row, tag)} with latest filing wins."""
        best: dict[str, tuple[float, dict[str, Any], str, str]] = {}
        for tag in tags:
            concept = us_gaap.get(tag)
            if not concept:
                continue
            units = concept.get("units", {})
            rows = units.get(unit) or []
            for row in rows:
                form = str(row.get("form") or "")
                if form not in forms:
                    continue
                end = str(row.get("end") or "")
                if not end:
                    continue
                if span is not None:
                    start = row.get("start")
                    if not start:
                        continue
                    try:
                        days = (date.fromisoformat(end) - date.fromisoformat(str(start))).days
                    except ValueError:
                        continue
                    if not (span[0] <= days <= span[1]):
                        continue
                else:
                    if row.get("start"):
                        continue
                value = parse_number(row.get("val"))
                if value is None:
                    continue
                filed = str(row.get("filed") or "")
                prev = best.get(end)
                if prev is None or filed > prev[3]:
                    best[end] = (value, row, tag, filed)
        return {k: (v[0], v[1], v[2]) for k, v in best.items()}

    def _build_statements(
        self,
        us_gaap: dict[str, Any],
        forms: set[str],
        *,
        span: tuple[int, int],
        limit: int,
    ) -> tuple[list[str], dict[str, dict[str, StatementValue]]]:
        lines = INCOME_LINES + BALANCE_LINES + CASHFLOW_LINES
        data: dict[str, dict[str, StatementValue]] = defaultdict(dict)
        all_periods: set[str] = set()

        for key, _label, tags, unit, kind in lines:
            series = self._extract_series(
                us_gaap, tags, unit, forms, span=span if kind == "flow" else None
            )
            for period, (value, row, tag) in series.items():
                data[key][period] = StatementValue(
                    period_end=period,
                    period_start=row.get("start"),
                    fiscal_year=row.get("fy"),
                    fiscal_period=row.get("fp"),
                    form=row.get("form"),
                    value=value,
                    unit=unit,
                )
                all_periods.add(period)

        # Derived statement lines.
        for period in list(all_periods):
            revenue = self._value(data, "revenue", period)
            cost = self._value(data, "cost_of_revenue", period)
            gross = self._value(data, "gross_profit", period)
            if gross is None and revenue is not None and cost is not None:
                self._put_derived(data, "gross_profit", period, revenue - cost, "revenue - cost_of_revenue")
            ocf = self._value(data, "operating_cash_flow", period)
            capex = self._value(data, "capex", period)
            if ocf is not None and capex is not None:
                self._put_derived(data, "free_cash_flow", period, ocf - capex, "operating_cash_flow - capex")

        periods = sorted(all_periods, reverse=True)[:limit]
        return periods, data

    @staticmethod
    def _value(data: dict[str, dict[str, StatementValue]], key: str, period: str) -> float | None:
        item = data.get(key, {}).get(period)
        return item.value if item else None

    def _put_derived(
        self,
        data: dict[str, dict[str, StatementValue]],
        key: str,
        period: str,
        value: float,
        formula: str,
    ) -> None:
        data[key][period] = StatementValue(
            period_end=period,
            value=value,
            unit="USD",
            form="derived",
        )

    def _extract_dei_shares(self, dei: dict[str, Any]) -> dict[str, float]:
        concept = dei.get("EntityCommonStockSharesOutstanding") or {}
        rows = concept.get("units", {}).get("shares") or []
        best: dict[str, tuple[float, str]] = {}
        for row in rows:
            end = str(row.get("end") or "")
            value = parse_number(row.get("val"))
            if end and value is not None:
                filed = str(row.get("filed") or "")
                if end not in best or filed > best[end][1]:
                    best[end] = (value, filed)
        return {k: v[0] for k, v in best.items()}

    def _assemble_statements(
        self,
        periods: list[str],
        data: dict[str, dict[str, StatementValue]],
        url: str,
    ) -> list[Statement]:
        def build(name: str, definitions: list[tuple[str, str, list[str], str, str]]) -> Statement:
            lines: list[StatementLine] = []
            for key, label, _tags, _unit, _kind in definitions:
                values = [data[key][p] for p in periods if p in data.get(key, {})]
                if values:
                    lines.append(StatementLine(key=key, label=label, values=values))
            return Statement(name=name, lines=lines)

        statements = [
            build("Income statement", INCOME_LINES),
            build("Balance sheet", BALANCE_LINES),
            build("Cash-flow statement", CASHFLOW_LINES),
        ]
        # Free cash flow is derived; expose it in the cash-flow statement.
        fcf = data.get("free_cash_flow", {})
        if fcf:
            values = [fcf[p] for p in periods if p in fcf]
            if values:
                for st in statements:
                    if st.name == "Cash-flow statement":
                        st.lines.append(
                            StatementLine(key="free_cash_flow", label="Free cash flow", values=values)
                        )
        shares = data.get("shares_outstanding", {})
        if shares:
            values = [shares[p] for p in periods if p in shares]
            if values:
                for st in statements:
                    if st.name == "Balance sheet":
                        st.lines.append(
                            StatementLine(key="shares_outstanding", label="Shares outstanding", values=values)
                        )
        return statements

    # ---- ratios ----------------------------------------------------------
    async def get_ratios(self, symbol: str) -> Ratios:
        fin = await self.get_financial_statements(symbol)
        info = await self.resolve(symbol)
        facts_url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{info['cik']}.json"
        annual = {s.name: s for s in fin.annual}
        periods = fin.periods_annual
        if not periods:
            return Ratios(
                symbol=fin.symbol,
                ratios=[],
                status=self.status(ok=False, reason="No annual XBRL periods available."),
            )

        def val(statement: str, key: str, period: str) -> float | None:
            for line in annual.get(statement, Statement(name="", lines=[])).lines:
                if line.key == key:
                    for v in line.values:
                        if v.period_end == period:
                            return v.value
            return None

        def f(key: str, label: str, value: float | None, formula: str, unit: str | None = None) -> RatioValue:
            return RatioValue(
                key=key,
                label=label,
                value=self.field(
                    value,
                    url=facts_url,
                    data_class=DataClass.DERIVED,
                    transformations=[formula],
                    unit=unit,
                ),
                formula=formula,
            )

        p = periods[0]
        prev = periods[1] if len(periods) > 1 else None
        revenue = val("Income statement", "revenue", p)
        gross = val("Income statement", "gross_profit", p)
        op = val("Income statement", "operating_income", p)
        net = val("Income statement", "net_income", p)
        eps = val("Income statement", "eps_diluted", p)
        assets = val("Balance sheet", "total_assets", p)
        equity = val("Balance sheet", "stockholders_equity", p)
        current_assets = val("Balance sheet", "current_assets", p)
        current_liabilities = val("Balance sheet", "current_liabilities", p)
        debt = val("Balance sheet", "long_term_debt", p)
        cfo = val("Cash-flow statement", "operating_cash_flow", p)
        capex = val("Cash-flow statement", "capex", p)
        rnd = val("Income statement", "research_development", p)

        ratios = [
            f("gross_margin", "Gross margin", safe_div(gross, revenue), "gross_profit / revenue", "%"),
            f("operating_margin", "Operating margin", safe_div(op, revenue), "operating_income / revenue", "%"),
            f("net_margin", "Net margin", safe_div(net, revenue), "net_income / revenue", "%"),
            f("return_on_equity", "Return on equity", safe_div(net, equity), "net_income / stockholders_equity", "%"),
            f("return_on_assets", "Return on assets", safe_div(net, assets), "net_income / total_assets", "%"),
            f("debt_to_equity", "Debt / equity", safe_div(debt, equity), "long_term_debt / stockholders_equity", "x"),
            f("current_ratio", "Current ratio", safe_div(current_assets, current_liabilities), "current_assets / current_liabilities", "x"),
            f("eps_diluted", "EPS (diluted)", eps, "reported EarningsPerShareDiluted", "USD/shares"),
            f("revenue_growth", "Revenue growth (YoY)", growth(revenue, val("Income statement", "revenue", prev)) if prev else None, "revenue / prior_revenue - 1", "%"),
            f("net_income_growth", "Net income growth (YoY)", growth(net, val("Income statement", "net_income", prev)) if prev else None, "net_income / prior_net_income - 1", "%"),
            f("fcf", "Free cash flow", (cfo - capex) if cfo is not None and capex is not None else None, "operating_cash_flow - capex", "USD"),
            f("fcf_margin", "FCF margin", safe_div((cfo - capex) if cfo is not None and capex is not None else None, revenue), "free_cash_flow / revenue", "%"),
            f("rnd_intensity", "R&D intensity", safe_div(rnd, revenue), "research_development / revenue", "%"),
        ]
        # Price-dependent ratios are explicitly unavailable from SEC alone.
        for key, label in [
            ("pe_ratio", "P/E ratio"),
            ("pb_ratio", "Price / book"),
            ("market_cap", "Market capitalization"),
            ("dividend_yield", "Dividend yield"),
            ("beta", "Beta"),
        ]:
            ratios.append(
                RatioValue(
                    key=key,
                    label=label,
                    value=Field.unavailable(
                        "Requires a price feed. Configure an optional price provider (ALPHAVANTAGE_API_KEY, FINNHUB_API_KEY or TWELVEDATA_API_KEY).",
                        source_id=self.id,
                        source_name=self.name,
                    ),
                    formula=None,
                )
            )

        return Ratios(
            symbol=fin.symbol,
            as_of=p,
            ratios=ratios,
            status=self.status(ok=True, partial=False),
        )

    # ---- insiders --------------------------------------------------------
    async def get_insider_transactions(self, symbol: str, limit: int = 25) -> list[InsiderTransaction]:
        d, _ = await self._submissions(symbol)
        cik = str(int(d["cik"]))
        recent = d.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        candidates: list[tuple[int, str, str]] = []
        for i, form in enumerate(forms):
            if form in {"4", "4/A"}:
                candidates.append(
                    (
                        i,
                        recent["accessionNumber"][i],
                        recent.get("primaryDocument", [""])[i] or "",
                    )
                )
            if len(candidates) >= limit:
                break

        async def parse_one(idx: int, accession: str, doc: str) -> InsiderTransaction | None:
            nodash = accession.replace("-", "")
            raw = doc.split("/")[-1] or "form4.xml"
            url = f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/{raw}"
            try:
                result = await self.http.fetch(self.id, url, category="insiders")
            except Exception as exc:  # partial failure is acceptable
                log.warning("Form 4 fetch failed for %s: %s", accession, exc)
                return None
            try:
                root = ET.fromstring(result.body)
            except ET.ParseError:
                return None

            def text(path: str) -> str | None:
                node = root.find(path)
                return node.text.strip() if node is not None and node.text else None

            owner = text(".//reportingOwner/reportingOwnerId/rptOwnerName") or "Unknown"
            rel = root.find(".//reportingOwner/reportingOwnerRelationship")
            roles: list[str] = []
            if rel is not None:
                if (rel.findtext("isDirector") or "").lower() in {"1", "true"}:
                    roles.append("Director")
                if (rel.findtext("isOfficer") or "").lower() in {"1", "true"}:
                    title = rel.findtext("officerTitle")
                    roles.append(title or "Officer")
                if (rel.findtext("isTenPercentOwner") or "").lower() in {"1", "true"}:
                    roles.append("10% owner")
            tx = root.find(".//nonDerivativeTransaction")
            if tx is None:
                tx = root.find(".//derivativeTransaction")
            if tx is None:
                return None

            def tx_text(path: str) -> str | None:
                node = tx.find(path)
                return node.text.strip() if node is not None and node.text else None

            return InsiderTransaction(
                filing_date=recent["filingDate"][idx],
                transaction_date=tx_text(".//transactionDate/value"),
                owner=owner,
                relationship=", ".join(roles) or None,
                security=tx_text(".//securityTitle/value"),
                code=tx_text(".//transactionCoding/transactionCode"),
                shares=parse_number(tx_text(".//transactionAmounts/transactionShares/value")),
                price=parse_number(tx_text(".//transactionAmounts/transactionPricePerShare/value")),
                acquired_disposed=tx_text(".//transactionAmounts/transactionAcquiredDisposedCode/value"),
                shares_after=parse_number(tx_text(".//postTransactionAmounts/sharesOwnedFollowingTransaction/value")),
                url=url,
            )

        results = await asyncio.gather(*(parse_one(*c) for c in candidates))
        return [r for r in results if r is not None]

    # ---- ownership -------------------------------------------------------
    async def get_ownership(self, symbol: str, limit: int = 25) -> list[OwnershipFiling]:
        d, _ = await self._submissions(symbol)
        cik = str(int(d["cik"]))
        recent = d.get("filings", {}).get("recent", {})
        forms = recent.get("form", [])
        wanted = {"13F-HR", "13F-HR/A", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A"}
        out: list[OwnershipFiling] = []
        for i, form in enumerate(forms):
            if form not in wanted:
                continue
            accession = recent["accessionNumber"][i]
            nodash = accession.replace("-", "")
            doc = recent.get("primaryDocument", [""])[i] or ""
            out.append(
                OwnershipFiling(
                    form=form,
                    filing_date=recent["filingDate"][i],
                    report_date=recent.get("reportDate", [None])[i] or None,
                    url=f"https://www.sec.gov/Archives/edgar/data/{cik}/{nodash}/{doc}",
                    parsed_holdings=False,
                    note="Filing list only. Parsed 13F/13D/13G holdings are not implemented; third-party filer data may not appear in issuer submissions.",
                )
            )
            if len(out) >= limit:
                break
        return out
