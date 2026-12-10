"""主循环：Rich Live + 非阻塞键盘输入。

策略沿用 bosskey-stock：只在输入侧设 raw 参数（去掉 ICANON/ECHO），保留
输出侧的 OPOST（\\n → \\r\\n 转换），全程只需一次 tcsetattr，无需后台线程。
"""

import os
import select
import sys
import termios
from datetime import datetime, timedelta

from rich.box import SIMPLE_HEAD
from rich.cells import cell_len
from rich.console import Group
from rich.live import Live
from rich.table import Table
from rich.text import Text

from . import charts, data, indicators
from . import symbols as sym
from .boss import BossGenerator
from .i18n import lang

# ── 交易时段 ────────────────────────────────────────────

# 上期所日盘 09:00-11:30 / 13:30-15:00，夜盘 20:00-02:30（黄金有夜盘）
_DAY_MORNING = (9 * 60, 11 * 60 + 30)
_DAY_AFTERNOON = (13 * 60 + 30, 15 * 60)
_NIGHT_START = 20 * 60  # 夜盘开始
_NIGHT_END = 2 * 60 + 30  # 夜盘结束（次日 02:30）


def _in_session(now=None):
    """当前是否处于上期所交易时段（含夜盘）。

    夜盘跨零点，须按**所属交易日**判断而非自然日：周二凌晨 01:00 属于周一的
    夜盘（进行中），周二凌晨 03:00 则已收盘（周二自己的夜盘要到 20:00 才
    开始）。若按自然日判断，周二凌晨会被误判为「仍在夜盘」。
    """
    now = now or datetime.now()
    m = now.hour * 60 + now.minute

    # 日盘：按当天星期判断，周末休市
    if now.weekday() >= 5:
        return False
    if _DAY_MORNING[0] <= m <= _DAY_MORNING[1]:
        return True
    if _DAY_AFTERNOON[0] <= m <= _DAY_AFTERNOON[1]:
        return True

    # 夜盘 20:00 起：属于当天，周末不交易
    if m >= _NIGHT_START:
        return now.weekday() < 5

    # 凌晨（< 02:30）：属于前一天的夜盘，前一天须为工作日
    if m <= _NIGHT_END:
        prev_weekday = (now - timedelta(days=1)).weekday()
        return prev_weekday < 5

    return False


# ── 终端：单键输入（保留输出侧 OPOST） ──────────────────


def _setup_tty(fd):
    """设置终端为逐键输入模式，不破坏 \\n → \\r\\n 输出转换。"""
    attrs = termios.tcgetattr(fd)
    # IFLAG：关掉 BRKINT / ICRNL / INPCK / ISTRIP / IXON
    attrs[0] &= ~(termios.BRKINT | termios.ICRNL | termios.INPCK | termios.ISTRIP | termios.IXON)
    # LFLAG：关掉 ECHO / ICANON / ISIG / IEXTEN
    attrs[3] &= ~(termios.ECHO | termios.ICANON | termios.ISIG | termios.IEXTEN)
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSAFLUSH, attrs)


_MAX_WAIT = 0.5  # select 最大等待秒数


def _read_key(fd):
    """非阻塞读一个按键。返回字符或 None。"""
    r, _, _ = select.select([fd], [], [], _MAX_WAIT)
    if r:
        return os.read(fd, 1).decode("utf-8", errors="replace")
    return None


# ── 格式化 ──────────────────────────────────────────────


def _fmt_num(v, dp=2, sign=False):
    """数值格式化：None → '--'，可选正负号。"""
    if v is None:
        return "--"
    spec = f"+.{dp}f" if sign else f".{dp}f"
    return format(v, spec)


def _fmt_int(v):
    """整数格式化，带千分位；None → '--'。"""
    if v is None:
        return "--"
    return f"{v:,}"


