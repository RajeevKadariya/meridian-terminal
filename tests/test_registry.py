"""Source-registry policy tests: prohibited/unverified sources are never used."""

from __future__ import annotations

import json

from meridian.core.http import HttpClient
from meridian.providers.base import Provider, SourceConfig
from meridian.providers.registry import ProviderRegistry
from tests.conftest import run


def make_provider(settings, db, *, status: str, enabled: bool, optional=False, key_env=None):
    cfg = SourceConfig(
        id="unit_source",
        name="Unit Source",
        status=status,
        enabled=enabled,
        optional=optional,
        env_key=key_env,
    )
    provider = Provider(http=object(), settings=settings, db=db, config=cfg)
    if optional:
        # Real optional providers set these; mirror that here.
        provider.requires_key = True
        provider.key_env = key_env
    return provider


def test_prohibited_source_is_forced_disabled(settings, db):
    provider = make_provider(settings, db, status="PROHIBITED", enabled=True)
    assert provider.enabled is False
    assert "PROHIBITED" in provider.disabled_reason


def test_unverified_source_is_forced_disabled(settings, db):
    provider = make_provider(settings, db, status="UNVERIFIED", enabled=True)
    assert provider.enabled is False
    assert "UNVERIFIED" in provider.disabled_reason


def test_optional_provider_requires_key(settings, db):
    provider = make_provider(settings, db, status="PERMITTED_PUBLIC_ACCESS", enabled=False, optional=True, key_env="UNIT_KEY")
    assert provider.enabled is False
    assert "UNIT_KEY" in provider.disabled_reason


def test_registry_loads_expected_keyless_sources(settings, db, monkeypatch):
    for key in ("ALPHAVANTAGE_API_KEY", "FINNHUB_API_KEY", "TWELVEDATA_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    cache = __import__("meridian.core.cache", fromlist=["Cache"]).Cache(db)
    http = HttpClient(settings, cache, db)
    try:
        registry = ProviderRegistry(settings, http, db)
        registry.assert_no_prohibited_enabled()
        enabled_ids = {p.id for p in registry.enabled()}
        assert {"sec_edgar", "nasdaq_trader", "fred", "world_bank", "dbnomics", "bls", "us_treasury", "ecb", "frankfurter", "rss_news"} <= enabled_ids
        assert registry.price_provider() is None
        assert registry.sec() is not None
        assert registry.fred() is not None
        assert registry.news() is not None
        info = {row["id"]: row for row in registry.source_info()}
        assert info["sec_edgar"]["enabled"] is True
        assert info["stooq"]["enabled"] is False
        assert info["stooq"]["status"] in {"PROHIBITED", "UNVERIFIED", "CONDITIONAL", "DISABLED"}
    finally:
        run(http.close())


def test_registry_file_has_no_enabled_prohibited_entries(settings):
    raw = json.loads(settings.sources_path.read_text(encoding="utf-8"))
    for item in raw["sources"]:
        if item["status"] in {"PROHIBITED", "UNVERIFIED"}:
            assert item.get("enabled") is False, item["id"]


def test_optional_price_providers_disabled_without_keys(settings, db, monkeypatch):
    for key in ("ALPHAVANTAGE_API_KEY", "FINNHUB_API_KEY", "TWELVEDATA_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    cache = __import__("meridian.core.cache", fromlist=["Cache"]).Cache(db)
    http = HttpClient(settings, cache, db)
    try:
        registry = ProviderRegistry(settings, http, db)
        for pid in ("alphavantage", "finnhub", "twelvedata"):
            provider = registry.get(pid)
            assert provider is not None
            assert provider.enabled is False
            assert "Set" in provider.disabled_reason
    finally:
        run(http.close())
