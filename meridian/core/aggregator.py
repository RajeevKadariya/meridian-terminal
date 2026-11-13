"""Aggregation layer: partial success, section status, source attribution."""

from __future__ import annotations

import asyncio
import logging
import re
from datetime import date, timedelta
from typing import Any, Iterable

from ..providers.base import Provider
from ..providers.registry import ProviderRegistry
from .http import REFRESH_CONTEXT
from .models import (
    CompanyProfile,
    DataClass,
    EconomicSeries,
    Filing,
    Financials,
    HistorySeries,
    InsiderTransaction,
    MarketOverview,
    NewsItem,
    OwnershipFiling,
    ProviderError as ProviderErrorModel,
    Quote,
    Ratios,
    SearchResult,
    SectionStatus,
    StockFull,
    iso,
)
from .normalize import SymbolError as InvalidSymbolError
from .normalize import normalize_symbol

log = logging.getLogger("meridian.aggregator")

ALL_GROUPS = {
    "profile",
    "quote",
    "history",
    "financials",
    "ratios",
    "filings",
    "insiders",
    "ownership",
    "news",
}


def error_status(provider_id: str, exc: Exception, data_class: DataClass = DataClass.UNAVAILABLE) -> SectionStatus:
    return SectionStatus(
        ok=False,
        partial=True,
        data_class=data_class,
        sources=[provider_id],
        errors=[ProviderErrorModel(provider=provider_id, message=str(exc))],
        reason=str(exc),
    )


def unavailable_status(reason: str, data_class: DataClass = DataClass.UNAVAILABLE) -> SectionStatus:
    return SectionStatus(ok=False, data_class=data_class, reason=reason)


