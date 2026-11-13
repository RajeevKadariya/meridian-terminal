"""Portfolio positions, valuation and allocation (local SQLite only)."""

from __future__ import annotations

import asyncio
from typing import Any

from ..providers.registry import ProviderRegistry
from .db import Database
from .models import DataClass, SectionStatus, iso


def compute_positions(transactions: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Weighted-average-cost position accounting."""
    positions: dict[str, dict[str, Any]] = {}
    for tx in sorted(transactions, key=lambda t: (t["trade_date"], t["id"])):
        symbol = tx["symbol"].upper()
        pos = positions.setdefault(
            symbol,
            {
                "symbol": symbol,
                "quantity": 0.0,
                "avg_cost": 0.0,
                "cost_basis": 0.0,
                "realized_pnl": 0.0,
                "dividends": 0.0,
                "fees": 0.0,
                "transactions": 0,
                "warnings": [],
            },
        )
        qty = float(tx["quantity"])
        price = float(tx["price"])
        fees = float(tx.get("fees") or 0)
        side = tx["side"].upper()
        pos["transactions"] += 1
        pos["fees"] += fees
        if side == "BUY":
            new_qty = pos["quantity"] + qty
            pos["cost_basis"] += qty * price + fees
            pos["quantity"] = new_qty
            pos["avg_cost"] = pos["cost_basis"] / new_qty if new_qty else 0.0
        elif side == "SELL":
            sell_qty = min(qty, pos["quantity"])
            if qty > pos["quantity"]:
                pos["warnings"].append(
                    f"Sell of {qty} {symbol} exceeds held quantity {pos['quantity']}; clamped for accounting."
                )
            proceeds = sell_qty * price - fees
            cost_removed = sell_qty * pos["avg_cost"]
            pos["realized_pnl"] += proceeds - cost_removed
            pos["quantity"] -= sell_qty
            pos["cost_basis"] = pos["quantity"] * pos["avg_cost"]
            if pos["quantity"] <= 1e-9:
                pos["quantity"] = 0.0
                pos["cost_basis"] = 0.0
                pos["avg_cost"] = 0.0
        elif side == "DIVIDEND":
            pos["dividends"] += qty * price - fees
        else:
            pos["warnings"].append(f"Unknown transaction side: {side}")
    return positions


class PortfolioService:
    def __init__(self, db: Database, registry: ProviderRegistry):
        self.db = db
        self.registry = registry

    async def list(self) -> list[dict[str, Any]]:
        return [await self._build(p) for p in self.db.list_portfolios()]

    async def get(self, pid: int) -> dict[str, Any] | None:
        row = self.db.query_one("SELECT * FROM portfolios WHERE id=?", (pid,))
        if not row:
            return None
        return await self._build(row)

    async def _build(self, portfolio: dict[str, Any]) -> dict[str, Any]:
        txs = self.db.list_transactions(portfolio["id"])
        positions = compute_positions(txs)
        price = self.registry.price_provider()

        async def quote_one(pos: dict[str, Any]) -> dict[str, Any]:
            out = dict(pos)
            if not pos["quantity"]:
                out.update(
                    last_price=None,
                    market_value=None,
                    unrealized_pnl=None,
                    unrealized_pct=None,
                    quote_time=None,
                    data_class=DataClass.UNAVAILABLE.value,
                    source=None,
                    reason="Position is closed.",
                )
                return out
            if price is None:
                out.update(
                    last_price=None,
                    market_value=None,
                    unrealized_pnl=None,
                    unrealized_pct=None,
                    quote_time=None,
                    data_class=DataClass.UNAVAILABLE.value,
                    source=None,
                    reason="No price provider configured; valuation unavailable. Cost basis is shown.",
                )
                return out
            try:
                quote = await price.get_quote(pos["symbol"])
                last = quote.price.value
                if last is None:
                    raise ValueError("Provider returned no price")
                market_value = last * pos["quantity"]
                unrealized = market_value - pos["cost_basis"]
                out.update(
                    last_price=last,
                    market_value=market_value,
                    unrealized_pnl=unrealized,
                    unrealized_pct=(unrealized / pos["cost_basis"] if pos["cost_basis"] else None),
                    quote_time=quote.quote_time.value,
                    data_class=quote.price.data_class.value,
                    source=price.id,
                    reason=None,
                )
            except Exception as exc:
                out.update(
                    last_price=None,
                    market_value=None,
                    unrealized_pnl=None,
                    unrealized_pct=None,
                    quote_time=None,
                    data_class=DataClass.UNAVAILABLE.value,
                    source=price.id,
                    reason=f"Quote unavailable: {exc}",
                )
            return out

        valued = list(await asyncio.gather(*(quote_one(p) for p in positions.values())))
        cost_basis = sum(p["cost_basis"] for p in valued if p["quantity"])
        market_values = [p["market_value"] for p in valued if p["quantity"]]
        complete = bool(market_values) and all(v is not None for v in market_values)
        market_value = sum(v for v in market_values if v is not None) if market_values else 0.0
        unrealized = sum(p["unrealized_pnl"] for p in valued if p["unrealized_pnl"] is not None)
        realized = sum(p["realized_pnl"] for p in valued)
        dividends = sum(p["dividends"] for p in valued)

        for p in valued:
            base = p.get("market_value") or p.get("cost_basis") or 0.0
            p["allocation"] = (base / market_value) if market_value and p.get("market_value") else None

        status = SectionStatus(
            ok=True,
            partial=not complete,
            data_class=DataClass.DERIVED,
            sources=[price.id] if price else [],
            reason=None
            if complete
            else "Some positions have no available quote; totals are partial and unrealised P&L is incomplete.",
        )
        return {
            "id": portfolio["id"],
            "name": portfolio["name"],
            "currency": portfolio["currency"],
            "created_at": portfolio["created_at"],
            "positions": valued,
            "summary": {
                "positions_count": sum(1 for p in valued if p["quantity"]),
                "cost_basis": cost_basis,
                "market_value": market_value,
                "unrealized_pnl": unrealized if complete else None,
                "unrealized_pct": (unrealized / cost_basis) if complete and cost_basis else None,
                "realized_pnl": realized,
                "dividends": dividends,
                "valuation_complete": complete,
            },
            "allocation": [
                {
                    "symbol": p["symbol"],
                    "weight": p["allocation"],
                    "market_value": p["market_value"],
                    "cost_basis": p["cost_basis"],
                }
                for p in valued
                if p["quantity"]
            ],
            "benchmark": {
                "available": False,
                "reason": "Benchmark comparison requires historical prices for every holding. Configure an optional price provider and ensure all symbols have history.",
            },
            "generated_at": iso(),
            "status": status,
        }
