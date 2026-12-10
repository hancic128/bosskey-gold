"""终端内嵌图表：box-drawing 折线 + 实心方块成交量柱。

不依赖 rich 的 sparkline（部分 rich 版本不自带），全部自绘。

价格曲线用 box-drawing 字符（`─│╭╮╰╯`）连接，和 `asciichartpy` 等成熟
终端图表库同一套画法。三种方案都试过：

- 方块填充（U+2580 区）：每列涂实，整条线像粗带子，形态被糊掉。
- 单点 `·`：每列一个点，水平段是 `······` 虚线，根本连不成线。
- box-drawing：水平段连续实线，升降段用四角转折，是终端里唯一能画出
  "连续细线"的字符集。

视觉语言靠**形状**区分，不靠颜色：
- 价格：`─│╭╮╰╯` 折线
- 成交量：方块柱（与价格曲线之间留出空行分隔）
- 休市：曲线断开，底部用竖虚线标出缺口位置
"""

from rich.text import Text

# 纵向八分之一格填充，自下而上：▁▂▃▄▅▆▇█（仅成交量柱使用）
_BLOCKS = "▁▂▃▄▅▆▇█"

# 折线字符：与 asciichartpy 同一套（终端里画折线的成熟解法）
_LINE_H, _LINE_V = "─", "│"
_CORNER_TOP_LEFT, _CORNER_TOP_RIGHT = "╭", "╮"
_CORNER_BOT_LEFT, _CORNER_BOT_RIGHT = "╰", "╯"

# 休市断点标记：竖虚线，与实心方块区分得开
GAP_MARK = "┆"


def _normalize(values):
    """把数值序列映射到 0..1，返回 (归一化列表, 最小值, 最大值)。"""
    if not values:
        return [], 0.0, 0.0
    lo, hi = min(values), max(values)
    span = hi - lo
    if span == 0:
        return [0.5] * len(values), lo, hi
    return [(v - lo) / span for v in values], lo, hi