def _fmt_compact(v):
    """大数紧凑格式化：12345 → '12.3k'，1234567 → '1.23M'。"""
    if v is None:
        return "--"
    av = abs(v)
    if av >= 1_000_000:
        return f"{v / 1_000_000:.2f}M"
    if av >= 1_000:
        return f"{v / 1_000:.1f}k"
    return f"{v:.0f}"


def _price_style(v):
    """按涨跌方向着色：正红负绿（与 A 股红涨绿跌一致）。"""
    if v is None or v == 0:
        return None
    return "red3" if v > 0 else "green3"


# ── 行情表格 ────────────────────────────────────────────


# 走势列最大宽度：再宽也不会多出信息（单日中还能分辨的起伏到这儿就饱和了）
_MAX_SPARK = 80

# K 线周期循环。0 是特殊档：日线，走势覆盖最近 30 个交易日。
# 只列新浪 FewMin 接口支持的档位——塞进 10/20 这类值只会拿到空响应。
_PERIODS = (5, 15, 30, 60, 0)
_DAILY_DAYS = 30


def _next_period(period):
    """t 键的周期循环：分钟周期逐个递进，末了接 30 日档再回到 5m。"""
    try:
        return _PERIODS[(_PERIODS.index(period) + 1) % len(_PERIODS)]
    except ValueError:
        return 5


def _period_label(period):
    """状态栏与表头用的周期标签。0 表示日线。"""
    return f"{_DAILY_DAYS}d" if period == 0 else f"{period}m"


def _natural_width(contents, tr, period=5):
    """量一组列在"不压缩"时的实际占宽（含列间 padding）。

    contents 是 {列名: [该列所有单元格文本]}。取表头与各单元格里最宽的
    那个——Rich 最终也按内容定列宽，这样才能算出真实余量。

    不用"超宽 Console 渲染一次"的办法：Rich 会把表格拉伸到 console
    宽度，量出来的永远是 console 宽度，而非内容宽度。
    """
    total = 0
    for key, cells in contents.items():
        label = tr(key)
        if key == "col_spark":
            label = f"{label} {_period_label(period)}"
        widest = max([cell_len(label)] + [cell_len(c) for c in cells])
        total += widest + 2  # 左右各 1 空格 padding
    return total + 2 * (len(contents) - 1)  # 列间隔


