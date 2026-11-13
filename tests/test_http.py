"""HTTP client retry, caching, stale fallback and error-policy tests.

All requests are served by an in-process httpx MockTransport; nothing leaves
the machine.
"""

from __future__ import annotations

import httpx
import pytest

from meridian.core.errors import NotFound, ProviderError
from meridian.core.http import HttpClient
from meridian.core.rate_limit import rate_limiter
from tests.conftest import run


def make_client(settings, cache, db, handler):
    client = HttpClient(settings, cache, db)
    rate_limiter.configure("test_http", 100, 1.0)
    run(client._client.aclose())
    client._client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return client


def close(client):
    run(client.close())


def test_success_caches_and_second_call_skips_network(settings, cache, db):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, text="hello", headers={"content-type": "text/plain"})

    client = make_client(settings, cache, db, handler)
    try:
        first = run(client.fetch("test_http", "https://example.test/a", ttl_seconds=60, max_retries=0))
        assert first.body == "hello"
        assert first.from_cache is False
        second = run(client.fetch("test_http", "https://example.test/a", ttl_seconds=60, max_retries=0))
        assert second.body == "hello"
        assert second.from_cache is True
        assert calls["n"] == 1
    finally:
        close(client)


def test_refresh_bypasses_cache(settings, cache, db):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(200, text=f"body-{calls['n']}")

    client = make_client(settings, cache, db, handler)
    try:
        run(client.fetch("test_http", "https://example.test/a", ttl_seconds=60, max_retries=0))
        refreshed = run(
            client.fetch("test_http", "https://example.test/a", ttl_seconds=60, max_retries=0, refresh=True)
        )
        assert refreshed.body == "body-2"
        assert calls["n"] == 2
    finally:
        close(client)


def test_retry_on_503_then_success(settings, cache, db, monkeypatch):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(503, text="busy")
        return httpx.Response(200, text="ok")

    monkeypatch.setattr(HttpClient, "_backoff", staticmethod(lambda *a: 0.0))
    client = make_client(settings, cache, db, handler)
    try:
        result = run(client.fetch("test_http", "https://example.test/a", max_retries=1))
        assert result.body == "ok"
        assert calls["n"] == 2
    finally:
        close(client)


def test_404_is_not_retried(settings, cache, db):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(404, text="missing")

    client = make_client(settings, cache, db, handler)
    try:
        with pytest.raises(NotFound):
            run(client.fetch("test_http", "https://example.test/a", max_retries=3))
        assert calls["n"] == 1
    finally:
        close(client)


def test_403_is_not_retried_or_evaded(settings, cache, db):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(403, text="forbidden")

    client = make_client(settings, cache, db, handler)
    try:
        with pytest.raises(ProviderError) as excinfo:
            run(client.fetch("test_http", "https://example.test/a", max_retries=3))
        assert excinfo.value.retryable is False
        assert calls["n"] == 1
    finally:
        close(client)


def test_stale_cache_served_when_upstream_fails(settings, cache, db):
    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] == 1:
            return httpx.Response(200, text="cached")
        raise httpx.ConnectError("offline", request=request)

    client = make_client(settings, cache, db, handler)
    try:
        run(client.fetch("test_http", "https://example.test/a", ttl_seconds=60, max_retries=0))
        # Force the entry to look expired without waiting.
        from meridian.core.models import iso
        from datetime import datetime, timedelta, timezone

        past = iso(datetime.now(timezone.utc) - timedelta(seconds=1))
        db.execute("UPDATE http_cache SET expires_at=?", (past,))
        result = run(
            client.fetch("test_http", "https://example.test/a", ttl_seconds=60, max_retries=0, allow_stale=True)
        )
        assert result.body == "cached"
        assert result.stale is True
        assert calls["n"] == 2
    finally:
        close(client)


def test_stale_disabled_raises(settings, cache, db):
    def handler(request):
        raise httpx.ConnectError("offline", request=request)

    client = make_client(settings, cache, db, handler)
    try:
        with pytest.raises(ProviderError):
            run(client.fetch("test_http", "https://example.test/a", max_retries=0, allow_stale=False))
    finally:
        close(client)
