"""Nasdaq Trader symbol directory — reference data, never quotes."""

from __future__ import annotations

import logging

from ..core.models import DataClass, SearchResult
from .base import Provider

log = logging.getLogger("meridian.nasdaq")

EXCHANGE_CODES = {
    "N": "NYSE",
    "A": "NYSE American",
    "P": "NYSE Arca",
    "Z": "Cboe BZX",
    "V": "IEX",
    "F": "Foreign",
    "": "NASDAQ",
}


class NasdaqTraderProvider(Provider):
    id = "nasdaq_trader"
    name = "Nasdaq Trader Symbol Directory"
    data_class = DataClass.REFERENCE
    capabilities = frozenset({"symbol_directory", "listing_metadata", "search"})
    key_env = None

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._symbols: dict[str, dict] | None = None

    async def _load(self) -> dict[str, dict]:
        if self._symbols is not None:
            return self._symbols
        symbols: dict[str, dict] = {}
        nasdaq = await self.http.fetch(
            self.id,
            "https://www.nasdaqtrader.com/dynamic/SymDir/nasdaqlisted.txt",
            category="symbol_directory",
            ttl_seconds=86400,
        )
        for row in self._parse_pipe(nasdaq.body):
            sym = (row.get("Symbol") or "").strip().upper()
            if not sym:
                continue
            symbols[sym] = {
                "symbol": sym,
                "name": (row.get("Security Name") or "").strip(),
                "exchange": "NASDAQ",
                "market_category": row.get("Market Category"),
                "test_issue": row.get("Test Issue") == "Y",
                "financial_status": row.get("Financial Status"),
                "round_lot": row.get("Round Lot Size"),
                "etf": row.get("ETF") == "Y",
                "source": self.id,
            }

        other = await self.http.fetch(
            self.id,
            "https://www.nasdaqtrader.com/dynamic/SymDir/otherlisted.txt",
            category="symbol_directory",
            ttl_seconds=86400,
        )
        for row in self._parse_pipe(other.body):
            sym = (row.get("ACT Symbol") or "").strip().upper()
            if not sym:
                continue
            code = (row.get("Exchange") or "").strip()
            symbols.setdefault(
                sym,
                {
                    "symbol": sym,
                    "name": (row.get("Security Name") or "").strip(),
                    "exchange": EXCHANGE_CODES.get(code, code or "Other"),
                    "market_category": None,
                    "test_issue": row.get("Test Issue") == "Y",
                    "financial_status": None,
                    "round_lot": row.get("Round Lot Size"),
                    "etf": row.get("ETF") == "Y",
                    "source": self.id,
                },
            )
        self._symbols = symbols
        return symbols

    @staticmethod
    def _parse_pipe(text: str) -> list[dict[str, str]]:
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if not lines:
            return []
        header = lines[0].split("|")
        rows: list[dict[str, str]] = []
        for line in lines[1:]:
            if line.startswith("File Creation Time"):
                continue
            parts = line.split("|")
            if len(parts) < len(header):
                parts += [""] * (len(header) - len(parts))
            rows.append(dict(zip(header, parts)))
        return rows

    async def get_listing(self, symbol: str) -> dict | None:
        symbols = await self._load()
        return symbols.get(symbol.upper())

    async def list_symbols(self, *, limit: int = 5000, offset: int = 0, include_test: bool = False) -> list[dict]:
        symbols = await self._load()
        rows = [
            s
            for s in symbols.values()
            if include_test or not s["test_issue"]
        ]
        rows.sort(key=lambda s: s["symbol"])
        return rows[offset : offset + limit]

    async def count(self) -> int:
        return len(await self._load())

    async def search(self, query: str, limit: int = 20) -> list[SearchResult]:
        q = (query or "").strip().upper()
        if not q:
            return []
        symbols = await self._load()
        results: list[SearchResult] = []
        for sym, row in symbols.items():
            name = row["name"].upper()
            score = 0.0
            if sym == q:
                score = 100.0
            elif sym.startswith(q):
                score = 80.0
            elif q in name:
                score = 60.0 if name.startswith(q) else 40.0
            if score:
                results.append(
                    SearchResult(
                        symbol=sym,
                        name=row["name"],
                        exchange=row["exchange"],
                        source=self.id,
                        score=score,
                    )
                )
        results.sort(key=lambda r: (-r.score, len(r.symbol), r.symbol))
        return results[:limit]
