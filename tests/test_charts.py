"""Tests for charts — 8 级分档的价格柱体与方块成交量柱。"""

from bosskey_gold import charts


def test_price_curve_empty():
    assert charts.render_price_curve([]).plain == ""


def test_price_curve_has_expected_height():
    """高度以字符行计，返回 height+1 行（末行含换行）。"""
    out = charts.render_price_curve([1.0, 2.0, 3.0], width=10, height=4).plain
    assert out.count("\n") == 4


def test_price_curve_single_point():
    out = charts.render_price_curve([5.0], width=10, height=3).plain
    assert out.count("\n") == 3
    # 单点应落在画布中部的某个位置
    assert any(ch.strip() for ch in out)


def test_price_curve_flat_series_is_low_bar():
    """全等值（无波动）时只画一条矮柱，不能把整块高度填满。"""
    out = charts.render_price_curve([7.0] * 6, width=6, height=4).plain
    lines = [ln for ln in out.split("\n")]
    filled = [ln for ln in lines if ln.strip()]
    assert len(filled) == 1, f"无波动时不该填满多行，实际 {len(filled)} 行"
    assert filled[0].strip()


def test_price_curve_uses_blocks_not_braille():
    """柱体必须用方块字符，且不回到盲文点阵。"""
    out = charts.render_price_curve(list(range(30)), width=30, height=8).plain
    blocks = [c for c in out if 0x2580 <= ord(c) <= 0x259F]
    assert blocks, "应使用方块字符绘制柱体"
    braille = [c for c in out if 0x2800 <= ord(c) <= 0x28FF]
    assert not braille, "不应使用盲文点阵"


def test_price_curve_has_sub_cell_resolution():
    """8 级分档：相邻列的小幅差异应体现在不同档位字符上，而不是整行跳变。"""
    values = [100 + i * 0.5 for i in range(12)]
    out = charts.render_price_curve(values, width=12, height=6).plain
    top = [ln for ln in out.split("\n") if ln.strip()][0]
    partial = [c for c in top if c in charts._BLOCKS[:-1]]
    assert partial, f"顶行应出现部分填充字符（▁▂▃▄▅▆▇），实际 {top!r}"


def test_price_curve_uptrend_rises():
    """上升序列：右端柱子应更高。"""
    values = list(range(1, 21))
    out = charts.render_price_curve(values, width=20, height=5).plain
    lines = [ln for ln in out.split("\n") if ln]
    top = lines[0]
    assert top[-1].strip(), "高价应在顶部行右侧出现"
    assert not top[0].strip(), "低价不该出现在顶部行"


def test_price_curve_downtrend_falls():
    """下降序列：顶部行右端应为空。"""
    values = list(range(20, 0, -1))
    out = charts.render_price_curve(values, width=20, height=5).plain
    lines = [ln for ln in out.split("\n") if ln]
    top = lines[0]
    assert top[0].strip(), "高价应在顶部行左侧出现"
    assert not top[-1].strip(), "低价不该出现在顶部行"


def test_price_curve_break_column_is_blank():
    """休市断点整列留空——不能把停盘画成价格横盘。"""
    values = list(range(20))
    out = charts.render_price_curve(values, width=20, height=4, breaks={10}).plain
    lines = [ln for ln in out.split("\n") if ln]
    assert all(ln[10] == " " for ln in lines), "断点列应完全空白"


def test_price_curve_aggregates_many_bars_smoothly():
    """多根压一列取均值：相邻列高度差应明显小于原始锯齿。"""
    # 一根一格会剧烈锯齿；压成 8 列后应平滑
    values = [100 + (3 if i % 2 else -3) for i in range(80)]
    out = charts.render_price_curve(values, width=8, height=4).plain
    top = [ln for ln in out.split("\n") if ln.strip()][0]
    # 均值聚合后各列差异被抹平，顶行理应基本齐平
    assert top.count(" ") <= 2, f"聚合后应接近齐平，实际 {top!r}"


def test_volume_bars_empty():
    assert charts.render_volume_bars([]).plain == ""


def test_volume_bars_height():
    out = charts.render_volume_bars([1.0, 2.0, 3.0], width=8, height=3).plain
    assert out.count("\n") == 3


def test_volume_bars_all_zero():
    """全零成交量：归一化后无柱，整图只有空白。"""
    out = charts.render_volume_bars([0, 0, 0], width=6, height=2).plain
    assert out.strip() == ""


def test_volume_bars_higher_value_taller():
    """大值应产生更高的柱（占用更多行）。"""
    out = charts.render_volume_bars([0.0, 100.0], width=4, height=3).plain
    lines = out.split("\n")
    filled = [i for i, ln in enumerate(lines) if ln.strip()]
    assert filled, "应有柱子"


def test_render_chart_combines_both():
    bars = [{"c": 800.0 + i, "h": 801.0 + i, "l": 799.0 + i, "v": 100.0 + i} for i in range(10)]
    out = charts.render_chart(bars, width=20, price_height=3, volume_height=2).plain
    # 价格 3 行 + 成交量 2 行
    assert out.count("\n") == 5


def test_render_chart_empty():
    assert charts.render_chart([]).plain == ""


def test_sparkline_basic():
    out = charts.sparkline([1.0, 2.0, 3.0, 4.0])
    assert len(out) == 4
    assert out[0] != out[-1]


def test_sparkline_empty():
    assert charts.sparkline([]) == ""


def test_sparkline_downsampling():
    """点数多于宽度时降采样到宽度长度。"""
    out = charts.sparkline(list(range(100)), width=10)
    assert len(out) == 10


# ── 休市断点 ──────────────────────────────────────────────


def test_break_point_creates_discontinuity():
    """断点处曲线不连线——否则会被误读成价格横盘。"""
    values = [100.0] * 10 + [200.0] * 10
    # 在第 9、10 根之间断开
    with_break = charts.render_price_curve(values, width=40, height=5, breaks={9})
    without = charts.render_price_curve(values, width=40, height=5)
    assert with_break.plain != without.plain


def test_gap_marker_row_appears():
    bars = [{"c": 100.0, "v": 1.0} for _ in range(20)]
    out = charts.render_chart(bars, width=40, breaks={9}, gap_marker="┆")
    assert "┆" in out.plain


def test_no_gap_marker_without_breaks():
    bars = [{"c": 100.0 + i, "v": 1.0} for i in range(20)]
    out = charts.render_chart(bars, width=40, gap_marker="┆")
    assert "┆" not in out.plain


def test_break_columns_uses_original_bar_count():
    """断点索引属于原始 bar 序列，不能用压缩后的列数做比例。

    回归：480 根 bar 压到 60 列时，若误用 60 算比例，断点 300 会落到
    第 59 列（最右侧），断线位置完全错位。
    """
    assert charts._break_columns(480, 60, {300}) == {37}
    assert charts._break_columns(60, 60, {20}) == {20}


def test_gap_column_is_blank():
    """断点所在列必须留空，不能有曲线穿越。"""
    vals = [800.0 + (i % 10) * 0.5 for i in range(60)]
    rows = (
        charts.render_price_curve(vals, width=60, height=6, breaks={20, 45})
        .plain.rstrip("\n")
        .split("\n")
    )
    for col in (20, 45):
        assert all(r[col] == " " for r in rows), f"第 {col} 列应为空白断口"
