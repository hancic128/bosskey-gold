"""Tests for charts — 表格内单行 sparkline。"""

from bosskey_gold import charts


def test_sparkline_empty():
    assert charts.sparkline([]) == ""


def test_sparkline_basic():
    """上升序列最后一个字符应是最高档。"""
    out = charts.sparkline([1, 2, 3, 4, 5, 6, 7, 8])
    assert out
    assert out[-1] == charts._BLOCKS[-1]


def test_sparkline_downsampling():
    """超出宽度时按列压缩，长度恰为 width。"""
    out = charts.sparkline(list(range(100)), width=20)
    assert len(out) == 20


def test_sparkline_flat_series():
    """全等值不应抛错，且长度正确。"""
    out = charts.sparkline([5.0] * 10, width=10)
    assert len(out) == 10


def test_sparkline_uses_blocks_only():
    """只能用方块字符，不混入其他符号。"""
    out = charts.sparkline(list(range(30)), width=15)
    assert all(c in charts._BLOCKS for c in out)


def test_sparkline_upsamples_short_series_to_full_width():
    """点数少于目标宽度时也要铺满——30 个交易日不该只占 30 个字符。"""
    out = charts.sparkline([float(i) for i in range(30)], width=80)
    assert len(out) == 80


def test_sparkline_width_independent_of_input_length():
    """各周期喂进不同长度的数据，出来必须一样宽。"""
    widths = {len(charts.sparkline(list(range(n)), width=40)) for n in (5, 30, 96, 500)}
    assert widths == {40}


def test_sparkline_single_point_has_no_trend():
    """单点没有走势可画，给空串，不要伪造一条水平线。"""
    assert charts.sparkline([5.0], width=40) == ""


def test_sparkline_upsampling_keeps_endpoints():
    """线性插值要贴合首尾，上升序列不能被拉平。"""
    out = charts.sparkline([0.0, 10.0], width=9)
    assert out[0] == charts._BLOCKS[0]
    assert out[-1] == charts._BLOCKS[-1]