def _build_quote_table(quotes, order, tr, colorize=True, spark_data=None, width=None, period=5):
    """行情表：按 order 中的标的顺序渲染。

    列按终端宽度自适应：窄屏时从右往左依次隐藏次要列（迷你走势 → 均价 →
    持仓量 → 成交量），保证「标的名 + 最新价 + 涨跌幅」始终可见。标名列
    禁止折行——否则 "SHFE Gold" 会被拆成两行，扫视时极易看错行。

    period 为该走势列的 K 线周期，写进表头（Trend 5m），避免看不出级别。
    """
    # 列优先级：靠前的更重要，窄屏时从末尾裁剪。
    # 估算宽度含每列的左右 padding（各 1 空格）。
    columns = [
        ("col_symbol", 15, True),
        ("col_price", 10, True),
        ("col_chg_pct", 9, True),
        ("col_high", 10, True),
        ("col_low", 10, True),
        ("col_vol", 9, False),
        ("col_oi", 9, False),
        ("col_avg", 9, False),
        # 走势列宽度按终端余量动态分配（见下方 _spark_width），22 是最小值
        ("col_spark", 22, False),
    ]

    # 先把每行每列要显示的文本算出来：列宽要按真实内容定，而内容
    # 依赖行情数据，所以必须先渲染再建表。
    def cell(q, getter, fmt, style=None):
        if q is None:
            return Text("--")
        return Text(fmt(getter(q)), style=style)

    rows = []
    for sym_ in order:
        q = quotes.get(sym_.sina)
        style = _price_style(q.get("change_pct")) if colorize and q else None
        rows.append(
            {
                "col_symbol": Text(sym_.name, style=style),
                "col_price": cell(
                    q, lambda x: x.get("price"), lambda v: _fmt_num(v, sym_.decimals), style
                ),
                "col_chg_pct": cell(
                    q,
                    lambda x: x.get("change_pct"),
                    lambda v: _fmt_num(v, 2, sign=True) + "%",
                    style,
                ),
                "col_high": cell(
                    q, lambda x: x.get("high"), lambda v: _fmt_num(v, sym_.decimals), style
                ),
                "col_low": cell(
                    q, lambda x: x.get("low"), lambda v: _fmt_num(v, sym_.decimals), style
                ),
                "col_vol": cell(q, lambda x: x.get("volume"), _fmt_compact, style),
                "col_oi": cell(q, lambda x: x.get("open_interest"), _fmt_compact, style),
                "col_avg": cell(
                    q, lambda x: x.get("avg_price"), lambda v: _fmt_num(v, sym_.decimals), style
                ),
            }
        )

    spark_width = 22
    if width:
        keep = list(columns)
        while keep:
            need = sum(c[1] for c in keep) + 2 * (len(keep) - 1)
            if need <= width:
                break
            for i in range(len(keep) - 1, -1, -1):
                if not keep[i][2]:
                    del keep[i]
                    break
            else:
                break
        columns = keep
        # 余量给走势列：按其余列的**真实内容宽度**算，估算值普遍虚高。
        if any(k == "col_spark" for k, _, _ in columns):
            contents = {
                c[0]: [str(r[c[0]].plain) for r in rows] for c in columns if c[0] != "col_spark"
            }
            base = _natural_width(contents, tr, period)
            spark_width = max(22, min(_MAX_SPARK, width - base - 2))

    table = Table(
        box=SIMPLE_HEAD,
        show_header=True,
        header_style="",
        show_edge=False,
        show_lines=False,
        padding=(0, 1),
    )
    for key, _, is_primary in columns:
        label = tr(key)
        if key == "col_spark":
            # 走势列注明级别，否则看不出是分钟级还是日级
            label = f"{label} {_period_label(period)}"

        col = Text(label)
        if is_primary:
            table.add_column(col, no_wrap=True, overflow="ellipsis")
        elif key == "col_spark":
            # 走势是定长字符画，宽度要跟自己算出来的一致，否则会被截断
            table.add_column(col, no_wrap=True, width=spark_width)
        else:
            table.add_column(col, no_wrap=True)

    for sym_, row in zip(order, rows):
        spark = ""
        if spark_data and sym_.key in spark_data:
            spark = charts.sparkline(spark_data[sym_.key], width=spark_width)
        cells = dict(row)
        cells["col_spark"] = Text(spark, style="bright_black" if spark else None)
        table.add_row(*[cells[key] for key, _, _ in columns])
    return table


# ── 内外价差区块 ────────────────────────────────────────


def _build_premium(quotes, tr, colorize=True):
    """内外价差区块：把沪金、伦敦金、汇率折算成同一口径后对比。

    三个数据源时间戳不同步，故结果是估算值，标题里标注。
    """
    au = quotes.get("nf_AU0")
    xau = quotes.get("hf_XAU")
    fx = quotes.get("fx_susdcny")

    au_px = au.get("price") if au else None
    xau_px = xau.get("price") if xau else None
    fx_px = fx.get("price") if fx else None

    prem = indicators.premium(au_px, xau_px, fx_px)

    table = Table(
        box=SIMPLE_HEAD,
        show_header=False,
        show_edge=False,
        show_lines=False,
        padding=(0, 1),
        title=Text(tr("premium_title"), style="bold yellow"),
    )
    table.add_column(Text(""))
    table.add_column(Text(""))

    def row(label, value, style=None):
        table.add_row(Text(label, style="bright_black"), Text(value, style=style))

    row(tr("premium_xau"), _fmt_num(xau_px, 2))
    row(tr("premium_fx"), _fmt_num(fx_px, 4))
    if prem:
        pct, diff, converted = prem
        row(tr("premium_converted"), _fmt_num(converted, 2))
        row(
            tr("premium_diff"),
            _fmt_num(diff, 2, sign=True),
            _price_style(diff) if colorize else None,
        )
        row(
            tr("premium_pct"),
            _fmt_num(pct, 2, sign=True) + "%",
            _price_style(pct) if colorize else None,
        )
    else:
        row(tr("premium_converted"), "--")
        row(tr("premium_diff"), "--")
        row(tr("premium_pct"), "--")

    # 金银比
    ag = quotes.get("nf_AG0")
    ratio = indicators.gold_silver_ratio(au_px, ag.get("price") if ag else None)
    row(tr("gold_silver_ratio"), _fmt_num(ratio, 2))
    row(tr("premium_note"), "", None)
    return table


