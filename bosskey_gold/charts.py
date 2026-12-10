"""终端内嵌图表：细点线价格曲线 + 实心方块成交量柱。

不依赖 rich 的 sparkline（部分 rich 版本不自带），全部自绘。

价格曲线用 `·` 点阵连成细线——方块填充（U+2580 区）会把每列涂实，
整条线看起来像一条粗带子，走势细节被糊掉；盲文点阵（U+2800 区）虽然
细，但点位密度过高、字形破碎，读起来像噪点。折中的 `·` 每列一个点，
纵向插值连接，既细又能看清形态。

视觉语言靠**形状**区分，不靠颜色：
- 价格：`·` 细点线
- 成交量：方块柱（与价格曲线之间留出空行分隔）
- 休市：曲线断开，底部用竖虚线标出缺口位置
"""

from rich.text import Text

# 纵向八分之一格填充，自下而上：▁▂▃▄▅▆▇█（仅成交量柱使用）
_BLOCKS = "▁▂▃▄▅▆▇█"

# 价格曲线的点：半高句点，比 ASCII '.' 更居中、更轻
_DOT = "·"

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


def render_price_curve(values, width=48, height=6, style="cyan", breaks=None):
    """细点线价格曲线，返回 rich Text。

    每个字符列落一个 `·`，落在该列价格对应的行上。相邻列若跨过 2 行以上，
    中间补点把缺口连上——不补的话陡跌处会碎成互不相接的孤点，看不出是
    一条线。只在陡峭段补，平缓段保持单点，整条线仍然是细的。

    不做整列填充、也不用方块：那样每列被涂实，曲线会变成一条粗带子。

    breaks 为断点 bar 索引集合：对应列留空，表示该段休市——
    把停盘连成平线会被误读成"价格横盘"。
    """
    if not values:
        return Text("")
    cols = _columns(values, width)
    norm, _, _ = _normalize(cols)
    n = len(cols)
    lv = [round(v * (height - 1)) for v in norm]
    # 断点索引属于原始 bar 序列，比例必须按 len(values) 算而非压缩后的 n
    break_cols = _break_columns(len(values), width, breaks)

    grid = [[" "] * width for _ in range(height)]
    for c in range(min(n, width)):
        if c in break_cols:
            continue
        grid[height - 1 - lv[c]][c] = _DOT
        # 跨行超过 1 才补，避免平缓段也被填实
        if c > 0 and (c - 1) not in break_cols and abs(lv[c] - lv[c - 1]) > 1:
            for y in range(min(lv[c], lv[c - 1]) + 1, max(lv[c], lv[c - 1])):
                grid[height - 1 - y][c] = _DOT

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
