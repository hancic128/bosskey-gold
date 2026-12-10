"""终端内嵌迷你走势：单行方块 sparkline。

只保留行情表 `Trend` 列用的紧凑走势。底部那块大图（价格柱 + 成交量柱）
已经移除——在终端里它要么是散点、要么是碎折线、要么是一堵墙，三种都
看不清形态，还不如把纵向空间还给行情表。
"""

# 纵向八分之一格填充，自下而上：▁▂▃▄▅▆▇█
_BLOCKS = "▁▂▃▄▅▆▇█"


def _normalize(values):
    """把数值序列映射到 0..1。"""
    if not values:
        return []
    lo, hi = min(values), max(values)
    span = hi - lo
    if span == 0:
        return [0.5] * len(values)
    return [(v - lo) / span for v in values]


def _resample(norm, width):
    """把归一化序列重采样到恰好 width 个点。

    降采样取段内最大值——走势列只占几十个字符，尖峰被均值抹平后就什么都
    看不出来了。升采样走线性插值，让日线档（30 个交易日）也能铺满和分钟档
    一样宽；直接重复每个点会变成一格一格的阶梯块，看着像数据断档。
    """
    n = len(norm)
    if n == width:
        return norm
    if n > width:
        step = n / width
        return [max(norm[int(i * step) : int((i + 1) * step)]) for i in range(width)]
    if width == 1:
        return [norm[0]]
    out = []
    for i in range(width):
        pos = i * (n - 1) / (width - 1)
        lo = int(pos)
        hi = min(lo + 1, n - 1)
        frac = pos - lo
        out.append(norm[lo] * (1 - frac) + norm[hi] * frac)
    return out


def sparkline(values, width=24):
    """单行迷你走势（纯方块），用于表格行内的紧凑提示。

    不论喂进来多少点，结果都恰好 width 个字符——各周期在表格里占同样的
    宽度，切换周期时走势列不会忽宽忽窄。
    """
    if not values or width <= 0:
        return ""
    if len(values) < 2:
        # 单点没有走势可画，铺满一行只会是假的水平线
        return ""
    norm = _resample(_normalize(values), width)
    return "".join(_BLOCKS[min(len(_BLOCKS) - 1, round(v * (len(_BLOCKS) - 1)))] for v in norm)
