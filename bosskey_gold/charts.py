"""终端内嵌图表：盲文点阵价格曲线 + 实心方块成交量柱。

不依赖 rich 的 sparkline（部分 rich 版本不自带），全部自绘。

视觉语言刻意区分，使单色终端下也能分辨：
- 价格：盲文点阵曲线（稀疏圆点勾勒出的细线）
- 成交量：实心方块柱（``▁▂▃▄▅▆▇█``，越粗表示成交量越大）

两者不依赖颜色即可区分，满足「不只靠颜色传达信息」的要求。
"""

from rich.text import Text

# 盲文位图：每个字符格含 2 列 × 4 行点，坐标 (列, 行) -> 位掩码
_BRAILLE_BITS = {
    (0, 0): 0x01,
    (1, 0): 0x08,
    (0, 1): 0x02,
    (1, 1): 0x10,
    (0, 2): 0x04,
    (1, 2): 0x20,
    (0, 3): 0x40,
    (1, 3): 0x80,
}

# 成交量柱的 8 级高度
_BLOCKS = "▁▂▃▄▅▆▇█"


def _normalize(values):
    """把数值序列映射到 0..1，返回 (归一化列表, 最小值, 最大值)。"""
    if not values:
        return [], 0.0, 0.0
    lo, hi = min(values), max(values)
    span = hi - lo
    if span == 0:
        return [0.5] * len(values), lo, hi
    return [(v - lo) / span for v in values], lo, hi


def _price_points(values, canvas_w, canvas_h):
    """把价格序列映射成画布像素坐标 [(x, y), ...]，y 轴向上为 0。"""
    norm, _, _ = _normalize(values)
    n = len(norm)
    if n == 0:
        return []
    if n == 1:
        return [(0, canvas_h // 2)]
    pts = []
    for i, v in enumerate(norm):
        x = round(i * (canvas_w - 1) / (n - 1))
        y = round((1.0 - v) * (canvas_h - 1))
        pts.append((x, y))
    return pts


def _draw_line(canvas, canvas_w, canvas_h, p0, p1):
    """在画布上填充两点之间的线段（按主轴步进，保证连通）。"""
    x0, y0 = p0
    x1, y1 = p1
    dx = abs(x1 - x0)
    dy = abs(y1 - y0)
    steps = max(dx, dy)
    if steps == 0:
        canvas[y0][x0] = True
        return
    for i in range(steps + 1):
        x = round(x0 + (x1 - x0) * i / steps)
        y = round(y0 + (y1 - y0) * i / steps)
        if 0 <= x < canvas_w and 0 <= y < canvas_h:
            canvas[y][x] = True


def render_price_curve(values, width=48, height=5, style="cyan", breaks=None):
    """盲文点阵价格曲线，返回 rich Text。

    width/height 以字符为单位，实际像素为 2*width × 4*height。
    breaks 为断点索引集合：这些位置两侧不连线，用来表示休市间隔——
    连起来会被误读成"价格横盘"。x 方向始终等距，保证走势形态可读。
    """
    if not values:
        return Text("")
    canvas_w, canvas_h = width * 2, height * 4
    canvas = [[False] * canvas_w for _ in range(canvas_h)]

    pts = _price_points(values, canvas_w, canvas_h)

    breaks = breaks or set()
    for i in range(len(pts) - 1):
        if i in breaks:
            continue
        _draw_line(canvas, canvas_w, canvas_h, pts[i], pts[i + 1])
    for x, y in pts:
        if 0 <= x < canvas_w and 0 <= y < canvas_h:
            canvas[y][x] = True

    text = Text()
    for row in range(height):
        line = Text()
        for col in range(width):
            px = col * 2
            bits = 0
            for sub_col in (0, 1):
                for sub_row in range(4):
                    if canvas[row * 4 + sub_row][px + sub_col]:
                        bits |= _BRAILLE_BITS[(sub_col, sub_row)]
            line.append(chr(0x2800 + bits) if bits else " ")
        text.append(line)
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
    # 每个字符列对应一段数据，取该段内最大值作为柱高（峰值不漏）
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
                # 同一柱内按比例选块字符，形成渐变高度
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
    price_height=5,
    volume_height=3,
    price_style="cyan",
    volume_style="bright_black",
    breaks=None,
    gap_marker=None,
):
    """组合图表：价格曲线 + 成交量柱，纵向拼接为一段文本。

    bars 需按时间升序，字段与 data.fetch_kline 一致（c 为收盘价、v 为成交量）。
    breaks 休市间隔的 bar 索引集合，这些位置不连线。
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
