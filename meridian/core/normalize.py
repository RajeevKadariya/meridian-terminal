"""Normalization helpers shared by providers."""

from __future__ import annotations

import html
import re
from datetime import date, datetime, timezone
from typing import Any

SYMBOL_RE = re.compile(r"^[A-Z][A-Z0-9.\-]{0,9}$")
_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_NUM_RE = re.compile(r"[^0-9eE+\-.]")


class SymbolError(ValueError):
    pass


def normalize_symbol(symbol: str) -> str:
    sym = (symbol or "").strip().upper()
    # Common user input: BRK/B, BRK-B -> BRK.B
    sym = sym.replace("/", ".").replace("-", ".")
    if not SYMBOL_RE.match(sym):
        raise SymbolError(f"Invalid ticker symbol: {symbol!r}")
    return sym


def pad_cik(cik: str | int) -> str:
    raw = str(cik).strip().lstrip("0") or "0"
    return raw.zfill(10)


def parse_number(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        if isinstance(value, float) and (value != value):  # NaN
            return None
        return float(value)
    text = str(value).strip()
    if not text or text.lower() in {"n/a", "na", "none", "null", "-", "--", "nan", ""}:
        return None
    negative = text.startswith("(") and text.endswith(")")
    text = text.replace(",", "").replace("$", "").replace("%", "").replace(" ", "")
    if negative:
        text = text.strip("()")
    cleaned = _NUM_RE.sub("", text)
    if cleaned in {"", "-", "+", ".", "-."}:
        return None
    try:
        num = float(cleaned)
    except ValueError:
        return None
    return -num if negative else num


def strip_html(value: str | None, *, limit: int | None = 400) -> str | None:
    if not value:
        return None
    text = html.unescape(value)
    text = _TAG_RE.sub(" ", text)
    text = _WS_RE.sub(" ", text).strip()
    if limit and len(text) > limit:
        text = text[: limit - 1].rstrip() + "…"
    return text or None


def parse_date(value: str | None) -> str | None:
    if not value:
        return None
    text = str(value).strip()
    for fmt in ("%Y-%m-%d", "%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S.%f%z", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date().isoformat()
    except ValueError:
        return None


def safe_div(numerator: float | None, denominator: float | None) -> float | None:
    if numerator is None or denominator in (None, 0):
        return None
    return numerator / denominator


def pct(value: float | None) -> float | None:
    return None if value is None else value * 100.0


def growth(current: float | None, prior: float | None) -> float | None:
    if current is None or prior in (None, 0):
        return None
    return current / prior - 1.0


def freshness(observed_at: str | None, ttl_seconds: int | None) -> str:
    if not observed_at:
        return "unknown"
    try:
        obs = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
        if obs.tzinfo is None:
            obs = obs.replace(tzinfo=timezone.utc)
    except ValueError:
        try:
            obs = datetime.combine(date.fromisoformat(observed_at), datetime.min.time(), timezone.utc)
        except ValueError:
            return "unknown"
    age = (datetime.now(timezone.utc) - obs).total_seconds()
    if ttl_seconds is None:
        return "unknown"
    return "fresh" if age <= ttl_seconds else "stale"


def deep_get(payload: Any, *path: str | int, default: Any = None) -> Any:
    cur = payload
    for key in path:
        if isinstance(cur, dict):
            cur = cur.get(key, default)
        elif isinstance(cur, list) and isinstance(key, int) and -len(cur) <= key < len(cur):
            cur = cur[key]
        else:
            return default
        if cur is None:
            return default
    return cur


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]
