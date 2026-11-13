"""Shared test fixtures. No network access is permitted in the test suite."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest

from meridian.config import Settings
from meridian.core.cache import Cache
from meridian.core.db import Database


def run(coro):
    """Run an async test body without requiring pytest-asyncio."""
    return asyncio.run(coro)


@pytest.fixture(autouse=True)
def _clean_environment(monkeypatch):
    """Keep tests deterministic regardless of the developer's shell environment."""
    for key in (
        "ALPHAVANTAGE_API_KEY",
        "FINNHUB_API_KEY",
        "TWELVEDATA_API_KEY",
        "BLS_API_KEY",
        "MERIDIAN_API_TOKEN",
        "MERIDIAN_BACKGROUND",
        "MERIDIAN_PRICE_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)


@pytest.fixture()
def settings(tmp_path: Path) -> Settings:
    return Settings(
        data_dir=tmp_path / "data",
        request_timeout=5,
        max_retries=0,
        enable_background=False,
        log_level="WARNING",
    )


@pytest.fixture()
def db(settings: Settings) -> Database:
    settings.ensure_dirs()
    return Database(settings.db_path)


@pytest.fixture()
def cache(db: Database) -> Cache:
    return Cache(db)
