"""终端内嵌图表：8 级分档的方块柱趋势 + 成交量柱。

不依赖 rich 的 sparkline（部分 rich 版本不自带），全部自绘。

价格用**柱体**而不是折线：终端一列就是一个字符，折线可用的纵向位置只有
行数那么多（6 行 = 6 档），而方块字符 `▁▂▃▄▅▆▇█` 在每格内还有 8 级细分，
同样的行数下纵向分辨率高 8 倍——这是柱体看起来平滑的根本原因。

平滑还靠**降低采样粒度**：每列聚合多根 K 线取均值，而不是一根一格。
一根一格时相邻列必然在 1~2 档之间反复跳，锯齿感极强；多根压一列后
走势自然连贯。

视觉语言靠**形状**区分，不靠颜色：
- 价格：多行方块柱，底部连成面积，顶部是细分的走势轮廓
- 成交量：同样是方块柱，但行数更少、单独成块
- 休市：整列留空，底部用竖虚线标出缺口位置
"""

from rich.text import Text

# 纵向八分之一格填充，自下而上：▁▂▃▄▅▆▇█
_BLOCKS = "▁▂▃▄▅▆▇█"

# 成交量柱用半透明纹理 ▓，与价格的实心 █ 靠形状/密度区分
_VOL_BLOCKS = "░░▒▒▓▓▓█"

# 价格柱底部留白：留出数据区间 1.2 倍的空白，柱顶才不会贴顶变成一堵墙。
# 留白越大，顶部轮廓起伏越明显——价格波动本身只有区间大小的量级，
# 不放大就全挤在最上一行。
_PRICE_PAD = 1.2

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


def _columns(values, width, agg="median"):
    """把数值序列压成 width 列。

    agg="mean" 用于价格：均值让走势平滑，柱体才不会一列一跳。
    agg="max" 用于成交量（尖峰不该被抹平）。
    agg="median" 保留给需要抗离群点的场景。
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
        if agg == "mean":
            out.append(sum(seg) / len(seg))
        elif agg == "max":
            out.append(max(seg))
        else:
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


def render_price_curve(values, width=48, height=4, style="cyan", breaks=None):
    """价格柱体趋势图，返回 rich Text。

    每列从底部堆到该列价格所在高度，用 `▁▂▃▄▅▆▇█` 做 8 级细分——所以
    4 行实际有 32 档纵向精度，柱顶能贴住价格变化，不会一列一跳。

    聚合取**均值**：values 通常远多于 width（180 根压 60 列），求均值后
    相邻列差异缩小，柱顶连成平滑轮廓。

    底部留白（_PRICE_PAD）：柱体若从数据最小值起算，整段会被压到底边，
    变成一堵墙；留出 1.2 倍区间高度后柱顶浮起来，起伏才看得出来。

    breaks 为断点 bar 索引集合：对应列整列留空，表示该段休市——
    把停盘连成平线会被误读成"价格横盘"。
    """
    if not values:
        return Text("")
    cols = _columns(values, width, agg="mean")
    if not cols:
        return Text("")
    lo, hi = min(cols), max(cols)
    span = hi - lo
    flat = span <= 0
    if flat:
        # 无波动：每列高度固定为最底一格，不归一化（否则会被拉满整块）
        base = full = None
    else:
        base = lo - span * _PRICE_PAD
        full = hi - base
    # 断点索引属于原始 bar 序列，比例必须按 len(values) 算而非压缩后的列数
    break_cols = _break_columns(len(values), width, breaks)

    levels = 8 * height
    grid = [[" "] * width for _ in range(height)]
    for c in range(min(len(cols), width)):
        if c in break_cols:
            continue
        if flat:
            total = 4  # 半格高，看得出有数据但不高
        else:
            frac = min(1.0, max(0.0, (cols[c] - base) / full))
            total = max(1, int(round(frac * (levels - 1))))
        rows, rem = divmod(total, 8)
        for r in range(min(rows, height)):
            grid[height - 1 - r][c] = _BLOCKS[-1]
        if rem and rows < height:
            grid[height - 1 - rows][c] = _BLOCKS[rem - 1]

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
                line.append(_VOL_BLOCKS[idx], style=style)
            else:
                line.append(" ")
        text.append(line)
        text.append("\n")
    return text


def render_chart(
    bars,
    width=48,
    price_height=4,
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
