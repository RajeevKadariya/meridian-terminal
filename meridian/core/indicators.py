"""Technical indicators in pure Python (no numpy/pandas runtime dependency)."""

from __future__ import annotations

import math
from typing import Iterable, Sequence

from .models import IndicatorSeries, OHLCVBar


def sma(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    window = 0.0
    for i, v in enumerate(values):
        window += v
        if i >= period:
            window -= values[i - period]
        if i >= period - 1:
            out[i] = window / period
    return out


def ema(values: Sequence[float], period: int) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if period <= 0 or len(values) < period:
        return out
    k = 2.0 / (period + 1)
    seed = sum(values[:period]) / period
    out[period - 1] = seed
    prev = seed
    for i in range(period, len(values)):
        prev = values[i] * k + prev * (1 - k)
        out[i] = prev
    return out


def rsi(values: Sequence[float], period: int = 14) -> list[float | None]:
    out: list[float | None] = [None] * len(values)
    if len(values) <= period:
        return out
    gains = 0.0
    losses = 0.0
    for i in range(1, period + 1):
        delta = values[i] - values[i - 1]
        gains += max(delta, 0.0)
        losses += max(-delta, 0.0)
    avg_gain = gains / period
    avg_loss = losses / period
    out[period] = _rsi_value(avg_gain, avg_loss)
    for i in range(period + 1, len(values)):
        delta = values[i] - values[i - 1]
        avg_gain = (avg_gain * (period - 1) + max(delta, 0.0)) / period
        avg_loss = (avg_loss * (period - 1) + max(-delta, 0.0)) / period
        out[i] = _rsi_value(avg_gain, avg_loss)
    return out


def _rsi_value(avg_gain: float, avg_loss: float) -> float:
    if avg_loss == 0:
        return 100.0
    rs = avg_gain / avg_loss
    return 100.0 - (100.0 / (1.0 + rs))


def macd(
    values: Sequence[float], fast: int = 12, slow: int = 26, signal: int = 9
) -> dict[str, list[float | None]]:
    fast_ema = ema(values, fast)
    slow_ema = ema(values, slow)
    line: list[float | None] = [
        (f - s) if f is not None and s is not None else None for f, s in zip(fast_ema, slow_ema)
    ]
    valid = [v for v in line if v is not None]
    signal_valid = ema(valid, signal)
    signal_line: list[float | None] = [None] * len(line)
    j = 0
    for i, v in enumerate(line):
        if v is not None:
            signal_line[i] = signal_valid[j]
            j += 1
    hist = [
        (m - s) if m is not None and s is not None else None
        for m, s in zip(line, signal_line)
    ]
    return {"macd": line, "signal": signal_line, "histogram": hist}


def bollinger(
    values: Sequence[float], period: int = 20, mult: float = 2.0
) -> dict[str, list[float | None]]:
    middle = sma(values, period)
    upper: list[float | None] = [None] * len(values)
    lower: list[float | None] = [None] * len(values)
    for i in range(period - 1, len(values)):
        window = values[i - period + 1 : i + 1]
        mean = sum(window) / period
        variance = sum((x - mean) ** 2 for x in window) / period
        sd = math.sqrt(variance)
        upper[i] = mean + mult * sd
        lower[i] = mean - mult * sd
    return {"upper": upper, "middle": middle, "lower": lower}


def daily_returns(values: Sequence[float]) -> list[float | None]:
    out: list[float | None] = [None]
    for i in range(1, len(values)):
        prev = values[i - 1]
        out.append((values[i] / prev - 1.0) if prev else None)
    return out


def annualized_volatility(values: Sequence[float], window: int = 30) -> float | None:
    rets = [r for r in daily_returns(values) if r is not None]
    if len(rets) < 2:
        return None
    sample = rets[-window:]
    mean = sum(sample) / len(sample)
    var = sum((r - mean) ** 2 for r in sample) / (len(sample) - 1)
    return math.sqrt(var) * math.sqrt(252)


def max_drawdown(values: Sequence[float]) -> float | None:
    if not values:
        return None
    peak = values[0]
    worst = 0.0
    for v in values:
        peak = max(peak, v)
        if peak > 0:
            worst = min(worst, v / peak - 1.0)
    return worst


def period_return(values: Sequence[float], lookback: int) -> float | None:
    if len(values) <= lookback or lookback <= 0:
        return None
    start = values[-lookback - 1]
    if start == 0:
        return None
    return values[-1] / start - 1.0


def compute_all(bars: Sequence[OHLCVBar]) -> dict[str, IndicatorSeries]:
    closes = [b.close for b in bars]
    volumes = [b.volume or 0.0 for b in bars]
    m = macd(closes)
    bb = bollinger(closes)
    return {
        "sma20": IndicatorSeries(name="SMA 20", values=sma(closes, 20)),
        "sma50": IndicatorSeries(name="SMA 50", values=sma(closes, 50)),
        "sma200": IndicatorSeries(name="SMA 200", values=sma(closes, 200)),
        "ema20": IndicatorSeries(name="EMA 20", values=ema(closes, 20)),
        "rsi14": IndicatorSeries(name="RSI 14", values=rsi(closes, 14)),
        "macd": IndicatorSeries(name="MACD", values=m["macd"]),
        "macd_signal": IndicatorSeries(name="MACD signal", values=m["signal"]),
        "macd_histogram": IndicatorSeries(name="MACD histogram", values=m["histogram"]),
        "bb_upper": IndicatorSeries(name="Bollinger upper", values=bb["upper"]),
        "bb_middle": IndicatorSeries(name="Bollinger middle", values=bb["middle"]),
        "bb_lower": IndicatorSeries(name="Bollinger lower", values=bb["lower"]),
        "volume_sma20": IndicatorSeries(name="Volume SMA 20", values=sma(volumes, 20)),
    }


def summary_stats(bars: Sequence[OHLCVBar]) -> dict[str, float | None]:
    closes = [b.close for b in bars]
    return {
        "return_1d": period_return(closes, 1),
        "return_1w": period_return(closes, 5),
        "return_1m": period_return(closes, 21),
        "return_3m": period_return(closes, 63),
        "return_6m": period_return(closes, 126),
        "return_1y": period_return(closes, 252),
        "volatility_30d": annualized_volatility(closes, 30),
        "max_drawdown_1y": max_drawdown(closes[-252:]),
    }
