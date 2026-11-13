"""Typed errors used across providers and the HTTP layer."""

from __future__ import annotations


class MeridianError(Exception):
    """Base class for application errors."""


class ProviderError(MeridianError):
    def __init__(self, provider: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.provider = provider
        self.message = message
        self.retryable = retryable


class ProviderDisabled(ProviderError):
    def __init__(self, provider: str, reason: str):
        super().__init__(provider, reason, retryable=False)


class ProviderUnavailable(ProviderError):
    def __init__(self, provider: str, message: str):
        super().__init__(provider, message, retryable=True)


class NotFound(MeridianError):
    pass


class InvalidSymbol(MeridianError):
    pass


class RateLimited(MeridianError):
    def __init__(self, provider: str, retry_after: float | None = None):
        super().__init__(f"Rate limit exceeded for {provider}")
        self.provider = provider
        self.retry_after = retry_after
