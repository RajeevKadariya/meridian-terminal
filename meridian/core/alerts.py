"""Local alert evaluation. No cloud, no push service, no external transmission."""

from __future__ import annotations

import logging
from typing import Any

from ..providers.registry import ProviderRegistry
from .db import Database
from .models import iso

log = logging.getLogger("meridian.alerts")

KINDS = {"price", "change_percent", "volume"}


class AlertService:
    def __init__(self, db: Database, registry: ProviderRegistry):
        self.db = db
        self.registry = registry

    async def evaluate(self) -> dict[str, Any]:
        price = self.registry.price_provider()
        alerts = self.db.list_alerts()
        if price is None:
            return {
                "available": False,
                "reason": "No price provider configured. Alerts require a quote feed.",
                "evaluated": 0,
                "triggered": [],
            }
        triggered: list[dict[str, Any]] = []
        evaluated = 0
        for alert in alerts:
            if not alert.get("active"):
                continue
            evaluated += 1
            try:
                quote = await price.get_quote(alert["symbol"])
            except Exception as exc:
                log.warning("Alert %s quote failed: %s", alert["id"], exc)
                continue
            if alert["kind"] == "price":
                value = quote.price.value
            elif alert["kind"] == "change_percent":
                value = quote.change_percent.value
            elif alert["kind"] == "volume":
                value = quote.volume.value
            else:
                value = None
            if value is None:
                continue
            hit = value >= alert["threshold"] if alert["direction"] == "above" else value <= alert["threshold"]
            self.db.update_alert(alert["id"], {"last_value": value})
            if hit:
                updated = self.db.update_alert(
                    alert["id"], {"triggered_at": iso(), "last_value": value, "active": 0}
                )
                if updated:
                    triggered.append(
                        {
                            "alert": updated,
                            "value": value,
                            "data_class": quote.price.data_class.value,
                            "source": price.id,
                            "quote_time": quote.quote_time.value,
                        }
                    )
        return {
            "available": True,
            "provider": price.id,
            "evaluated": evaluated,
            "triggered": triggered,
            "note": "Alerts evaluate against the last available quote, which may be delayed or end-of-day.",
        }
