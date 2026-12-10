"""Tests for data layer — Sina API response parsing.

字段下标均按实测标定固化在此，解析器一旦改错下标这些用例会立刻失败。
"""

import pytest

from bosskey_gold import data

# ── nf_ 国内期货 ─────────────────────────────────────────


def _futures_fields():
    """构造一条 44 字段的 nf_ 响应（值取自实测快照）。"""
    f = [""] * 44
    f[0] = "黄金连续"
    f[2] = "813.000"  # 开盘
    f[3] = "821.640"  # 最高
    f[4] = "807.960"  # 最低
    f[6] = "813.900"  # 买价
    f[7] = "813.940"  # 卖价
    f[8] = "813.900"  # 最新价
    f[10] = "810.580"  # 昨结算
    f[11] = "1"
    f[12] = "2"
    f[13] = "172569.000"  # 持仓量
    f[14] = "281580"  # 成交量
    f[15] = "沪"
    f[16] = "黄金"
    f[17] = "2026-12-10"
    f[27] = "814.534"  # 均价
    return f


def test_parse_futures():
    q = data._parse("nf_AU0", _futures_fields())
    assert q is not None
    assert q["name"] == "黄金连续"
    assert q["price"] == 813.900
    assert q["open"] == 813.000
    assert q["high"] == 821.640
    assert q["low"] == 807.960
    assert q["prev_settle"] == 810.580
    assert q["volume"] == 281580
    assert q["open_interest"] == 172569
    assert q["avg_price"] == 814.534
    assert q["date"] == "2026-12-10"


def test_futures_change_uses_prev_settle_not_pre_close():
    """期货涨跌幅必须以昨结算为基数——这是与股票口径的关键差异。"""
    q = data._parse("nf_AU0", _futures_fields())
    assert q["change"] == pytest.approx(3.32, abs=0.01)
    assert q["change_pct"] == pytest.approx(0.41, abs=0.01)


def test_futures_short_input_returns_none():
    assert data._parse("nf_AU0", ["黄金连续", "1"]) is None


# ── gds_ 上金所现货 ──────────────────────────────────────


def _sge_fields():
    f = [""] * 14
    f[0] = "812.71"  # 最新价
    f[2] = "812.71"  # 开盘
    f[3] = "813.19"  # 卖价（不是最高价）
    f[4] = "818.00"  # 最高
    f[5] = "806.00"  # 最低
    f[6] = "11:48:35"
    f[7] = "807.40"  # 昨收
    f[8] = "811.00"  # 昨结算
    f[9] = "218490"  # 成交量
    f[10] = "356.00"  # 持仓量
    f[11] = "462.00"
    f[12] = "2026-12-10"
    f[13] = "沪金99"
    return f


def test_parse_sge():
    q = data._parse("gds_AU9999", _sge_fields())
    assert q is not None
    assert q["name"] == "沪金99"
    assert q["price"] == 812.71
    assert q["high"] == 818.00
    assert q["low"] == 806.00
    assert q["prev_settle"] == 811.00
    assert q["volume"] == 218490
    assert q["open_interest"] == 356
    assert q["time"] == "11:48:35"
    assert q["date"] == "2026-12-10"


def test_sge_high_is_not_field3():
    """最高价在 [4]，字段 [3] 是实时卖价——两者数值接近但含义不同。"""
    q = data._parse("gds_AU9999", _sge_fields())
    assert q["high"] == 818.00
    assert q["high"] != 813.19


# ── hf_ 国际期货 ─────────────────────────────────────────


def _intl_fields():
    f = [""] * 14
    f[0] = "3785.17"  # 最新价
    f[1] = "3832.580"  # 昨结算
    f[2] = "3785.17"  # 开盘
    f[3] = "3785.52"  # 最高
    f[4] = "3842.70"  # 昨结算参考位（不是最低价）
    f[5] = "3754.28"  # 最低
    f[6] = "11:48:00"
    f[7] = "3832.58"  # 昨收
    f[8] = "3834.67"
    f[12] = "2026-12-10"
    f[13] = "伦敦金（现货黄金）"
    return f


def test_parse_intl():
    q = data._parse("hf_XAU", _intl_fields())
    assert q is not None
    assert q["price"] == 3785.17
    assert q["prev_settle"] == 3832.580
    assert q["high"] == 3785.52
    assert q["low"] == 3754.28
    assert q["date"] == "2026-12-10"


def test_intl_low_is_field5_not_field4():
    """最低价在 [5]；[4] 是昨结算参考位，取错会让最低价高于最高价。"""
    q = data._parse("hf_XAU", _intl_fields())
    assert q["low"] == 3754.28
    assert q["low"] < q["high"]


# ── fx_ 外汇 ─────────────────────────────────────────────


