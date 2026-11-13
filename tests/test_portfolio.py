"""Portfolio accounting and valuation tests."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from meridian.core.db import Database
from meridian.core.models import DataClass
from meridian.core.portfolio import PortfolioService, compute_positions
from tests.conftest import run


def tx(tid, symbol, side, quantity, price, fees=0, trade_date="2024-01-01"):
    return {
        "id": tid,
        "symbol": symbol,
        "side": side,
        "quantity": quantity,
        "price": price,
        "fees": fees,
        "trade_date": trade_date,
    }


def test_weighted_average_cost_and_fees():
    positions = compute_positions(
        [
            tx(1, "AAPL", "BUY", 10, 100, 10),
            tx(2, "AAPL", "BUY", 10, 120, 0),
        ]
    )
    pos = positions["AAPL"]
    assert pos["quantity"] == 20
    assert pos["cost_basis"] == 2210
    assert pos["avg_cost"] == pytest.approx(110.5)


def test_sell_realizes_pnl_and_reduces_basis():
    positions = compute_positions(
        [
            tx(1, "AAPL", "BUY", 10, 100),
            tx(2, "AAPL", "BUY", 10, 120),
            tx(3, "AAPL", "SELL", 5, 150, 5),
        ]
    )
    pos = positions["AAPL"]
    assert pos["quantity"] == 15
    assert pos["cost_basis"] == pytest.approx(15 * 110)
    assert pos["realized_pnl"] == pytest.approx(5 * 150 - 5 - 5 * 110)
    assert pos["warnings"] == []


def test_oversell_is_clamped_and_warned():
    positions = compute_positions(
        [
            tx(1, "AAPL", "BUY", 5, 100),
            tx(2, "AAPL", "SELL", 10, 120),
        ]
    )
    pos = positions["AAPL"]
    assert pos["quantity"] == 0
    assert pos["cost_basis"] == 0
    assert pos["warnings"]
    assert "clamped" in pos["warnings"][0]


def test_dividend_and_unknown_side():
    positions = compute_positions(
        [
            tx(1, "AAPL", "BUY", 10, 100),
            tx(2, "AAPL", "DIVIDEND", 10, 2, 1),
            tx(3, "AAPL", "SPLIT", 2, 0),
        ]
    )
    pos = positions["AAPL"]
    assert pos["dividends"] == pytest.approx(19)
    assert pos["quantity"] == 10
    assert any("Unknown transaction side" in w for w in pos["warnings"])


def test_transactions_sorted_by_date_then_id():
    positions = compute_positions(
        [
            tx(2, "AAPL", "SELL", 5, 150, trade_date="2024-02-01"),
            tx(1, "AAPL", "BUY", 10, 100, trade_date="2024-01-01"),
        ]
    )
    assert positions["AAPL"]["quantity"] == 5


class NoPriceRegistry:
    def price_provider(self):
        return None


class FakeQuote:
    def __init__(self, price):
        self.price = SimpleNamespace(value=price, data_class=DataClass.DELAYED)
        self.quote_time = SimpleNamespace(value="2024-01-02T15:59:00Z")


class FakePrice:
    id = "fake_price"

    async def get_quote(self, symbol):
        return FakeQuote(150.0)


class FakePriceRegistry:
    def price_provider(self):
        return FakePrice()


def make_service(tmp_path, registry):
    db = Database(tmp_path / "p.db")
    pid = db.create_portfolio("Core")["id"]
    db.add_transaction(
        pid,
        {"symbol": "AAPL", "side": "BUY", "quantity": 10, "price": 100, "fees": 10, "trade_date": "2024-01-01"},
    )
    return PortfolioService(db, registry), pid


def test_portfolio_without_price_provider_is_explicitly_partial(tmp_path):
    svc, pid = make_service(tmp_path, NoPriceRegistry())
    result = run(svc.get(pid))
    assert result is not None
    assert result["summary"]["cost_basis"] == 1010
    assert result["summary"]["market_value"] == 0
    assert result["summary"]["unrealized_pnl"] is None
    assert result["summary"]["valuation_complete"] is False
    assert result["positions"][0]["last_price"] is None
    assert "No price provider" in result["positions"][0]["reason"]


def test_portfolio_valuation_with_fake_price(tmp_path):
    svc, pid = make_service(tmp_path, FakePriceRegistry())
    result = run(svc.get(pid))
    assert result is not None
    pos = result["positions"][0]
    assert pos["last_price"] == 150
    assert pos["market_value"] == 1500
    assert pos["unrealized_pnl"] == pytest.approx(490)
    assert pos["allocation"] == pytest.approx(1.0)
    assert result["summary"]["valuation_complete"] is True
    assert result["summary"]["market_value"] == 1500
    assert result["summary"]["unrealized_pct"] == pytest.approx(490 / 1010)


def test_missing_portfolio_returns_none(tmp_path):
    svc = PortfolioService(Database(tmp_path / "x.db"), NoPriceRegistry())
    assert run(svc.get(999)) is None
