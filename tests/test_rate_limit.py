"""Rate limiter behaviour tests (kept short; no upstream calls)."""

from __future__ import annotations

import asyncio
import time

import pytest

from meridian.core.rate_limit import RateLimiterRegistry, TokenBucket
from tests.conftest import run


def test_token_bucket_allows_burst_then_waits():
    async def scenario():
        bucket = TokenBucket(2, 0.2)  # capacity 2, 10 tokens/second
        start = time.monotonic()
        await bucket.acquire()
        await bucket.acquire()
        await bucket.acquire()
        return time.monotonic() - start

    elapsed = run(scenario())
    assert elapsed >= 0.09


def test_registry_configures_and_reuses_bucket():
    registry = RateLimiterRegistry()
    registry.configure("unit-test", 5, 1.0)
    first = registry.get("unit-test")
    second = registry.get("unit-test")
    assert first is second
    assert first.capacity == 5
    assert first.rate == pytest.approx(5.0)


def test_unknown_provider_fails_safe_to_one_per_second():
    registry = RateLimiterRegistry()
    bucket = registry.get("never-configured")
    assert bucket.capacity == 1
    assert bucket.rate == pytest.approx(1.0)
