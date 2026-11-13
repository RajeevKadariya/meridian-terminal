"""Aggregator partial-success, news filtering and event heuristics."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from meridian.core.aggregator import StockAggregator, error_status, unavailable_status
from meridian.core.models import DataClass, Filing, NewsItem, SearchResult, SectionStatus
from meridian.core.normalize import SymbolError
from tests.conftest import run


class FakeRegistry:
    def __init__(self, sec=None, nasdaq=None, price=None, news=None):
        self._sec = sec
        self._nasdaq = nasdaq
        self._price = price
        self._news = news

    def sec(self):
        return self._sec

    def nasdaq(self):
        return self._nasdaq

    def price_provider(self):
        return self._price

    def news(self):
        return self._news


def test_unavailable_status_shape():
    status = unavailable_status("No provider", DataClass.EOD)
    assert status.ok is False
    assert status.data_class is DataClass.EOD
    assert status.reason == "No provider"


def test_error_status_shape():
    status = error_status("fred", RuntimeError("boom"), DataClass.EOD)
    assert status.ok is False
    assert status.partial is True
    assert status.errors[0].provider == "fred"
    assert status.errors[0].message == "boom"


def test_call_with_no_provider_is_unavailable():
    agg = StockAggregator(FakeRegistry())
    value, status = run(agg._call(None, "get_quote", "AAPL", data_class=DataClass.DELAYED))
    assert value is None
    assert status.ok is False
    assert "No enabled provider" in status.reason


def test_call_wraps_provider_exception():
    class Broken:
        id = "broken"

        async def get_quote(self, symbol):
            raise RuntimeError("upstream down")

    agg = StockAggregator(FakeRegistry())
    value, status = run(agg._call(Broken(), "get_quote", "AAPL", data_class=DataClass.DELAYED))
    assert value is None
    assert status.ok is False
    assert status.errors[0].provider == "broken"


def test_call_returns_value_and_status():
    class Good:
        id = "good"

        async def get_quote(self, symbol):
            return {"symbol": symbol}

    agg = StockAggregator(FakeRegistry())
    value, status = run(agg._call(Good(), "get_quote", "AAPL", data_class=DataClass.DELAYED))
    assert value == {"symbol": "AAPL"}
    assert status.ok is True
    assert status.sources == ["good"]


def news(title, summary="", url="https://example.test/1"):
    return NewsItem(
        id="1",
        title=title,
        url=url,
        source="Example",
        published_at="2024-01-02T00:00:00Z",
        summary=summary,
        category="markets",
        symbols=[],
    )


def test_filter_news_by_symbol_and_name_tokens():
    items = [
        news("Apple launches a product", "AAPL shares rise"),
        news("Microsoft announces results", "MSFT beats estimates"),
        news("Unrelated market wrap", "Stocks were mixed"),
    ]
    filtered = StockAggregator._filter_news(items, "AAPL", "Apple Inc.")
    assert [i.title for i in filtered] == ["Apple launches a product"]


def test_events_annual_quarterly_and_estimate():
    filings = [
        Filing(
            accession="1",
            form="10-K",
            filing_date="2024-02-01",
            url="https://sec.test/10k",
        ),
        Filing(
            accession="2",
            form="10-Q",
            filing_date="2024-05-01",
            url="https://sec.test/10q",
        ),
        Filing(
            accession="3",
            form="8-K",
            filing_date="2024-06-01",
            url="https://sec.test/8k",
        ),
    ]
    events = StockAggregator._events(filings)
    assert events["last_annual_report"]["form"] == "10-K"
    assert events["last_quarterly_report"]["form"] == "10-Q"
    assert events["recent_current_reports"][0]["form"] == "8-K"
    assert events["next_earnings_estimate"]["date"] == "2024-07-31"
    assert events["next_earnings_estimate"]["data_class"] == "estimated"


def test_resolve_rejects_invalid_symbol_before_network():
    agg = StockAggregator(FakeRegistry())
    with pytest.raises(SymbolError):
        run(agg.resolve("123"))


def test_search_merges_and_tolerates_partial_failure():
    class Sec:
        async def search(self, query, limit):
            return [
                SearchResult(symbol="AAPL", name="Apple", exchange="NASDAQ", cik="320193", source="sec_edgar", score=10),
            ]

    class Nasdaq:
        async def search(self, query, limit):
            raise RuntimeError("directory down")

    agg = StockAggregator(FakeRegistry(sec=Sec(), nasdaq=Nasdaq()))
    results = run(agg.search("apple"))
    assert len(results) == 1
    assert results[0].symbol == "AAPL"


def test_screener_filters_reference_rows_without_price_enrichment():
    class Nasdaq:
        async def list_symbols(self, limit=100000, include_test=False):
            return [
                {"symbol": "AAPL", "name": "Apple Inc.", "exchange": "NASDAQ", "etf": False, "test_issue": False},
                {"symbol": "MSFT", "name": "Microsoft Corp.", "exchange": "NASDAQ", "etf": False, "test_issue": False},
                {"symbol": "SPY", "name": "SPDR S&P 500 ETF", "exchange": "NYSE Arca", "etf": True, "test_issue": False},
            ]

    agg = StockAggregator(FakeRegistry(nasdaq=Nasdaq()))
    result = run(agg.screener(etf=True, limit=10))
    assert result["total"] == 1
    assert result["results"][0]["symbol"] == "SPY"
    assert "price" in result["unavailable_filters"]


def test_screener_reports_missing_directory():
    agg = StockAggregator(FakeRegistry())
    result = run(agg.screener())
    assert result["results"] == []
    assert result["status"]["ok"] is False
