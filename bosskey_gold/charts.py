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


def sparkline(values, width=24):
    """单行迷你走势（纯方块），用于表格行内的紧凑提示。

    每列取该段**最大值**：走势列只占十来个字符，尖峰被均值抹平后就什么
    都看不出来了。
    """
    if not values:
        return ""
    norm = _normalize(values)
    if len(norm) > width:
        step = len(norm) / width
        norm = [max(norm[int(i * step) : int((i + 1) * step)]) for i in range(width)]
    return "".join(_BLOCKS[min(len(_BLOCKS) - 1, round(v * (len(_BLOCKS) - 1)))] for v in norm)
