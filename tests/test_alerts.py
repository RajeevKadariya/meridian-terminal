"""Local alert evaluation tests with a fake price provider."""

from __future__ import annotations

from types import SimpleNamespace

from meridian.core.alerts import AlertService
from meridian.core.db import Database
from meridian.core.models import DataClass
from tests.conftest import run


class FakeQuote:
    def __init__(self, price=150.0, change_percent=0.02, volume=1_000_000):
        self.price = SimpleNamespace(value=price, data_class=DataClass.DELAYED)
        self.change_percent = SimpleNamespace(value=change_percent)
        self.volume = SimpleNamespace(value=volume)
        self.quote_time = SimpleNamespace(value="2024-01-02T15:59:00Z")


class FakePrice:
    id = "fake_price"

    async def get_quote(self, symbol):
        return FakeQuote()


class FakeRegistry:
    def price_provider(self):
        return FakePrice()


class NoPriceRegistry:
    def price_provider(self):
        return None


def test_alerts_unavailable_without_price_provider(tmp_path):
    db = Database(tmp_path / "a.db")
    db.create_alert({"symbol": "AAPL", "kind": "price", "threshold": 100, "direction": "above"})
    result = run(AlertService(db, NoPriceRegistry()).evaluate())
    assert result["available"] is False
    assert result["evaluated"] == 0
    assert "price provider" in result["reason"]


def test_price_alert_triggers_and_deactivates(tmp_path):
    db = Database(tmp_path / "a.db")
    alert = db.create_alert({"symbol": "AAPL", "kind": "price", "threshold": 100, "direction": "above"})
    result = run(AlertService(db, FakeRegistry()).evaluate())
    assert result["available"] is True
    assert result["evaluated"] == 1
    assert len(result["triggered"]) == 1
    assert result["triggered"][0]["value"] == 150
    stored = db.query_one("SELECT * FROM alerts WHERE id=?", (alert["id"],))
    assert stored["active"] == 0
    assert stored["triggered_at"] is not None
    assert stored["last_value"] == 150


def test_alert_does_not_trigger_when_condition_false(tmp_path):
    db = Database(tmp_path / "a.db")
    alert = db.create_alert({"symbol": "AAPL", "kind": "price", "threshold": 200, "direction": "above"})
    result = run(AlertService(db, FakeRegistry()).evaluate())
    assert result["triggered"] == []
    stored = db.query_one("SELECT * FROM alerts WHERE id=?", (alert["id"],))
    assert stored["active"] == 1
    assert stored["last_value"] == 150


def test_change_percent_alert_uses_fraction_not_percent(tmp_path):
    db = Database(tmp_path / "a.db")
    db.create_alert({"symbol": "AAPL", "kind": "change_percent", "threshold": 0.01, "direction": "above"})
    result = run(AlertService(db, FakeRegistry()).evaluate())
    assert len(result["triggered"]) == 1
    assert result["triggered"][0]["value"] == 0.02