# ── 状态栏 ──────────────────────────────────────────────


def _build_status(
    quotes,
    offline,
    ts,
    tr,
    colorize=True,
    period=5,
    interval=3,
    closed=False,
    boss_mode=False,
):
    """底部状态行：刷新时间、K 线周期、休市标记。"""
    text = Text()
    if offline:
        text.append(tr("offline") + " ", style="bold red")
    if closed:
        text.append(tr("after_hours") + " ", style="yellow")
    if boss_mode:
        text.append(tr("boss_mode") + " ", style="bold green")
    text.append(tr("last_update") + f" {ts}", style="bright_black")
    text.append("  ")
    text.append(tr("refresh") + f" {interval}s", style="bright_black")
    text.append("  ")
    text.append(f"{tr('chart_period')}: {_period_label(period)}", style="bright_black")
    return text


def _build_help(tr):
    """快捷键提示行。"""
    return Text(tr("help_hint"), style="bright_black")


# ── 主循环 ──────────────────────────────────────────────


def main_loop(cfg, lang_code=None):
    """盯盘主循环。"""
    display = cfg.get("display", {})
    interval = display.get("refresh_interval", 3)
    period = display.get("chart_period", 5)
    colorize = bool(display.get("colorize", False))

    lang_state = lang(lang_code if lang_code is not None else display.get("lang", "en"))
    tr = lang_state["t"]

    # 启用标的：配置优先，缺省用注册表的默认集合
    enabled_keys = cfg.get("symbols", {}).get("enabled") or [s.key for s in sym.enabled_symbols()]
    order = [s for s in sym.SYMBOLS if s.key in enabled_keys]
    if not order:
        order = sym.enabled_symbols()

    # 主行情标的（沪金主力）用于图表与价差计算
    main_symbol = sym.resolve("shfe_au")

    boss = BossGenerator()
    boss_mode = False
    show_help = True

    # 首次拉取
    initial = data.fetch([s.sina for s in order])
    quotes = initial or {}
    offline = initial is None
    last_refresh = datetime.now().timestamp()

    # 图表 K 线缓存：按周期缓存，切换周期时重新拉取
    kline_cache = {}
    kline_period = period
    bars = []

    def _load_bars():
        """拉取当前周期 K 线。

        每次都重新请求：K 线是图表的唯一数据源，命中旧缓存会让曲线停在
        启动那一刻——行情在跳，曲线不动。
        """
        nonlocal bars
        if kline_period == 0:
            fetched = data.fetch_kline(main_symbol.sina, kind="Daily")
        else:
            fetched = data.fetch_kline(main_symbol.sina, period=kline_period)
        if fetched is None:
            # 请求失败时保留上一份数据，避免图表整段消失
            bars = kline_cache.get(kline_period) or []
            return
        kline_cache[kline_period] = fetched
        bars = fetched

    _load_bars()

    fd = sys.stdin.fileno()
    old_tty = termios.tcgetattr(fd)
    try:
        _setup_tty(fd)

        with Live(auto_refresh=False, screen=True) as live:
            ts = datetime.now().strftime("%H:%M:%S")
            live.update(
                _build_view(
                    quotes,
                    order,
                    bars,
                    kline_period,
                    tr,
                    offline,
                    ts,
                    colorize=colorize,
                    show_help=show_help,
                    interval=interval,
                    width=live.console.width,
                    closed=not _in_session(),
                ),
                refresh=True,
            )

            while True:
                key = _read_key(fd)
                if key == "q" or key == "\x03":  # q / Ctrl+C
                    break
                if key == "b":
                    boss_mode = not boss_mode
                    if boss_mode:
                        boss.reset()
                if key == "t":  # 切换 K 线周期（分钟档逐个递进，末尾是 30 日）
                    period = _next_period(period)
                    kline_period = period
                    _load_bars()
                if key == "l":  # 中英切换（会话内，不持久化）
                    lang_state = lang("zh" if lang_state["code"] == "en" else "en")
                    tr = lang_state["t"]
                if key == "h":  # 快捷键提示开关
                    show_help = not show_help
                force = key == "r"

                # ── 老板模式（跳过行情渲染） ──
                if boss_mode:
                    now = datetime.now()
                    status = _build_status(
                        quotes,
                        offline,
                        now.strftime("%H:%M:%S"),
                        tr,
                        colorize,
                        kline_period,
                        interval,
                        closed=not _in_session(now),
                        boss_mode=True,
                    )
                    live.update(boss.render(tr, status=status.plain), refresh=True)
                    continue

                # ── 行情 ──
                now = datetime.now()
                ts = now.strftime("%H:%M:%S")
                closed = not _in_session(now)
                elapsed = now.timestamp() - last_refresh

                if force or (not closed and elapsed >= interval):
                    result = data.fetch([s.sina for s in order])
                    if result is None:
                        offline = True
                    else:
                        offline = False
                        quotes = result
                    # 图表数据随行情刷新（K 线接口同时给出最新一根）
                    _load_bars()
                    last_refresh = now.timestamp()

                live.update(
                    _build_view(
                        quotes,
                        order,
                        bars,
                        kline_period,
                        tr,
                        offline,
                        ts,
                        colorize=colorize,
                        show_help=show_help,
                        interval=interval,
                        width=live.console.width,
                        closed=closed,
                    ),
                    refresh=True,
                )
    except KeyboardInterrupt:
        pass
    finally:
        try:
            termios.tcsetattr(fd, termios.TCSADRAIN, old_tty)
        except (ValueError, termios.error, OSError):
            pass