def _columns(values, width):
    """把数值序列压成 width 列，每列取该段的中位值。

    取中位而非最大值：价格曲线反映的是"这一段的水平"，最大值会被单根
    尖刺带偏，看起来像突然拉高。成交量那边反过来取峰值——尖峰不该被抹平。
    """
    n = len(values)
    if n == 0:
        return []
    if n <= width:
        return list(values)
    out = []
    for i in range(width):
        start = round(i * n / width)
        end = round((i + 1) * n / width)
        seg = values[start:end] if end > start else [values[start]]
        s = sorted(seg)
        out.append(s[len(s) // 2])
    return out


def _break_columns(nbars, width, breaks):
    """把 bar 索引上的断点换算成字符列索引。

    nbars 必须是**压缩前**的 bar 数量：breaks 里存的是原始 bar 索引，
    用压缩后的列数做比例会把所有断点挤到最后一列。
    """
    cols = set()
    if not breaks or nbars <= 1:
        return cols
    for idx in breaks:
        cols.add(min(width - 1, round(idx * (width - 1) / (nbars - 1))))
    return cols


def _denoise(values):
    """3 点中值滤波，抹掉单列毛刺。

    不这样做的话，密集的 1 行来回跳动会让折线退化成 `╰╯╰╯` 的碎片，
    拐角接不上，看上去仍然是断的。中值只影响孤立尖刺，不改变趋势。
    """
    n = len(values)
    if n < 3:
        return list(values)
    out = [values[0]]
    for i in range(1, n - 1):
        out.append(sorted(values[i - 1 : i + 2])[1])
    out.append(values[-1])
    return out


def render_price_curve(values, width=48, height=6, style="cyan", breaks=None):
    """细折线价格曲线（box-drawing），返回 rich Text。

    用 `─│╭╮╰╯` 把相邻列真正连起来：水平段是连续实线，升降段用四角转折、
    中间补竖线。这不是自创画法，`asciichartpy` 等成熟终端图表库都是这个
    思路——单点（`·`）在终端里永远连不成线，看上去就是一串散点。

    纵坐标按被画区间的 min/max 归一化到 height 行。

    breaks 为断点 bar 索引集合：对应列整列留空，表示该段休市——
    把停盘连成平线会被误读成"价格横盘"。
    """
    if not values:
        return Text("")
    cols = _denoise(_columns(values, width))
    norm, _, _ = _normalize(cols)
    n = len(cols)
    lv = [round(v * (height - 1)) for v in norm]
    # 断点索引属于原始 bar 序列，比例必须按 len(values) 算而非压缩后的 n
    break_cols = _break_columns(len(values), width, breaks)

    grid = [[" "] * width for _ in range(height)]
    for c in range(min(n, width)):
        if c in break_cols:
            continue
        y = lv[c]
        if c == 0 or (c - 1) in break_cols:
            grid[height - 1 - y][c] = _LINE_H
            continue
        y0, y1 = lv[c - 1], y
        if y0 == y1:
            grid[height - 1 - y][c] = _LINE_H
            continue
        # y 轴向上为增，rows 向下为增，两者相反
        if y0 < y1:  # 上升
            grid[height - 1 - y1][c] = _CORNER_BOT_LEFT
            grid[height - 1 - y0][c] = _CORNER_TOP_RIGHT
        else:  # 下降
            grid[height - 1 - y1][c] = _CORNER_TOP_LEFT
            grid[height - 1 - y0][c] = _CORNER_BOT_RIGHT
        for yy in range(min(y0, y1) + 1, max(y0, y1)):
            grid[height - 1 - yy][c] = _LINE_V

    text = Text()
    for row in grid:
        text.append("".join(row), style=style)
        text.append("\n")
    return text


def render_volume_bars(values, width=48, height=3, style="bright_black"):
    """成交量柱状图，返回 rich Text。"""
    if not values:
        return Text("")
    # 全零（或全等）序列归一化后无区分度，画空白柱而不是满格柱
    lo, hi = min(values), max(values)
    if hi <= lo:
        return Text("\n".join(" " * width for _ in range(height)) + "\n")
    norm, _, _ = _normalize(values)
    n = len(values)
    buckets = []
    for col in range(width):
        start = round(col * n / width)
        end = round((col + 1) * n / width)
        segment = norm[start:end] if end > start else [norm[min(start, n - 1)]]
        buckets.append(max(segment))

    text = Text()
    for row in range(height):
        line = Text()
        threshold = (height - row) / height
        for b in buckets:
            if b >= threshold:
                frac = min(1.0, max(0.0, (b - (height - row - 1) / height) * height))
                idx = min(len(_BLOCKS) - 1, max(0, round(frac * (len(_BLOCKS) - 1))))
                line.append(_BLOCKS[idx], style=style)
            else:
                line.append(" ")
        text.append(line)
        text.append("\n")
    return text


def render_chart(
    bars,
    width=48,
    price_height=6,
    volume_height=3,
    price_style="cyan",
    volume_style="bright_black",
    breaks=None,
    gap_marker=None,
):
    """组合图表：价格曲线 + 成交量柱，纵向拼接为一段文本。

    bars 需按时间升序，字段与 data.fetch_kline 一致（c 为收盘价、v 为成交量）。
    breaks 休市间隔的 bar 索引集合，这些列不画、不连线。
    gap_marker 断点处绘制的标记字符；给出时在底部追加一条标记带。
    """
    if not bars:
        return Text("")
    closes = [b["c"] for b in bars if b.get("c") is not None]
    vols = [b.get("v") or 0.0 for b in bars]
    if not closes:
        return Text("")

    curve = render_price_curve(closes, width, price_height, price_style, breaks)
    bars_text = render_volume_bars(vols, width, volume_height, volume_style)

    out = Text()
    for line in curve.split("\n"):
        if line:
            out.append(line)
            out.append("\n")
    for line in bars_text.split("\n"):
        if line:
            out.append(line)
            out.append("\n")
    if gap_marker and breaks:
        out.append(_gap_row(width, len(closes), breaks, gap_marker))
        out.append("\n")
    return out


def _gap_row(width, count, breaks, marker):
    """在休市断点下方画一条标记带，标出断在哪儿。"""
    if count < 2:
        return Text("")
    cols = [""] * width
    for idx in breaks:
        # 断点落在 bars[idx] 与 bars[idx+1] 之间
        col = min(width - 1, round((idx + 0.5) * width / (count - 1)))
        cols[col] = marker
    row = Text()
    for c in cols:
        row.append(c if c else " ")
    return row


def sparkline(values, width=24):
    """单行迷你走势（纯方块），用于表格行内的紧凑提示。"""
    if not values:
        return ""
    norm, _, _ = _normalize(values)
    if len(norm) > width:
        step = len(norm) / width
        norm = [max(norm[int(i * step) : int((i + 1) * step)]) for i in range(width)]
    return "".join(_BLOCKS[min(len(_BLOCKS) - 1, round(v * (len(_BLOCKS) - 1)))] for v in norm)