def _fx_fields():
    """实测 fx_sxauusd 样本：昨收[3] + 涨跌额[11] == 现价[1]。"""
    f = [""] * 18
    f[0] = "11:45:01"
    f[1] = "3787.2662961091"  # 现价
    f[2] = "3787.2662961091"  # 开盘
    f[3] = "3834.1438443819"  # 昨收
    f[4] = "905977.3764769990"  # 买量
    f[5] = "3836.7033529562"  # 最高
    f[6] = "3846.5486271491"
    f[7] = "3755.9508895014"  # 最低
    f[8] = "3787.2662961091"
    f[9] = "黄金盎司兑美元"
    f[10] = "-1.2226"  # 涨跌幅(%)
    f[11] = "-46.8775"  # 涨跌额
    f[12] = "90.5977"  # 振幅
    f[17] = "2026-12-10"
    return f


def test_parse_fx():
    q = data._parse("fx_sxauusd", _fx_fields())
    assert q is not None
    assert q["price"] == pytest.approx(3787.2662961091)
    assert q["prev_settle"] == pytest.approx(3834.1438443819)
    assert q["change"] == pytest.approx(-46.8775)
    assert q["change_pct"] == pytest.approx(-1.2226)
    assert q["high"] == pytest.approx(3836.7033529562)
    assert q["low"] == pytest.approx(3755.9508895014)


def test_fx_fields_are_self_consistent():
    """昨收 + 涨跌额 == 现价，且 涨跌额/昨收*100 == 接口给的涨跌幅。

    容差 1e-3：接口的涨跌额只有 4 位小数，而现价给到 13 位，两者相加必然
    带有约 5e-5 的舍入误差——这是接口精度限制，不是解析错误。
    """
    q = data._parse("fx_sxauusd", _fx_fields())
    assert q["prev_settle"] + q["change"] == pytest.approx(q["price"], abs=1e-3)
    assert q["change"] / q["prev_settle"] * 100 == pytest.approx(q["change_pct"], abs=0.001)


def test_fx_prev_settle_is_field3_not_field4():
    """昨收在 [3]；[4] 是买量（量级完全不同）。"""
    q = data._parse("fx_sxauusd", _fx_fields())
    assert q["prev_settle"] != 905977.3764769990


# ── s_ 场内基金 ──────────────────────────────────────────


def _etf_fields():
    return ["黄金ETF", "7.709", "0.054", "0.71", "3433364", "264018"]


def test_parse_etf():
    q = data._parse("s_sh518880", _etf_fields())
    assert q is not None
    assert q["name"] == "黄金ETF"
    assert q["price"] == 7.709
    assert q["change"] == 0.054
    assert q["change_pct"] == 0.71
    assert q["volume"] == 3433364
    assert q["prev_settle"] == pytest.approx(7.655)


# ── 通用 ─────────────────────────────────────────────────


def test_unknown_prefix_returns_none():
    assert data._parse("zz_unknown", ["a", "b"]) is None


def test_fetch_empty_codes_returns_empty_dict():
    assert data.fetch([]) == {}


def test_number_helpers():
    assert data._f("") is None
    assert data._f("  ") is None
    assert data._f("1.5") == 1.5
    assert data._f("abc") is None
    assert data._i("") is None
    assert data._i("123.9") == 123
    assert data._i("abc") is None


# ── 交易时段缺口检测 ──────────────────────────────────────


def _bar(t, c=100.0):
    return {"d": t, "c": c, "v": 1.0}


def test_bar_gaps_detects_lunch_break():
    """午休 125 分钟应被识别为缺口。"""
    bars = [
        _bar("2026-12-10 11:25:00"),
        _bar("2026-12-10 11:30:00"),
        _bar("2026-12-10 13:35:00"),
        _bar("2026-12-10 13:40:00"),
    ]
    gaps = data.bar_gaps(bars)
    assert gaps == [(1, 125.0)]


def test_bar_gaps_contiguous_bars_have_no_gap():
    bars = [_bar(f"2026-12-10 10:{m:02d}:00") for m in (0, 5, 10, 15)]
    assert data.bar_gaps(bars) == []


def test_bar_gaps_detects_overnight():
    """夜盘收盘到日盘开市的 395 分钟缺口。"""
    bars = [
        _bar("2026-12-10 02:25:00"),
        _bar("2026-12-10 02:30:00"),
        _bar("2026-12-10 09:05:00"),
    ]
    gaps = data.bar_gaps(bars)
    assert len(gaps) == 1
    assert gaps[0][0] == 1
    assert gaps[0][1] == 395.0


def test_bar_gaps_short_pause_is_not_gap():
    """10 分钟间隔（集合竞价）低于阈值，不算缺口。"""
    bars = [_bar("2026-12-10 10:15:00"), _bar("2026-12-10 10:25:00")]
    assert data.bar_gaps(bars) == []


def test_bar_gaps_tolerates_bad_timestamps():
    bars = [_bar("bogus"), _bar("2026-12-10 10:05:00"), _bar("")]
    assert data.bar_gaps(bars) == []


def test_bar_gaps_single_bar():
    assert data.bar_gaps([_bar("2026-12-10 10:00:00")]) == []
