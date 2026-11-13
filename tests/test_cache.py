"""SQLite cache TTL, purge, clear and stats tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

from meridian.core.cache import cache_key
from meridian.core.models import iso


def _put(cache, key="k1", provider="test", ttl=60):
    return cache.set(
        key=key,
        provider=provider,
        url="https://example.test/data",
        body="payload",
        content_type="text/plain",
        status=200,
        ttl_seconds=ttl,
        etag="etag-1",
    )


def test_cache_key_is_stable_and_scoped():
    a = cache_key("fred", "https://example.test", '{"p": null}')
    b = cache_key("fred", "https://example.test", '{"p": null}')
    c = cache_key("sec", "https://example.test", '{"p": null}')
    assert a == b
    assert a != c


def test_cache_set_get_roundtrip(cache):
    entry = _put(cache)
    loaded = cache.get(entry.key)
    assert loaded is not None
    assert loaded.body == "payload"
    assert loaded.provider == "test"
    assert loaded.etag == "etag-1"
    assert loaded.expired is False
    assert loaded.age_seconds >= 0


def test_cache_expiry_and_purge(cache, db):
    entry = _put(cache, ttl=60)
    past = iso(datetime.now(timezone.utc) - timedelta(seconds=1))
    db.execute("UPDATE http_cache SET expires_at=? WHERE key=?", (past, entry.key))
    loaded = cache.get(entry.key)
    assert loaded is not None
    assert loaded.expired is True
    assert cache.purge_expired() == 1
    assert cache.get(entry.key) is None


def test_cache_invalidate_and_clear(cache):
    _put(cache, key="a", provider="p1")
    _put(cache, key="b", provider="p1")
    _put(cache, key="c", provider="p2")
    assert cache.stats()["entries"] == 3
    assert cache.clear("p1") == 2
    assert cache.stats()["entries"] == 1
    cache.invalidate("c")
    assert cache.stats()["entries"] == 0


def test_cache_stats_by_provider(cache):
    _put(cache, key="a", provider="fred")
    _put(cache, key="b", provider="fred")
    _put(cache, key="c", provider="sec")
    stats = cache.stats()
    assert stats["entries"] == 3
    assert stats["by_provider"][0] == {"provider": "fred", "n": 2}