def _build_view(
    quotes,
    order,
    bars,
    period,
    tr,
    offline,
    ts,
    colorize=True,
    show_help=True,
    interval=3,
    width=None,
    closed=False,
    boss_mode=False,
):
    """组装整屏视图。"""
    # 迷你走势：覆盖最近约一个交易日的 K 线，太短看不出日内形态。
    # 5 分钟线一天约 100 根（含夜盘）；其他周期按同等的"一日跨度"折算，
    # 但至少取 24 根，否则 60m 周期只剩 8 根，画出来就是几根竖条。
    #
    # 采样粒度跟着走势列宽度走：每列平均压 3 根，一根一列必然锯齿，
    # 压太多又会把日内起伏抹平。走势列宽约等于终端宽度减去其余列的
    # 常见占宽（约 95 列），估小无害——列比数据多时是重复填充，列比
    # 数据少才会截断。
    spark_data = None
    if bars:
        if period == 0:
            # 日线档：最近 30 个交易日，不做分钟级的"一日跨度"换算
            span = min(len(bars), _DAILY_DAYS)
        else:
            cols = max(12, (width or 100) - 95)
            want = cols * 3
            day_span = round(480 / max(period, 1))
            span = max(24, min(len(bars), max(day_span, want)))
        spark_data = {"shfe_au": [b["c"] for b in bars[-span:] if b.get("c") is not None]}
    parts = [_build_quote_table(quotes, order, tr, colorize, spark_data, width, period)]
    parts.append(_build_premium(quotes, tr, colorize))
    parts.append(
        _build_status(
            quotes,
            offline,
            ts,
            tr,
            colorize,
            period,
            interval,
            closed,
            boss_mode,
        )
    )
    if show_help:
        parts.append(_build_help(tr))
    return Group(*parts)