class StockAggregator:
    def __init__(self, registry: ProviderRegistry):
        self.registry = registry

    # ---- symbol resolution ----------------------------------------------
    async def resolve(self, symbol: str) -> dict[str, Any]:
        sym = normalize_symbol(symbol)
        info: dict[str, Any] = {
            "symbol": sym,
            "cik": None,
            "name": sym,
            "exchange": None,
            "in_sec": False,
            "in_nasdaq": False,
        }
        sec = self.registry.sec()
        if sec:
            try:
                row = await sec.resolve(sym)
                info.update(cik=row["cik"], name=row["title"], in_sec=True)
            except Exception:
                pass
        nasdaq = self.registry.nasdaq()
        if nasdaq:
            try:
                listing = await nasdaq.get_listing(sym)
                if listing:
                    info["in_nasdaq"] = True
                    info["exchange"] = listing["exchange"]
                    if not info["in_sec"]:
                        info["name"] = listing["name"]
            except Exception:
                pass
        if not info["in_sec"] and not info["in_nasdaq"] and not self.registry.price_provider():
            raise InvalidSymbolError(
                f"Unknown ticker {sym}. It is not in the SEC or Nasdaq directory and no price provider is configured."
            )
        return info

    # ---- generic call wrapper -------------------------------------------
    async def _call(
        self,
        provider: Provider | None,
        method: str,
        *args: Any,
        data_class: DataClass = DataClass.UNAVAILABLE,
        **kwargs: Any,
    ) -> tuple[Any, SectionStatus]:
        if provider is None:
            return None, unavailable_status("No enabled provider is available for this section.", data_class)
        try:
            value = await getattr(provider, method)(*args, **kwargs)
            if value is None:
                return None, unavailable_status("Provider returned no data.", data_class)
            if hasattr(value, "status") and isinstance(value.status, SectionStatus):
                return value, value.status
            return value, SectionStatus(ok=True, data_class=data_class, sources=[provider.id])
        except Exception as exc:
            log.warning("%s.%s failed: %s", provider.id, method, exc)
            return None, error_status(provider.id, exc, data_class)

    # ---- stock research --------------------------------------------------
    async def full(
        self,
        symbol: str,
        *,
        period: str = "1y",
        interval: str = "daily",
        groups: Iterable[str] | None = None,
        refresh: bool = False,
    ) -> StockFull:
        selected = set(groups) if groups else set(ALL_GROUPS)
        unknown = selected - ALL_GROUPS
        if unknown:
            raise ValueError(f"Unknown field groups: {sorted(unknown)}")
        token = REFRESH_CONTEXT.set(refresh)
        try:
            info = await self.resolve(symbol)
            sym = info["symbol"]
            sec = self.registry.sec()
            price = self.registry.price_provider()
            news_provider = self.registry.news()

            tasks: dict[str, Any] = {}
            if "profile" in selected:
                tasks["profile"] = self._call(sec, "get_company_profile", sym, data_class=DataClass.REGULATORY)
            if "quote" in selected:
                tasks["quote"] = self._call(price, "get_quote", sym, data_class=DataClass.DELAYED)
            if "history" in selected:
                tasks["history"] = self._call(
                    price, "get_historical_prices", sym, period, interval, data_class=DataClass.EOD
                )
            if "financials" in selected:
                tasks["financials"] = self._call(sec, "get_financial_statements", sym, data_class=DataClass.REGULATORY)
            if "ratios" in selected:
                tasks["ratios"] = self._call(sec, "get_ratios", sym, data_class=DataClass.DERIVED)
            if "filings" in selected:
                tasks["filings"] = self._call(sec, "get_company_filings", sym, 40, data_class=DataClass.REGULATORY)
            if "insiders" in selected:
                tasks["insiders"] = self._call(sec, "get_insider_transactions", sym, 25, data_class=DataClass.REGULATORY)
            if "ownership" in selected:
                tasks["ownership"] = self._call(sec, "get_ownership", sym, 25, data_class=DataClass.REGULATORY)
            if "news" in selected:
                tasks["news"] = self._call(news_provider, "get_news", 120, data_class=DataClass.HISTORICAL)

            keys = list(tasks)
            values = await asyncio.gather(*(tasks[k] for k in keys))
            result: dict[str, Any] = dict(zip(keys, values))

            profile: CompanyProfile | None = result.get("profile", (None, None))[0]
            filings: list[Filing] = result.get("filings", ([], None))[0] or []
            news_raw: list[NewsItem] = result.get("news", ([], None))[0] or []
            name = (profile.name.value if profile and profile.name.available else info["name"]) or sym
            news = self._filter_news(news_raw, sym, name) if "news" in selected else []

            sections: dict[str, SectionStatus] = {}
            for key in keys:
                value, status = result[key]
                sections[key] = status
            if "news" in selected:
                status = sections.get("news") or SectionStatus(ok=True, data_class=DataClass.HISTORICAL)
                if status.ok and not news:
                    status = SectionStatus(
                        ok=True,
                        partial=True,
                        data_class=DataClass.HISTORICAL,
                        sources=status.sources,
                        reason="No symbol-specific stories in the current feed window.",
                    )
                sections["news"] = status

            events = self._events(filings)
            return StockFull(
                symbol=sym,
                generated_at=iso(),
                profile=profile,
                quote=result.get("quote", (None, None))[0],
                history=result.get("history", (None, None))[0],
                financials=result.get("financials", (None, None))[0],
                ratios=result.get("ratios", (None, None))[0],
                filings=filings,
                insiders=result.get("insiders", ([], None))[0] or [],
                ownership=result.get("ownership", ([], None))[0] or [],
                news=news,
                events=events,
                sections=sections,
            )
        finally:
            REFRESH_CONTEXT.reset(token)

    @staticmethod
    def _filter_news(items: list[NewsItem], symbol: str, name: str) -> list[NewsItem]:
        sym = symbol.lower()
        tokens = [t.lower() for t in re.split(r"[^A-Za-z0-9]+", name) if len(t) > 2]
        stop = {"inc", "corp", "corporation", "company", "the", "and", "plc", "ltd", "holdings", "group", "class"}
        tokens = [t for t in tokens if t not in stop][:5]
        out: list[NewsItem] = []
        for item in items:
            haystack = f"{item.title} {item.summary or ''}".lower()
            if sym in haystack or any(t in haystack for t in tokens):
                out.append(item)
        return out

    @staticmethod
    def _events(filings: list[Filing]) -> dict[str, Any]:
        annual = next((f for f in filings if f.form in {"10-K", "20-F", "40-F"}), None)
        quarterly = next((f for f in filings if f.form in {"10-Q", "6-K"}), None)
        current = [f for f in filings if f.form == "8-K"][:5]
        estimate = None
        if quarterly:
            try:
                estimate = (date.fromisoformat(quarterly.filing_date) + timedelta(days=91)).isoformat()
            except ValueError:
                estimate = None
        return {
            "last_annual_report": annual.model_dump() if annual else None,
            "last_quarterly_report": quarterly.model_dump() if quarterly else None,
            "recent_current_reports": [f.model_dump() for f in current],
            "next_earnings_estimate": (
                {
                    "date": estimate,
                    "basis": "last 10-Q/6-K filing date + 91 days",
                    "data_class": "estimated",
                    "note": "Heuristic only. Not a company-confirmed earnings date.",
                }
                if estimate
                else None
            ),
        }

    # ---- individual sections --------------------------------------------
    async def quote(self, symbol: str) -> tuple[Quote | None, SectionStatus]:
        price = self.registry.price_provider()
        return await self._call(price, "get_quote", normalize_symbol(symbol), data_class=DataClass.DELAYED)

    async def history(self, symbol: str, period: str, interval: str) -> tuple[HistorySeries | None, SectionStatus]:
        price = self.registry.price_provider()
        return await self._call(
            price, "get_historical_prices", normalize_symbol(symbol), period, interval, data_class=DataClass.EOD
        )

    async def financials(self, symbol: str) -> tuple[Financials | None, SectionStatus]:
        return await self._call(
            self.registry.sec(), "get_financial_statements", normalize_symbol(symbol), data_class=DataClass.REGULATORY
        )

    async def ratios(self, symbol: str) -> tuple[Ratios | None, SectionStatus]:
        return await self._call(self.registry.sec(), "get_ratios", normalize_symbol(symbol), data_class=DataClass.DERIVED)

    async def filings(self, symbol: str, limit: int = 40) -> tuple[list[Filing], SectionStatus]:
        return await self._call(
            self.registry.sec(), "get_company_filings", normalize_symbol(symbol), limit, data_class=DataClass.REGULATORY
        )

    async def insiders(self, symbol: str, limit: int = 25) -> tuple[list[InsiderTransaction], SectionStatus]:
        return await self._call(
            self.registry.sec(), "get_insider_transactions", normalize_symbol(symbol), limit, data_class=DataClass.REGULATORY
        )

    async def ownership(self, symbol: str, limit: int = 25) -> tuple[list[OwnershipFiling], SectionStatus]:
        return await self._call(
            self.registry.sec(), "get_ownership", normalize_symbol(symbol), limit, data_class=DataClass.REGULATORY
        )

    async def stock_news(self, symbol: str, limit: int = 40) -> tuple[list[NewsItem], SectionStatus]:
        provider = self.registry.news()
        if provider is None:
            return [], unavailable_status("No news provider is enabled.")
        try:
            info = await self.resolve(symbol)
            raw = await provider.get_news(limit=150)
            filtered = self._filter_news(raw, info["symbol"], info["name"])
            return filtered[:limit], SectionStatus(ok=True, data_class=DataClass.HISTORICAL, sources=[provider.id])
        except Exception as exc:
            return [], error_status("rss_news", exc, DataClass.HISTORICAL)

    # ---- search ----------------------------------------------------------
    async def search(self, query: str, limit: int = 20) -> list[SearchResult]:
        sec = self.registry.sec()
        nasdaq = self.registry.nasdaq()
        jobs = []
        if sec:
            jobs.append(sec.search(query, limit * 2))
        if nasdaq:
            jobs.append(nasdaq.search(query, limit * 2))
        if not jobs:
            return []
        batches = await asyncio.gather(*jobs, return_exceptions=True)
        merged: dict[str, SearchResult] = {}
        for batch in batches:
            if isinstance(batch, Exception):
                continue
            for item in batch:
                existing = merged.get(item.symbol)
                if existing is None or item.score > existing.score:
                    merged[item.symbol] = item
                elif existing and item.exchange and not existing.exchange:
                    existing.exchange = item.exchange
        results = sorted(merged.values(), key=lambda r: (-r.score, len(r.symbol), r.symbol))
        return results[:limit]

    # ---- market overview -------------------------------------------------
    async def market_overview(self) -> MarketOverview:
        fred = self.registry.fred()
        news = self.registry.news()
        treasury = self.registry.get("us_treasury")
        frankfurter = self.registry.get("frankfurter")

        indices_task = self._call(fred, "get_indices", data_class=DataClass.EOD)
        rates_task = self._call(fred, "get_rates", data_class=DataClass.EOD)
        macro_task = self._call(fred, "get_macro", data_class=DataClass.HISTORICAL)
        fx_task = self._call(fred, "get_fx", data_class=DataClass.EOD)
        fx_spot_task = self._call(frankfurter, "get_latest", data_class=DataClass.EOD)
        treasury_task = self._call(treasury, "get_yield_curve", data_class=DataClass.EOD)
        news_task = self._call(news, "get_news", 30, data_class=DataClass.HISTORICAL)

        (
            (indices, s_indices),
            (rates, s_rates),
            (macro, s_macro),
            (fx, s_fx),
            (fx_spot, s_fx_spot),
            (curve, s_curve),
            (news_items, s_news),
        ) = await asyncio.gather(
            indices_task,
            rates_task,
            macro_task,
            fx_task,
            fx_spot_task,
            treasury_task,
            news_task,
        )

        price = self.registry.price_provider()
        movers_reason = (
            "Gainers/losers/most-active require a quote feed. "
            + ("A price provider is configured, but broad-market scanning is not enabled in this release." if price else "Configure an optional price provider (FINNHUB_API_KEY, TWELVEDATA_API_KEY or ALPHAVANTAGE_API_KEY) to enable it.")
        )
        sectors_reason = (
            "Sector performance requires a broad quote feed plus a sector classification feed. "
            "Not available from the default keyless sources."
        )
        return MarketOverview(
            generated_at=iso(),
            indices=indices or [],
            rates=rates or [],
            fx=fx or [],
            fx_spot=fx_spot,
            treasury=curve,
            macro=macro or [],
            movers={
                "available": False,
                "reason": movers_reason,
                "required_capability": "quote",
                "configured_price_provider": price.id if price else None,
            },
            sectors={
                "available": False,
                "reason": sectors_reason,
                "required_capability": "quote + sector_feed",
            },
            breadth={
                "available": False,
                "reason": "Market breadth (advancers/decliners, new highs/lows) requires a broad quote feed.",
            },
            calendar={
                "available": False,
                "reason": "A reliable keyless economic calendar is not available from the approved sources. FRED release dates require an API key.",
            },
            news=news_items or [],
            status={
                "indices": s_indices,
                "rates": s_rates,
                "macro": s_macro,
                "fx": s_fx,
                "fx_spot": s_fx_spot,
                "treasury": s_curve,
                "news": s_news,
            },
            notes=[
                "Index values from FRED are end-of-day observations, not real-time quotes.",
                "FRED series may carry third-party copyright; source and series id are preserved.",
            ],
        )

    # ---- economics -------------------------------------------------------
    async def economics(self) -> dict[str, Any]:
        fred = self.registry.fred()
        bls = self.registry.get("bls")
        world_bank = self.registry.get("world_bank")
        dbnomics = self.registry.get("dbnomics")
        ecb = self.registry.get("ecb")
        treasury = self.registry.get("us_treasury")

        macro_task = self._call(fred, "get_macro", data_class=DataClass.HISTORICAL)
        rates_task = self._call(fred, "get_rates", data_class=DataClass.EOD)
        labour_task = self._call(bls, "get_labour_dashboard", data_class=DataClass.HISTORICAL)
        wb_task = self._call(world_bank, "get_indicator", "NY.GDP.MKTP.KD.ZG", data_class=DataClass.HISTORICAL)
        wb_infl_task = self._call(world_bank, "get_indicator", "FP.CPI.TOTL.ZG", data_class=DataClass.HISTORICAL)
        dbn_task = self._call(dbnomics, "get_curated", data_class=DataClass.HISTORICAL)
        ecb_task = self._call(ecb, "get_curated", data_class=DataClass.HISTORICAL)
        curve_task = self._call(treasury, "get_yield_curve", data_class=DataClass.EOD)

        (
            (macro, s_macro),
            (rates, s_rates),
            (labour, s_labour),
            (wb, s_wb),
            (wb_infl, s_wb_infl),
            (dbn, s_dbn),
            (ecb_series, s_ecb),
            (curve, s_curve),
        ) = await asyncio.gather(
            macro_task,
            rates_task,
            labour_task,
            wb_task,
            wb_infl_task,
            dbn_task,
            ecb_task,
            curve_task,
        )

        catalogs = {
            "fred": fred.catalog() if fred else [],
            "bls": bls.catalog() if bls else [],
            "world_bank": world_bank.catalog() if world_bank else [],
            "dbnomics": dbnomics.catalog() if dbnomics else [],
        }
        return {
            "generated_at": iso(),
            "macro": macro or [],
            "rates": rates or [],
            "labour": labour or [],
            "global": (wb or []) + (wb_infl or []),
            "international": (dbn or []) + (ecb_series or []),
            "yield_curve": curve,
            "catalogs": catalogs,
            "status": {
                "macro": s_macro,
                "rates": s_rates,
                "labour": s_labour,
                "world_bank_growth": s_wb,
                "world_bank_inflation": s_wb_infl,
                "dbnomics": s_dbn,
                "ecb": s_ecb,
                "yield_curve": s_curve,
            },
        }

    # ---- screener --------------------------------------------------------
    async def screener(
        self,
        *,
        q: str | None = None,
        exchange: str | None = None,
        etf: bool | None = None,
        include_test: bool = False,
        sort: str = "symbol",
        direction: str = "asc",
        limit: int = 50,
        offset: int = 0,
        enrich: bool = False,
        enrich_limit: int = 25,
    ) -> dict[str, Any]:
        nasdaq = self.registry.nasdaq()
        if nasdaq is None:
            return {
                "results": [],
                "total": 0,
                "limit": limit,
                "offset": offset,
                "status": unavailable_status("Nasdaq symbol directory is not enabled.").model_dump(),
                "unavailable_filters": ["all"],
            }
        try:
            universe = await nasdaq.list_symbols(limit=100000, include_test=include_test)
        except Exception as exc:
            return {
                "results": [],
                "total": 0,
                "limit": limit,
                "offset": offset,
                "status": error_status("nasdaq_trader", exc, DataClass.REFERENCE).model_dump(),
                "unavailable_filters": ["all"],
            }
        rows = universe
        if q:
            qq = q.upper()
            rows = [r for r in rows if qq in r["symbol"] or qq in r["name"].upper()]
        if exchange:
            rows = [r for r in rows if r["exchange"].upper() == exchange.upper()]
        if etf is not None:
            rows = [r for r in rows if bool(r["etf"]) is etf]
        rows.sort(key=lambda r: str(r.get(sort, r["symbol"])).lower(), reverse=direction == "desc")
        total = len(rows)
        page = rows[offset : offset + limit]

        unavailable = [
            "price",
            "volume",
            "daily_change",
            "market_cap",
            "pe_ratio",
            "eps",
            "dividend_yield",
            "beta",
            "fifty_two_week_performance",
            "sector",
            "industry",
        ]
        notes = [
            "This screener filters the Nasdaq Trader symbol directory (reference data).",
            "Price, valuation and performance filters require an optional price provider and are not applied.",
        ]
        price = self.registry.price_provider()
        if enrich and price and page:
            sem = asyncio.Semaphore(4)

            async def enrich_one(row: dict) -> dict:
                async with sem:
                    try:
                        quote = await price.get_quote(row["symbol"])
                        row = dict(row)
                        row["quote"] = {
                            "price": quote.price.value,
                            "change_percent": quote.change_percent.value,
                            "volume": quote.volume.value,
                            "market_cap": quote.market_cap.value,
                            "pe_ratio": quote.pe_ratio.value,
                            "data_class": quote.price.data_class.value,
                            "source": price.id,
                        }
                    except Exception:
                        row = dict(row)
                        row["quote"] = None
                    return row

            page = list(await asyncio.gather(*(enrich_one(r) for r in page[: max(1, min(enrich_limit, 50))])))
            notes.append(f"Quotes enriched for {len(page)} rows via {price.id}; free tiers may be delayed.")
        return {
            "results": page,
            "total": total,
            "limit": limit,
            "offset": offset,
            "status": SectionStatus(ok=True, data_class=DataClass.REFERENCE, sources=["nasdaq_trader"]).model_dump(),
            "unavailable_filters": unavailable,
            "notes": notes,
        }

    # ---- comparison ------------------------------------------------------
    async def compare(self, symbols: list[str], *, period: str = "1y") -> list[StockFull]:
        symbols = symbols[:8]
        results = await asyncio.gather(
            *(
                self.full(
                    s,
                    period=period,
                    groups={"profile", "quote", "history", "financials", "ratios"},
                )
                for s in symbols
            ),
            return_exceptions=True,
        )
        out: list[StockFull] = []
        for symbol, item in zip(symbols, results):
            if isinstance(item, Exception):
                out.append(
                    StockFull(
                        symbol=symbol,
                        generated_at=iso(),
                        sections={"error": error_status("meridian", item)},
                    )
                )
            else:
                out.append(item)
        return out
