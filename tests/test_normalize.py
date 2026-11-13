"""Normalization and provenance helper tests."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from meridian.core.models import DataClass, Field, Freshness
from meridian.core.normalize import (
    SymbolError,
    as_list,
    deep_get,
    freshness,
    growth,
    normalize_symbol,
    pad_cik,
    parse_date,
    parse_number,
    pct,
    safe_div,
    strip_html,
)


@pytest.mark.parametrize(
    "raw, expected",
    [
        ("aapl", "AAPL"),
        (" BRK/B ", "BRK.B"),
        ("BRK-B", "BRK.B"),
        ("BRK.B", "BRK.B"),
        ("RDS.A", "RDS.A"),
        ("A", "A"),
    ],
)
def test_normalize_symbol(raw, expected):
    assert normalize_symbol(raw) == expected


@pytest.mark.parametrize("raw", ["", "123", "AAPL;DROP", "TOOLONGSYMBOL", "-ABC", "A B"])
def test_normalize_symbol_rejects_invalid(raw):
    with pytest.raises(SymbolError):
        normalize_symbol(raw)


def test_pad_cik():
    assert pad_cik("320193") == "0000320193"
    assert pad_cik(320193) == "0000320193"
    assert pad_cik("0000000000") == "0000000000"


@pytest.mark.parametrize(
    "raw, expected",
    [
        (1, 1.0),
        ("1,234.5", 1234.5),
        ("$1,000", 1000.0),
        ("12.5%", 12.5),
        ("(1,200)", -1200.0),
        ("n/a", None),
        ("", None),
        ("nan", None),
        (float("nan"), None),
        ("-", None),
        ("1e3", 1000.0),
    ],
)
def test_parse_number(raw, expected):
    assert parse_number(raw) == expected


def test_strip_html():
    assert strip_html("<p>Hello <b>world</b></p>") == "Hello world"
    assert strip_html("A &amp; B") == "A & B"
    assert strip_html(None) is None
    assert strip_html("   ") is None
    long = strip_html("x" * 100, limit=10)
    assert len(long) == 10
    assert long.endswith("…")


def test_parse_date():
    assert parse_date("2024-01-02") == "2024-01-02"
    assert parse_date("20240102") == "2024-01-02"
    assert parse_date("2024-01-02T03:04:05Z") == "2024-01-02"
    assert parse_date("not-a-date") is None
    assert parse_date(None) is None


def test_math_helpers():
    assert safe_div(10, 2) == 5
    assert safe_div(10, 0) is None
    assert safe_div(None, 2) is None
    assert pct(0.25) == 25
    assert growth(110, 100) == pytest.approx(0.1)
    assert growth(110, 0) is None
    assert growth(None, 100) is None


def test_freshness():
    now = datetime.now(timezone.utc)
    fresh = (now - timedelta(seconds=5)).isoformat().replace("+00:00", "Z")
    stale = (now - timedelta(hours=2)).isoformat().replace("+00:00", "Z")
    assert freshness(fresh, 60) == "fresh"
    assert freshness(stale, 60) == "stale"
    assert freshness("2024-01-01", 60) == "stale"
    assert freshness(None, 60) == "unknown"
    assert freshness(fresh, None) == "unknown"
    assert freshness("garbage", 60) == "unknown"


def test_deep_get_and_as_list():
    payload = {"a": {"b": [{"c": 1}, {"c": 2}]}}
    assert deep_get(payload, "a", "b", 1, "c") == 2
    assert deep_get(payload, "a", "missing", default="x") == "x"
    assert deep_get(payload, "a", "b", 9, default=None) is None
    assert as_list(None) == []
    assert as_list([1, 2]) == [1, 2]
    assert as_list(3) == [3]


def test_field_provenance_roundtrip():
    field = Field.of(
        42.0,
        source_id="fred",
        source_name="FRED",
        source_url="https://example.test/series",
        unit="index",
        data_class=DataClass.EOD,
        observed_at="2024-01-02",
        transformations=["csv_parse"],
    )
    assert field.available is True
    assert field.provenance is not None
    assert field.provenance.source_id == "fred"
    assert field.provenance.data_class is DataClass.EOD
    assert field.provenance.transformations == ["csv_parse"]

    missing = Field.unavailable("No feed", source_id="meridian", data_class=DataClass.UNAVAILABLE)
    assert missing.available is False
    assert missing.value is None
    assert missing.reason == "No feed"
    assert missing.provenance.data_class is DataClass.UNAVAILABLE
