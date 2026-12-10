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
