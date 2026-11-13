"""Configuration loaded from environment variables (no secrets in source)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _env_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None:
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    app_name: str = "Meridian Terminal"
    version: str = "0.1.0"

    host: str = field(default_factory=lambda: os.getenv("MERIDIAN_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _env_int("MERIDIAN_PORT", 8420))
    data_dir: Path = field(
        default_factory=lambda: Path(
            os.getenv("MERIDIAN_DATA_DIR", str(Path.home() / ".local" / "share" / "meridian"))
        )
    )
    cors_origin: str = field(
        default_factory=lambda: os.getenv("MERIDIAN_CORS_ORIGIN", "http://127.0.0.1:8420")
    )
    api_token: str | None = field(default_factory=lambda: os.getenv("MERIDIAN_API_TOKEN") or None)

    # A descriptive User-Agent is required by SEC fair-access policy.
    user_agent: str = field(
        default_factory=lambda: os.getenv(
            "MERIDIAN_USER_AGENT",
            "MeridianTerminal/0.1 (open-source research; contact: set MERIDIAN_CONTACT)",
        )
    )
    sec_contact: str = field(default_factory=lambda: os.getenv("MERIDIAN_CONTACT", ""))

    request_timeout: float = field(default_factory=lambda: float(os.getenv("MERIDIAN_TIMEOUT", "30")))
    max_retries: int = field(default_factory=lambda: _env_int("MERIDIAN_MAX_RETRIES", 3))
    enable_background: bool = field(default_factory=lambda: _env_bool("MERIDIAN_BACKGROUND", True))
    log_level: str = field(default_factory=lambda: os.getenv("MERIDIAN_LOG_LEVEL", "INFO"))

    # Optional provider keys. Never required for the default experience.
    alphavantage_key: str | None = field(default_factory=lambda: os.getenv("ALPHAVANTAGE_API_KEY") or None)
    finnhub_key: str | None = field(default_factory=lambda: os.getenv("FINNHUB_API_KEY") or None)
    twelvedata_key: str | None = field(default_factory=lambda: os.getenv("TWELVEDATA_API_KEY") or None)
    bls_key: str | None = field(default_factory=lambda: os.getenv("BLS_API_KEY") or None)

    # Cache TTLs in seconds, by category.
    ttl: dict[str, int] = field(
        default_factory=lambda: {
            "reference": 7 * 86400,
            "symbol_directory": 86400,
            "company_profile": 12 * 3600,
            "financials": 86400,
            "filings": 1800,
            "insiders": 6 * 3600,
            "quotes": 60,
            "history": 3600,
            "macro": 6 * 3600,
            "fx": 6 * 3600,
            "news": 300,
            "yield_curve": 6 * 3600,
        }
    )

    @property
    def db_path(self) -> Path:
        return self.data_dir / "meridian.db"

    @property
    def sources_path(self) -> Path:
        return Path(__file__).resolve().parent / "data" / "sources.json"

    @property
    def news_feeds_path(self) -> Path:
        return Path(__file__).resolve().parent / "data" / "news_feeds.json"

    @property
    def static_dir(self) -> Path:
        override = os.getenv("MERIDIAN_STATIC_DIR")
        if override:
            return Path(override).expanduser().resolve()
        candidates = (
            Path(__file__).resolve().parent / "web",  # bundled (future)
            Path(__file__).resolve().parent.parent / "web",  # source checkout
            Path.cwd() / "web",  # container / service working directory
        )
        for candidate in candidates:
            if candidate.exists():
                return candidate
        return candidates[-1]

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def effective_user_agent(self) -> str:
        ua = self.user_agent
        if self.sec_contact and "MERIDIAN_CONTACT" in ua:
            ua = ua.replace("set MERIDIAN_CONTACT", self.sec_contact)
        return ua


settings = Settings()
