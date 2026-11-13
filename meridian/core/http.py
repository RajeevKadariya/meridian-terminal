"""Async HTTP client with per-provider rate limits, retries and caching."""

from __future__ import annotations

import asyncio
import json
import logging
import random
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Any

import httpx

from ..config import Settings
from .cache import Cache, CacheEntry, cache_key
from .db import Database
from .errors import NotFound, ProviderError
from .models import iso
from .rate_limit import rate_limiter

log = logging.getLogger("meridian.http")

# Set by the aggregation layer when a caller requests ?refresh=true. This lets a
# refresh flow through provider methods without threading a flag everywhere.
REFRESH_CONTEXT: ContextVar[bool] = ContextVar("meridian_refresh", default=False)

RETRY_STATUS = {408, 425, 429, 500, 502, 503, 504}
RETRY_ERRORS = (
    httpx.TimeoutException,
    httpx.NetworkError,
    httpx.RemoteProtocolError,
)


@dataclass
class FetchResult:
    provider: str
    url: str
    body: str
    status: int
    content_type: str | None
    from_cache: bool
    stale: bool
    fetched_at: str
    etag: str | None = None
    last_modified: str | None = None


class HttpClient:
    def __init__(self, settings: Settings, cache: Cache, db: Database):
        self.settings = settings
        self.cache = cache
        self.db = db
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(settings.request_timeout),
            follow_redirects=True,
            headers={"Accept-Encoding": "gzip, deflate"},
        )

    async def close(self) -> None:
        await self._client.aclose()

    def _default_headers(self, provider: str) -> dict[str, str]:
        headers = {
            "User-Agent": self.settings.effective_user_agent(),
            "Accept": "application/json, text/csv, application/xml, text/xml, text/plain, */*",
        }
        if provider == "sec_edgar":
            headers["Accept-Encoding"] = "gzip, deflate"
        return headers

    async def fetch(
        self,
        provider: str,
        url: str,
        *,
        category: str = "reference",
        ttl_seconds: int | None = None,
        method: str = "GET",
        params: dict[str, Any] | None = None,
        data: Any = None,
        headers: dict[str, str] | None = None,
        refresh: bool = False,
        allow_stale: bool = True,
        timeout: float | None = None,
        max_retries: int | None = None,
    ) -> FetchResult:
        ttl = ttl_seconds if ttl_seconds is not None else self.settings.ttl.get(category, 3600)
        retries = self.settings.max_retries if max_retries is None else max_retries
        extra = json.dumps({"m": method, "p": params, "d": data}, sort_keys=True, default=str)
        key = cache_key(provider, url, extra)
        entry = self.cache.get(key)

        effective_refresh = refresh or REFRESH_CONTEXT.get()
        if entry is not None and not effective_refresh and not entry.expired:
            return self._from_entry(entry, stale=False)

        merged_headers = self._default_headers(provider)
        if headers:
            merged_headers.update(headers)

        last_error: Exception | None = None
        for attempt in range(retries + 1):
            try:
                await rate_limiter.acquire(provider)
                response = await self._client.request(
                    method,
                    url,
                    params=params,
                    data=data,
                    headers=merged_headers,
                    timeout=timeout if timeout is not None else httpx.USE_CLIENT_DEFAULT,
                )
                if response.status_code == 304 and entry is not None:
                    refreshed = self.cache.set(
                        key=key,
                        provider=provider,
                        url=url,
                        body=entry.body,
                        content_type=entry.content_type,
                        status=200,
                        ttl_seconds=ttl,
                        etag=entry.etag,
                        last_modified=entry.last_modified,
                    )
                    self.db.record_success(provider)
                    return self._from_entry(refreshed, stale=False)

                if 200 <= response.status_code < 300:
                    content_type = response.headers.get("content-type")
                    saved = self.cache.set(
                        key=key,
                        provider=provider,
                        url=url,
                        body=response.text,
                        content_type=content_type,
                        status=response.status_code,
                        ttl_seconds=ttl,
                        etag=response.headers.get("etag"),
                        last_modified=response.headers.get("last-modified"),
                    )
                    self.db.record_success(provider)
                    return self._from_entry(saved, stale=False, from_cache=False)

                if response.status_code == 404:
                    raise NotFound(f"{provider}: 404 for {url}")

                if response.status_code in RETRY_STATUS and attempt < retries:
                    retry_after = response.headers.get("retry-after")
                    delay = self._backoff(attempt, retry_after)
                    log.warning(
                        "%s returned %s; retrying in %.1fs (attempt %d)",
                        provider,
                        response.status_code,
                        delay,
                        attempt + 1,
                    )
                    await asyncio.sleep(delay)
                    last_error = ProviderError(
                        provider,
                        f"HTTP {response.status_code}",
                        retryable=True,
                    )
                    continue

                # 403/401 and other 4xx: do not retry or attempt to evade.
                raise ProviderError(
                    provider,
                    f"HTTP {response.status_code} from {url}",
                    retryable=False,
                )
            except NotFound:
                raise
            except ProviderError:
                raise
            except RETRY_ERRORS as exc:
                last_error = exc
                if attempt < retries:
                    delay = self._backoff(attempt)
                    log.warning("%s network error (%s); retrying in %.1fs", provider, exc, delay)
                    await asyncio.sleep(delay)
                    continue
                break
            except httpx.HTTPError as exc:
                last_error = exc
                break

        self.db.record_error(provider, str(last_error))
        if entry is not None and allow_stale:
            log.warning("%s unavailable; serving stale cache for %s", provider, url)
            return self._from_entry(entry, stale=True)
        raise ProviderError(provider, f"Request failed: {last_error}", retryable=True)

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None = None) -> float:
        if retry_after:
            try:
                return min(float(retry_after), 30.0)
            except ValueError:
                pass
        return min(2.0**attempt + random.uniform(0, 0.4), 8.0)

    @staticmethod
    def _from_entry(entry: CacheEntry, *, stale: bool, from_cache: bool = True) -> FetchResult:
        return FetchResult(
            provider=entry.provider,
            url=entry.url,
            body=entry.body,
            status=entry.status,
            content_type=entry.content_type,
            from_cache=from_cache,
            stale=stale,
            fetched_at=entry.fetched_at,
            etag=entry.etag,
            last_modified=entry.last_modified,
        )
