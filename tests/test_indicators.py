"""Technical indicator correctness tests."""

from __future__ import annotations

import math

import pytest

from meridian.core.indicators import (
    annualized_volatility,
    bollinger,
    compute_all,
    daily_returns,
    ema,
    macd,
    max_drawdown,
    period_return,
    rsi,
    sma,
    summary_stats,
)
from meridian.core.models import OHLCVBar


def test_sma_known_values():
    assert sma([1, 2, 3, 4, 5], 3) == [None, None, 2.0, 3.0, 4.0]
    assert sma([1, 2], 3) == [None, None]
    assert sma([1, 2, 3], 0) == [None, None, None]


def test_ema_seed_and_recursion():
    out = ema([1, 2, 3, 4, 5], 3)
    assert out[:2] == [None, None]
    assert out[2] == pytest.approx(2.0)
    assert out[3] == pytest.approx(3.0)
    assert out[4] == pytest.approx(4.0)


def test_rsi_all_gains_is_100():
    values = [float(i) for i in range(1, 40)]
    out = rsi(values, 14)
    assert out[14] == pytest.approx(100.0)
    assert out[-1] == pytest.approx(100.0)


def test_rsi_all_losses_is_zero():
    values = [float(40 - i) for i in range(40)]
    out = rsi(values, 14)
    assert out[14] == pytest.approx(0.0)


def test_rsi_flat_is_100_by_convention():
    out = rsi([5.0] * 30, 14)
    assert out[14] == pytest.approx(100.0)


def test_macd_alignment_and_histogram():
    values = [float(i) for i in range(1, 80)]
    m = macd(values)
    assert len(m["macd"]) == len(values)
    assert len(m["signal"]) == len(values)
    assert len(m["histogram"]) == len(values)
    # First valid MACD appears at slow EMA seed (index 25).
    assert m["macd"][24] is None
    assert m["macd"][25] is not None
    for i, (line, signal, hist) in enumerate(zip(m["macd"], m["signal"], m["histogram"])):
        if line is None or signal is None:
            assert hist is None
        else:
            assert hist == pytest.approx(line - signal)


def test_bollinger_bands_ordering_and_sma_middle():
    values = [10, 12, 11, 13, 12, 14, 13, 15, 14, 16, 15, 17, 16, 18, 17, 19, 18, 20, 19, 21]
    bb = bollinger(values, period=5)
    for i in range(4, len(values)):
        assert bb["lower"][i] <= bb["middle"][i] <= bb["upper"][i]
    assert bb["middle"] == sma(values, 5)


def test_daily_returns_handles_zero_previous():
    assert daily_returns([100, 110, 0, 5])[0] is None
    assert daily_returns([100, 110])[1] == pytest.approx(0.1)
    assert daily_returns([0, 10])[1] is None


def test_annualized_volatility_constant_returns():
    values = [100 * (1.01 ** i) for i in range(40)]
    vol = annualized_volatility(values, 30)
    assert vol is not None
    assert vol < 1e-6


def test_max_drawdown():
    assert max_drawdown([100, 120, 60, 80]) == pytest.approx(-0.5)
    assert max_drawdown([1, 2, 3]) == pytest.approx(0.0)
    assert max_drawdown([]) is None


def test_period_return():
    assert period_return([100, 110, 121], 2) == pytest.approx(0.21)
    assert period_return([100], 1) is None
    assert period_return([0, 10], 1) is None


def test_compute_all_and_summary_stats():
    bars = [
        OHLCVBar(date=f"2024-01-{i:02d}", open=100 + i, high=101 + i, low=99 + i, close=100 + i, volume=1000)
        for i in range(1, 29)
    ]
    out = compute_all(bars)
    assert set(out) >= {"sma20", "sma50", "ema20", "rsi14", "macd", "bb_upper"}
    assert len(out["sma20"].values) == len(bars)
    stats = summary_stats(bars)
    assert stats["return_1d"] == pytest.approx(1 / 127)
    assert stats["return_1w"] == pytest.approx(5 / 123)
