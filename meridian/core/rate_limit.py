"""Async token-bucket rate limiting, per provider.

The limiter is deliberately conservative: it never rotates identities or
parallelizes in a way that could evade an upstream limit.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass


@dataclass
class BucketConfig:
    requests: int
    per_seconds: float

    @property
    def rate(self) -> float:
        return self.requests / self.per_seconds if self.per_seconds > 0 else self.requests


class TokenBucket:
    def __init__(self, requests: int, per_seconds: float):
        self.capacity = max(1, requests)
        self.rate = self.capacity / per_seconds if per_seconds > 0 else float(self.capacity)
        self.tokens = float(self.capacity)
        self.updated = time.monotonic()
        self._lock = asyncio.Lock()

    async def acquire(self, tokens: float = 1.0) -> float:
        """Wait until a token is available. Returns seconds waited."""
        waited = 0.0
        async with self._lock:
            while True:
                now = time.monotonic()
                elapsed = now - self.updated
                self.tokens = min(self.capacity, self.tokens + elapsed * self.rate)
                self.updated = now
                if self.tokens >= tokens:
                    self.tokens -= tokens
                    return waited
                needed = tokens - self.tokens
                delay = needed / self.rate if self.rate > 0 else 1.0
                waited += delay
                await asyncio.sleep(delay)


class RateLimiterRegistry:
    def __init__(self) -> None:
        self._buckets: dict[str, TokenBucket] = {}
        self._configs: dict[str, BucketConfig] = {}

    def configure(self, provider: str, requests: int, per_seconds: float) -> None:
        self._configs[provider] = BucketConfig(requests, per_seconds)
        self._buckets[provider] = TokenBucket(requests, per_seconds)

    def get(self, provider: str) -> TokenBucket:
        if provider not in self._buckets:
            # Fail safe: one request per second for unknown providers.
            self.configure(provider, 1, 1.0)
        return self._buckets[provider]

    async def acquire(self, provider: str) -> float:
        return await self.get(provider).acquire()


rate_limiter = RateLimiterRegistry()
