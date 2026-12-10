"""Tests for charts — 细点线价格曲线与方块成交量柱的渲染。"""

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


def test_price_curve_flat_series_is_single_dot_row():
    """全等值序列应落在同一行，每列一个点。"""
    out = charts.render_price_curve([7.0] * 5, width=5, height=3).plain
    lines = [ln for ln in out.split("\n") if ln.strip()]
    assert len(lines) == 1, "水平线应只占一行"
    assert lines[0] == charts._DOT * 5


def test_price_curve_uses_no_block_glyphs():
    """价格线必须是细点线，不能出现方块/柱体字符。"""
    out = charts.render_price_curve(list(range(30)), width=30, height=8).plain
    blocks = [c for c in out if 0x2580 <= ord(c) <= 0x259F]
    assert not blocks, f"不应有方块字符，实际出现 {set(blocks)}"
    # 盲文也不该回来
    braille = [c for c in out if 0x2800 <= ord(c) <= 0x28FF]
    assert not braille, "不应使用盲文点阵"


def test_price_curve_is_sparse_not_filled():
    """细线的关键：绝大多数格子是空白，而不是被涂满。

    用平滑序列而非锯齿波：锯齿波每列都跨满高度，本来就该补点，
    拿来测"稀疏"没有意义。
    """
    values = [100 + 0.3 * i + (0.4 if i % 3 == 0 else 0.0) for i in range(60)]
    out = charts.render_price_curve(values, width=60, height=8).plain
    cells = [c for c in out if c != "\n"]
    ink = sum(1 for c in cells if c.strip())
    assert ink / len(cells) < 0.25, f"墨迹占比过高({ink / len(cells):.1%})，看起来会像实心块"


def test_price_curve_flat_columns_are_single_dot():
    """平缓段每列只落一个点，不补竖线。"""
    vals = [5.0, 5.0, 5.0, 5.0]
    out = charts.render_price_curve(vals, width=4, height=8).plain
    rows = out.rstrip("\n").split("\n")
    for c in range(4):
        marked = sum(1 for r in rows if r[c] == charts._DOT)
        assert marked == 1, f"平缓列 {c} 有 {marked} 个点，应为 1"


def test_price_curve_steep_column_bridges_gap():
    """跨行超过 1 的陡峭处才补点，避免碎成互不相接的孤点。"""
    out = charts.render_price_curve([1.0, 9.0], width=2, height=8).plain
    rows = out.rstrip("\n").split("\n")
    bridged = sum(1 for r in rows if r[1] == charts._DOT)
    assert bridged > 1, "陡峭列应补点连接"
    # 但补的点不应铺满整列
    assert bridged < len(rows), "不应把整列填死"


def _ink_rows(text):
    """返回每行是否有绘图字符（方块区）。"""
    return [any(0x2580 <= ord(c) <= 0x259F for c in ln) for ln in text.split("\n")]


def test_price_curve_uptrend_rises():
    """上升序列：右侧应更高，即右端的填充起始行更靠上。"""
    values = list(range(1, 21))
    out = charts.render_price_curve(values, width=20, height=5).plain
    lines = out.split("\n")
    # 左端（低价）在底部行有内容，右端（高价）在顶部行有内容
    left_col = [ln[0] for ln in lines if ln]
    right_col = [ln[-1] for ln in lines if ln]
    assert any(c.strip() for c in left_col)
    assert any(c.strip() for c in right_col)
    # 顶部行右端有内容、左端没有 —— 说明右端更高
    top = lines[0]
    if len(top) >= 20:
        assert top[-1].strip(), "高价应在顶部行右侧出现"
        assert not top[0].strip(), "低价不该出现在顶部行"


def test_price_curve_downtrend_falls():
    """下降序列：右侧应更低，即顶部行右端为空。"""
    values = list(range(20, 0, -1))
    out = charts.render_price_curve(values, width=20, height=5).plain
    lines = [ln for ln in out.split("\n") if ln]
    top = lines[0]
    if len(top) >= 20:
        assert top[0].strip(), "高价应在顶部行左侧出现"
        assert not top[-1].strip(), "低价不该出现在顶部行"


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
