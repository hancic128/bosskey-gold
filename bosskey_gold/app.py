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
        ("col_spark", 22, False),
    ]

    if width:
        # 估算所需宽度（含列间 padding 与边框），逐列裁剪到能放下
        keep = list(columns)
        while keep:
            need = sum(c[1] for c in keep) + 2 * (len(keep) - 1)
            if need <= width:
                break
            # 移除最右边的可选列
            for i in range(len(keep) - 1, -1, -1):
                if not keep[i][2]:
                    del keep[i]
                    break
            else:
                break
        columns = keep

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
            label = f"{label} {period}m"
        col = Text(label)
        if is_primary:
            table.add_column(col, no_wrap=True, overflow="ellipsis")
        else:
            table.add_column(col, no_wrap=True)

    def cell(q, getter, fmt, style=None):
        if q is None:
            return Text("--")
        return Text(fmt(getter(q)), style=style)

    for s in order:
        q = quotes.get(s.sina)
        style = _price_style(q.get("change_pct")) if colorize and q else None
        spark = ""
        if spark_data and s.key in spark_data:
            spark = charts.sparkline(spark_data[s.key])

        values = {
            "col_symbol": lambda: Text(s.name, style=style),
            "col_price": lambda: cell(
                q, lambda x: x.get("price"), lambda v: _fmt_num(v, s.decimals), style
            ),
            "col_chg_pct": lambda: cell(
                q, lambda x: x.get("change_pct"), lambda v: _fmt_num(v, 2, sign=True) + "%", style
            ),
            "col_high": lambda: cell(
                q, lambda x: x.get("high"), lambda v: _fmt_num(v, s.decimals), style
            ),
            "col_low": lambda: cell(
                q, lambda x: x.get("low"), lambda v: _fmt_num(v, s.decimals), style
            ),
            "col_vol": lambda: cell(q, lambda x: x.get("volume"), _fmt_compact, style),
            "col_oi": lambda: cell(q, lambda x: x.get("open_interest"), _fmt_compact, style),
            "col_avg": lambda: cell(
                q, lambda x: x.get("avg_price"), lambda v: _fmt_num(v, s.decimals), style
            ),
            "col_spark": lambda: Text(spark, style="bright_black" if spark else None),
        }
        table.add_row(*[values[key]() for key, _, _ in columns])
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


# ── 图表 ────────────────────────────────────────────────


def _build_chart(bars, period, tr, width=60, max_bars=180, live_price=None):
    """图表区块：分时价格柱 + 成交量柱。

    只画最近 max_bars 根：新浪每周期返回 1023 根，画全部会把当前走势压成
    一条几乎水平的线，丢掉分时形态。但取太少（比如一根一列）时相邻列
    高度差过大、锯齿明显，取 3 倍列数左右、每列聚合取均值，走势才平滑。
    休市间隔处留空并标注，避免把隔夜停盘画成"价格横盘"。

    新浪只返回**已收盘**的 K 线，正在形成的那根不在其中，曲线末端最多滞后
    一个周期。给出 live_price 时把它作为末根接上，让曲线跟得上行情表。
    """
    if not bars:
        return Text("")
    recent = list(bars[-max_bars:])
    if live_price is not None:
        last = recent[-1] if recent else {}
        # 与末根收盘价相同就不追加，避免同一点重画
        if last.get("c") != live_price:
            recent.append({"d": last.get("d"), "c": live_price, "v": 0.0})
    # bar_gaps 的索引 i 表示 bars[i] 与 bars[i+1] 之间断开；断口画在
    # 缺口后的第一根（i+1），别遮住缺口前最后一根有效数据
    breaks = {i + 1 for i, _ in data.bar_gaps(recent)}
    chart = charts.render_chart(recent, width=width, breaks=breaks, gap_marker=tr("gap_marker"))
    head = Text()
    head.append(tr("chart_title", period=period), style="bold cyan")
    head.append("  ")
    head.append(tr("chart_legend"), style="bright_black")
    head.append("\n")
    return Group(head, chart)


# ── 状态栏 ──────────────────────────────────────────────


def _build_status(
    quotes,
    offline,
    ts,
    tr,
    colorize=True,
    chart_on=True,
    period=5,
    interval=3,
    closed=False,
    boss_mode=False,
):
    """底部状态行：刷新时间、图表状态、休市标记。"""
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
    text.append(f"{tr('chart_period')}: {period}m", style="bright_black")
    text.append("  ")
    text.append(tr("chart_on") if chart_on else tr("chart_off"), style="bright_black")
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
    chart_on = display.get("show_chart", True)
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
                    chart_on=chart_on,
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
                if key == "c":  # 图表显示/隐藏
                    chart_on = not chart_on
                if key == "t":  # 切换 K 线周期
                    period = 5 if period == 60 else period + 5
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
                        chart_on,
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
                        chart_on=chart_on,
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
    chart_on=True,
    show_help=True,
    interval=3,
    width=None,
    closed=False,
    boss_mode=False,
):
    """组装整屏视图。"""
    # 迷你走势：覆盖最近约一个交易日的 K 线，太短看不出日内形态。
    # 5 分钟线一天约 100 根（含夜盘），取 100 根；其他周期按比例放宽。
    spark_data = None
    if bars:
        span = max(24, min(len(bars), round(480 / max(period, 1))))
        spark_data = {"shfe_au": [b["c"] for b in bars[-span:] if b.get("c") is not None]}
    parts = [_build_quote_table(quotes, order, tr, colorize, spark_data, width, period)]
    parts.append(_build_premium(quotes, tr, colorize))
    if chart_on and bars:
        main_quote = quotes.get("nf_AU0") if quotes else None
        live = main_quote.get("price") if main_quote else None
        # 图表宽度跟随终端：窄屏时不画到屏幕外，宽屏时铺满
        chart_width = max(20, min(width or 60, 100))
        parts.append(_build_chart(bars, period, tr, width=chart_width, live_price=live))
    parts.append(
        _build_status(
            quotes,
            offline,
            ts,
            tr,
            colorize,
            chart_on,
            period,
            interval,
            closed,
            boss_mode,
        )
    )
    if show_help:
        parts.append(_build_help(tr))
    return Group(*parts)
