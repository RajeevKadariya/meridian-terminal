"""API integration tests: local endpoints, CRUD, token guard and error mapping."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from meridian.config import Settings
from meridian.main import create_app


def client_for(tmp_path, **overrides):
    cfg = Settings(
        data_dir=tmp_path / "api-data",
        enable_background=False,
        log_level="WARNING",
        **overrides,
    )
    return TestClient(create_app(cfg))


def test_health_meta_config_and_static(tmp_path):
    with client_for(tmp_path) as client:
        health = client.get("/api/v1/health")
        assert health.status_code == 200
        body = health.json()
        assert body["status"] == "ok"
        assert body["app"] == "Meridian Terminal"
        assert body["price_provider"] is None
        assert body["providers_enabled"] >= 10

        meta = client.get("/api/v1/meta").json()
        assert "realtime" in meta["data_classes"]
        assert "estimated" in meta["data_classes"]
        assert meta["capabilities"]["quotes"] is False
        assert meta["capabilities"]["economic_calendar"] is False

        config = client.get("/api/v1/config").json()
        assert config["optional_keys_configured"]["finnhub"] is False
        assert config["ttl_seconds"]["quotes"] == 60

        index = client.get("/")
        assert index.status_code == 200
        assert "Meridian Terminal" in index.text


def test_sources_registry_and_health(tmp_path):
    with client_for(tmp_path) as client:
        sources = client.get("/api/v1/sources").json()
        ids = {s["id"] for s in sources["sources"]}
        assert {"sec_edgar", "fred", "rss_news", "yahoo_finance"} <= ids
        assert sources["policy"]["prohibited_or_unverified_sources_are_forced_disabled"] is True
        for source in sources["sources"]:
            if source["status"] in {"PROHIBITED", "UNVERIFIED"}:
                assert source["enabled"] is False

        status = client.get("/api/v1/sources/status").json()
        assert status["price_provider"] is None
        assert "cache" in status
        assert client.get("/api/v1/sources/sec_edgar").status_code == 200
        assert client.get("/api/v1/sources/does-not-exist").status_code == 404

        cache = client.get("/api/v1/cache/stats").json()
        assert cache["entries"] == 0
        cleared = client.post("/api/v1/cache/clear").json()
        assert cleared["cleared"] == 0


def test_portfolio_crud_without_price_provider(tmp_path):
    with client_for(tmp_path) as client:
        created = client.post("/api/v1/portfolio", json={"name": "Core", "currency": "usd"})
        assert created.status_code == 201
        pid = created.json()["id"]
        assert created.json()["currency"] == "USD"

        assert client.get("/api/v1/portfolio").json()["portfolios"][0]["id"] == pid

        tx = client.post(
            f"/api/v1/portfolio/{pid}/transactions",
            json={
                "symbol": "aapl",
                "side": "BUY",
                "quantity": 10,
                "price": 100,
                "fees": 10,
                "trade_date": "2024-01-01",
            },
        )
        assert tx.status_code == 201
        tid = tx.json()["id"]
        assert tx.json()["symbol"] == "AAPL"

        detail = client.get(f"/api/v1/portfolio/{pid}").json()
        assert detail["summary"]["cost_basis"] == 1010
        assert detail["summary"]["valuation_complete"] is False
        assert detail["summary"]["market_value"] == 0
        assert detail["positions"][0]["reason"]

        assert client.get(f"/api/v1/portfolio/{pid}/transactions").json()["transactions"][0]["id"] == tid
        assert client.delete(f"/api/v1/portfolio/{pid}/transactions/{tid}").status_code == 200
        assert client.delete(f"/api/v1/portfolio/{pid}").status_code == 200
        assert client.get(f"/api/v1/portfolio/{pid}").status_code == 404

        assert client.post("/api/v1/portfolio", json={"name": "Core"}).status_code == 201


def test_watchlists_and_alerts_crud(tmp_path):
    with client_for(tmp_path) as client:
        wl = client.post("/api/v1/watchlists", json={"name": "Semis"})
        assert wl.status_code == 201
        wid = wl.json()["id"]

        added = client.post(f"/api/v1/watchlists/{wid}/items", json={"symbol": "nvda"})
        assert added.status_code == 201
        assert added.json()["symbol"] == "NVDA"

        listed = client.get("/api/v1/watchlists").json()["watchlists"]
        assert listed[0]["items"][0]["symbol"] == "NVDA"

        assert client.delete(f"/api/v1/watchlists/{wid}/items/NVDA").status_code == 200
        assert client.delete(f"/api/v1/watchlists/{wid}").status_code == 200

        alert = client.post(
            "/api/v1/alerts",
            json={"symbol": "aapl", "kind": "price", "threshold": 100, "direction": "above"},
        )
        assert alert.status_code == 201
        aid = alert.json()["id"]
        assert client.get("/api/v1/alerts").json()["alerts"][0]["symbol"] == "AAPL"

        evaluated = client.post("/api/v1/alerts/evaluate").json()
        assert evaluated["available"] is False
        assert "price provider" in evaluated["reason"]

        assert client.delete(f"/api/v1/alerts/{aid}").status_code == 200


def test_saved_screens_crud(tmp_path):
    with client_for(tmp_path) as client:
        created = client.post(
            "/api/v1/screener/saved",
            json={"name": "My screen", "criteria": {"exchange": "NASDAQ", "etf": False}},
        )
        assert created.status_code == 201
        sid = created.json()["id"]

        rows = client.get("/api/v1/screener/saved").json()["screens"]
        assert rows[0]["name"] == "My screen"
        assert rows[0]["criteria"]["exchange"] == "NASDAQ"

        assert client.delete(f"/api/v1/screener/saved/{sid}").status_code == 200
        assert client.get("/api/v1/screener/saved").json()["screens"] == []


def test_invalid_symbol_is_400_not_500(tmp_path):
    with client_for(tmp_path) as client:
        response = client.get("/api/v1/stocks/123/full")
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_symbol"


def test_api_token_guard(tmp_path):
    with client_for(tmp_path, api_token="s3cret") as client:
        assert client.get("/api/v1/health").status_code == 200
        assert client.get("/api/v1/meta").status_code == 401
        assert client.get("/api/v1/meta", headers={"x-api-token": "s3cret"}).status_code == 200
        assert client.get("/api/v1/meta", headers={"authorization": "Bearer s3cret"}).status_code == 200
        assert client.get("/api/v1/meta", headers={"x-api-token": "wrong"}).status_code == 401


def test_validation_errors_are_422(tmp_path):
    with client_for(tmp_path) as client:
        assert client.post("/api/v1/portfolio", json={"name": ""}).status_code == 422
        assert (
            client.post(
                "/api/v1/alerts",
                json={"symbol": "AAPL", "kind": "bogus", "threshold": 1},
            ).status_code
            == 422
        )
