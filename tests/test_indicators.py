"""Tests for indicators — 均线、ATR、振幅、内外价差、金银比。"""

import pytest

from bosskey_gold import indicators
from bosskey_gold.data import OZ_TO_GRAM

# ── 均线 ─────────────────────────────────────────────────


def test_sma_basic():
    assert indicators.sma([1, 2, 3, 4, 5], 3) == pytest.approx(4.0)


def test_sma_insufficient_data_returns_none():
    """不足窗口返回 None，不用不足窗口的平均值凑数。"""
    assert indicators.sma([1, 2], 3) is None
    assert indicators.sma([], 3) is None


def test_sma_zero_window():
    assert indicators.sma([1, 2, 3], 0) is None


# ── ATR ──────────────────────────────────────────────────


def _bars(closes, highs=None, lows=None):
    highs = highs or [c + 1 for c in closes]
    lows = lows or [c - 1 for c in closes]
    return [
        {"o": c, "h": h, "l": low, "c": c, "v": 1.0, "p": 0.0, "s": 0.0}
        for c, h, low in zip(closes, highs, lows)
    ]


def test_true_range_uses_prev_close():
    """跳空时真实波幅须考虑昨收，否则波动被低估。"""
    tr = indicators.true_range(high=105.0, low=95.0, prev_close=90.0)
    assert tr == 15.0  # |95-90| = 5, |105-90| = 15 → max 15


def test_true_range_without_prev_close():
    assert indicators.true_range(high=105.0, low=95.0, prev_close=None) == 10.0


def test_atr_basic():
    bars = _bars([100.0] * 16)
    assert indicators.atr(bars, window=14) == pytest.approx(2.0)


def test_atr_insufficient_data():
    assert indicators.atr(_bars([100.0] * 5), window=14) is None


# ── 振幅 ─────────────────────────────────────────────────


def test_amplitude_uses_prev_settle():
    got = indicators.amplitude(high=825.0, low=800.0, prev_settle=810.0)
    assert got == pytest.approx(3.09, abs=0.01)


def test_amplitude_missing_inputs():
    assert indicators.amplitude(None, 800.0, 810.0) is None
    assert indicators.amplitude(825.0, 800.0, 0) is None


# ── 持仓量变化 ───────────────────────────────────────────


def test_oi_change():
    delta, pct = indicators.oi_change(1100, 1000)
    assert delta == 100
    assert pct == pytest.approx(10.0)


def test_oi_change_missing_data():
    assert indicators.oi_change(None, 1000) == (None, None)
    assert indicators.oi_change(1000, None) == (None, None)


# ── 内外价差 ─────────────────────────────────────────────


def test_domestic_price_conversion():
    """3775 USD/oz × 6.67 CNY/USD ÷ 31.1034768 → CNY/g。"""
    got = indicators.domestic_price(3775.0, 6.67)
    expected = 3775.0 * 6.67 / OZ_TO_GRAM
    assert got == pytest.approx(expected)
    assert got == pytest.approx(809.5, abs=0.5)


def test_premium_positive():
    """国内价高于折算价 → 正溢价。"""
    xau, fx = 3775.0, 6.67
    converted = xau * fx / OZ_TO_GRAM
    shfe = converted * 1.02  # 国内溢价 2%
    pct, diff, conv = indicators.premium(shfe, xau, fx)
    assert pct == pytest.approx(2.0, abs=0.05)
    assert diff == pytest.approx(converted * 0.02, abs=0.05)
    assert conv == pytest.approx(converted, abs=0.05)


def test_premium_negative():
    xau, fx = 3775.0, 6.67
    converted = xau * fx / OZ_TO_GRAM
    shfe = converted * 0.98
    pct, _, _ = indicators.premium(shfe, xau, fx)
    assert pct == pytest.approx(-2.0, abs=0.05)


def test_premium_missing_inputs():
    assert indicators.premium(None, 3775.0, 6.67) is None
    assert indicators.premium(810.0, None, 6.67) is None
    assert indicators.premium(810.0, 3775.0, None) is None


def test_premium_zero_conversion_guard():
    """折算价为 0 时不能除零，应返回 None。"""
    assert indicators.premium(810.0, 0.0, 6.67) is None


# ── 金银比 ───────────────────────────────────────────────


def test_gold_silver_ratio_converts_units():
    """沪银以元/千克计价，需 ×1000 折算到元/克再相除。"""
    # 800 元/克 ÷ (10000 元/千克 ÷ 1000 = 10 元/克) = 80
    assert indicators.gold_silver_ratio(800.0, 10000.0) == pytest.approx(80.0)


def test_gold_silver_ratio_missing():
    assert indicators.gold_silver_ratio(None, 10000.0) is None
    assert indicators.gold_silver_ratio(800.0, None) is None
    assert indicators.gold_silver_ratio(800.0, 0.0) is None


# ── 序列提取 ─────────────────────────────────────────────


def test_price_and_volume_series():
    bars = _bars([1.0, 2.0, 3.0])
    assert indicators.price_series(bars) == [1.0, 2.0, 3.0]
    assert indicators.volume_series(bars) == [1.0, 1.0, 1.0]


def test_price_series_skips_none():
    bars = [{"c": 1.0}, {"c": None}, {"c": 3.0}]
    assert indicators.price_series(bars) == [1.0, 3.0]
