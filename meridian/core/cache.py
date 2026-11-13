"""SQLite-backed HTTP cache with TTL and stale-while-error support."""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Any

from .db import Database
from .models import iso


def cache_key(provider: str, url: str, extra: str = "") -> str:
    digest = hashlib.sha256(f"{provider}|{url}|{extra}".encode("utf-8")).hexdigest()
    return digest


@dataclass
class CacheEntry:
    key: str
    provider: str
    url: str
    body: str
    content_type: str | None
    status: int
    fetched_at: str
    expires_at: str
    etag: str | None = None
    last_modified: str | None = None

    @property
    def expired(self) -> bool:
        try:
            exp = datetime.fromisoformat(self.expires_at.replace("Z", "+00:00"))
        except ValueError:
            return True
        return exp <= datetime.now(timezone.utc)

    @property
    def age_seconds(self) -> float:
        try:
            fetched = datetime.fromisoformat(self.fetched_at.replace("Z", "+00:00"))
        except ValueError:
            return 0.0
        return (datetime.now(timezone.utc) - fetched).total_seconds()


class Cache:
    def __init__(self, db: Database):
        self.db = db

    def get(self, key: str) -> CacheEntry | None:
        row = self.db.query_one("SELECT * FROM http_cache WHERE key=?", (key,))
        if not row:
            return None
        return CacheEntry(**row)

    def set(
        self,
        *,
        key: str,
        provider: str,
        url: str,
        body: str,
        content_type: str | None,
        status: int,
        ttl_seconds: int,
        etag: str | None = None,
        last_modified: str | None = None,
    ) -> CacheEntry:
        fetched = datetime.now(timezone.utc)
        expires = fetched + timedelta(seconds=max(1, ttl_seconds))
        entry = CacheEntry(
            key=key,
            provider=provider,
            url=url,
            body=body,
            content_type=content_type,
            status=status,
            fetched_at=iso(fetched),
            expires_at=iso(expires),
            etag=etag,
            last_modified=last_modified,
        )
        self.db.execute(
            """
            INSERT INTO http_cache(key, provider, url, body, content_type, status, fetched_at, expires_at, etag, last_modified)
            VALUES(?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(key) DO UPDATE SET
                provider=excluded.provider, url=excluded.url, body=excluded.body,
                content_type=excluded.content_type, status=excluded.status,
                fetched_at=excluded.fetched_at, expires_at=excluded.expires_at,
                etag=excluded.etag, last_modified=excluded.last_modified
            """,
            (
                entry.key,
                entry.provider,
                entry.url,
                entry.body,
                entry.content_type,
                entry.status,
                entry.fetched_at,
                entry.expires_at,
                entry.etag,
                entry.last_modified,
            ),
        )
        return entry

    def invalidate(self, key: str) -> None:
        self.db.execute("DELETE FROM http_cache WHERE key=?", (key,))

    def clear(self, provider: str | None = None) -> int:
        with self.db.connect() as conn:
            if provider:
                cur = conn.execute("DELETE FROM http_cache WHERE provider=?", (provider,))
            else:
                cur = conn.execute("DELETE FROM http_cache")
            return cur.rowcount

    def purge_expired(self) -> int:
        with self.db.connect() as conn:
            cur = conn.execute(
                "DELETE FROM http_cache WHERE expires_at < ?", (iso(),)
            )
            return cur.rowcount

    def stats(self) -> dict[str, Any]:
        total = self.db.query_one("SELECT COUNT(*) AS n FROM http_cache")
        by_provider = self.db.query(
            "SELECT provider, COUNT(*) AS n FROM http_cache GROUP BY provider ORDER BY n DESC"
        )
        return {
            "entries": int(total["n"]) if total else 0,
            "by_provider": by_provider,
        }
