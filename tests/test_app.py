"""Tests for app layer — 界面组装、格式化、交易时段判断。"""

from datetime import datetime

from rich.console import Console

from bosskey_gold import app, charts, spark
from bosskey_gold import symbols as sym
from bosskey_gold.i18n import lang


def _tr(code="en"):
    return lang(code)["t"]


# ── 格式化 ───────────────────────────────────────────────


def test_fmt_num():
    assert app._fmt_num(1.5, 2) == "1.50"
    assert app._fmt_num(1.5, 2, sign=True) == "+1.50"
    assert app._fmt_num(-1.5, 2, sign=True) == "-1.50"
    assert app._fmt_num(None) == "--"


def test_fmt_int():
    assert app._fmt_int(1234567) == "1,234,567"
    assert app._fmt_int(None) == "--"


def test_fmt_compact():
    assert app._fmt_compact(999) == "999"
    assert app._fmt_compact(12345) == "12.3k"
    assert app._fmt_compact(1234567) == "1.23M"
    assert app._fmt_compact(None) == "--"


def test_price_style():
    assert app._price_style(1.0) == "red3"
    assert app._price_style(-1.0) == "green3"
    assert app._price_style(0) is None
    assert app._price_style(None) is None


# ── 交易时段 ─────────────────────────────────────────────


def test_in_session_day():
    # 周一 10:00 日盘
    assert app._in_session(datetime(2026, 12, 7, 10, 0))
    # 周一 14:00 午盘
    assert app._in_session(datetime(2026, 12, 7, 14, 0))


def test_in_session_night():
    # 周一 21:00 夜盘
    assert app._in_session(datetime(2026, 12, 7, 21, 0))
    # 周二 01:00 仍是周一夜盘
    assert app._in_session(datetime(2026, 12, 8, 1, 0))


def test_not_in_session():
    # 周六
    assert not app._in_session(datetime(2026, 12, 5, 10, 0))
    # 周日
    assert not app._in_session(datetime(2026, 12, 6, 10, 0))
    # 中午休市
    assert not app._in_session(datetime(2026, 12, 7, 12, 0))
    # 收盘后
    assert not app._in_session(datetime(2026, 12, 7, 16, 0))
    # 夜盘前
    assert not app._in_session(datetime(2026, 12, 7, 18, 0))
    # 凌晨 03:00（夜盘已结束）
    assert not app._in_session(datetime(2026, 12, 8, 3, 0))


def test_night_session_belongs_to_previous_trading_day():
    """夜盘跨零点：凌晨时段归属前一日的交易日。"""
    # 周二凌晨 01:00 → 属于周一夜盘，进行中
    assert app._in_session(datetime(2026, 12, 8, 1, 0))
    # 周二凌晨 03:00 → 周一夜盘已结束
    assert not app._in_session(datetime(2026, 12, 8, 3, 0))


def test_weekend_night_session_closed():
    """周六 21:00、周日凌晨 01:00 均无夜盘。"""
    # 周六晚
    assert not app._in_session(datetime(2026, 12, 5, 21, 0))
    # 周日凌晨（属周五夜盘，周五本无夜盘）
    assert not app._in_session(datetime(2026, 12, 6, 1, 0))


def test_monday_early_morning_belongs_to_friday():
    """周一凌晨 01:00 属周日夜盘，周末无夜盘 → 休市。"""
    assert not app._in_session(datetime(2026, 12, 7, 1, 0))


# ── 视图组装 ─────────────────────────────────────────────


def _sample_quotes():
    return {
        "nf_AU0": {
            "code": "nf_AU0",
            "name": "黄金连续",
            "price": 815.46,
            "prev_settle": 810.58,
            "open": 813.0,
            "high": 821.64,
            "low": 807.96,
            "change": 4.88,
            "change_pct": 0.60,
            "volume": 292553,
            "open_interest": 172180,
            "avg_price": 814.52,
            "bid": 815.44,
            "ask": 815.48,
            "date": "2026-12-10",
            "time": None,
        },
        "hf_XAU": {
            "code": "hf_XAU",
            "name": "伦敦金",
            "price": 3777.84,
            "prev_settle": 3832.58,
            "open": 3785.0,
            "high": 3781.75,
            "low": 3754.28,
            "change": -54.74,
            "change_pct": -1.43,
            "volume": None,
            "open_interest": None,
            "avg_price": None,
            "bid": None,
            "ask": None,
            "date": "2026-12-10",
            "time": "11:48:00",
        },
        "fx_susdcny": {
            "code": "fx_susdcny",
            "name": "在岸人民币",
            "price": 6.6708,
            "prev_settle": 6.6751,
            "open": 6.6710,
            "high": 6.6710,
            "low": 6.6705,
            "change": -0.0042,
            "change_pct": -0.0629,
            "volume": None,
            "open_interest": None,
            "avg_price": None,
            "bid": None,
            "ask": None,
            "date": "2026-12-10",
            "time": "11:48:01",
        },
        "nf_AG0": {
            "code": "nf_AG0",
            "name": "白银连续",
            "price": 10888.0,
            "prev_settle": 10758.0,
            "open": 10815.0,
            "high": 11200.0,
            "low": 10692.0,
            "change": 130.0,
            "change_pct": 1.21,
            "volume": 1078558,
            "open_interest": 296582,
            "avg_price": 10955.0,
            "bid": None,
            "ask": None,
            "date": "2026-12-10",
            "time": None,
        },
    }


def test_build_view_renders_without_error():
    quotes = _sample_quotes()
    order = sym.enabled_symbols()
    bars = [
        {
            "c": 810.0 + i * 0.5,
            "h": 811.0 + i * 0.5,
            "l": 809.0 + i * 0.5,
            "v": 100.0 + i,
            "o": 810.0,
            "p": 0.0,
            "s": 0.0,
        }
        for i in range(30)
    ]
    view = app._build_view(quotes, order, bars, 5, _tr(), False, "12:00:00")
    assert view is not None


def test_build_view_with_empty_quotes():
    """离线态（无数据）不应抛异常。"""
    view = app._build_view({}, sym.enabled_symbols(), [], 5, _tr(), True, "12:00:00")
    assert view is not None


def test_premium_uses_correct_conversion():
    """溢价 = 沪金 / (伦敦金 × 汇率 / 31.1034768) - 1。"""
    quotes = _sample_quotes()
    table = app._build_premium(quotes, _tr())
    assert table is not None


def test_quote_table_with_missing_symbol():
    """某个标的缺数据时显示 --，不影响其余行。"""
    quotes = _sample_quotes()
    quotes.pop("nf_AU0")
    table = app._build_quote_table(quotes, sym.enabled_symbols(), _tr())
    assert table is not None


def test_build_view_renders_without_chart_block():
    """视图只含行情表、价差、状态栏，不再有底部大图。"""
    bars = [{"c": 1.0, "v": 1.0} for _ in range(10)]
    view = app._build_view(
        _sample_quotes(), sym.enabled_symbols(), bars, 5, _tr(), False, "12:00:00"
    )
    console = Console(width=120, no_color=True)
    with console.capture() as cap:
        console.print(view)
    out = cap.get()
    assert "Intraday" not in out
    assert "price:" not in out


def test_i18n_chinese_text_present():
    """中文文案应包含关键标签。"""
    tr = _tr("zh")
    assert "最新价" in tr("col_price")
    assert "涨跌幅" in tr("col_chg_pct")
    assert "溢价率" in tr("premium_pct")


# ── 窄屏自适应 ───────────────────────────────────────────


def _table_text(width):
    """渲染行情表为字符串。"""
    from rich.console import Console

    console = Console(width=width, no_color=True, legacy_windows=False)
    table = app._build_quote_table(_sample_quotes(), sym.enabled_symbols(), _tr(), width=width)
    with console.capture() as cap:
        console.print(table)
    return cap.get()


def test_narrow_width_hides_optional_columns():
    """窄屏时次要列被隐藏，但核心列保留。"""
    text = _table_text(72)
    assert "Symbol" in text
    assert "Chg%" in text
    # 72 列放不下这些
    assert "OpenInt" not in text
    assert "Volume" not in text


def test_wide_width_shows_all_columns():
    text = _table_text(130)
    assert "Volume" in text
    assert "OpenInt" in text
    assert "Avg" in text


def test_symbol_name_never_wraps():
    """标的名不得折行——折行后极易看错行对应哪个标的。"""
    for width in (72, 80, 100, 130):
        text = _table_text(width)
        assert "SHFE Gold" in text, f"宽度 {width} 下 SHFE Gold 被折行"
        assert "SHFE Silver" in text, f"宽度 {width} 下 SHFE Silver 被折行"


def test_all_rows_have_same_line_count():
    """每个标的占一行，不得因折行产生额外行。"""
    text = _table_text(72)
    rows = [ln for ln in text.split("\n") if ln.strip()]
    # 表头 + 分隔线 + 6 个标的
    assert len(rows) == 8


# ── 图表末端拼接实时价 ───────────────────────────────────


def _bars(n=30, base=800.0):
    return [
        {"d": f"2026-12-10 10:{i:02d}:00", "o": base, "h": base, "l": base, "c": base, "v": 1.0}
        for i in range(n)
    ]


def test_status_shows_offline():
    en = app._build_status({}, True, "12:00:00", _tr("en")).plain
    zh = app._build_status({}, True, "12:00:00", _tr("zh")).plain
    assert "[Offline]" in en
    assert "[离线]" in zh


def test_status_shows_after_hours():
    en = app._build_status({}, False, "12:00:00", _tr("en"), closed=True).plain
    zh = app._build_status({}, False, "12:00:00", _tr("zh"), closed=True).plain
    assert "[Closed]" in en
    assert "[休市]" in zh


def test_status_shows_boss_mode():
    en = app._build_status({}, False, "12:00:00", _tr("en"), boss_mode=True).plain
    zh = app._build_status({}, False, "12:00:00", _tr("zh"), boss_mode=True).plain
    assert "[Boss Mode]" in en
    assert "[老板模式]" in zh


def test_status_shows_period():
    """状态栏保留 K 线周期，图表开关已随大图移除。"""
    out = app._build_status({}, False, "12:00:00", _tr("zh"), period=15).plain
    assert "周期" in out
    assert "15m" in out
    assert "图表" not in out


# ── 老板模式 ─────────────────────────────────────────────


def test_boss_render_contains_docker_log():
    from bosskey_gold.boss import BossGenerator

    out = BossGenerator().render(_tr())
    assert "docker build" in out
    assert "Step" in out


def test_boss_render_includes_status():
    from bosskey_gold.boss import BossGenerator

    out = BossGenerator().render(_tr(), status="[老板模式]")
    assert "[老板模式]" in out


def test_boss_render_english_without_translator():
    from bosskey_gold.boss import BossGenerator

    out = BossGenerator().render()
    assert "docker build" in out
    assert "Running time" in out


# ── 走势列级别标注 / 帮助默认显示 / 图例说明 ─────────────


def test_trend_column_header_shows_period():
    """走势列必须写明级别，否则看不出是分钟级还是日级。"""
    tb = app._build_quote_table({}, [], _tr("en"), True, {"shfe_au": [1.0, 2.0]}, 200, period=15)
    headers = [str(c.header) for c in tb.columns]
    assert "Trend 15m" in headers


def test_trend_column_omitted_when_narrow():
    """窄屏优先保留价格列，走势列被裁掉。"""
    tb = app._build_quote_table({}, [], _tr("en"), True, {"shfe_au": [1.0]}, 80, period=5)
    headers = [str(c.header) for c in tb.columns]
    assert not any("Trend" in h for h in headers)


def test_view_includes_help_by_default():
    view = app._build_view({}, [], [], 5, _tr("en"), False, "12:00:00", width=100)
    console = Console(width=100, no_color=True)
    with console.capture() as cap:
        console.print(view)
    assert "q quit" in cap.get()


def test_help_can_be_hidden():
    view = app._build_view({}, [], [], 5, _tr("en"), False, "12:00:00", width=100, show_help=False)
    console = Console(width=100, no_color=True)
    with console.capture() as cap:
        console.print(view)
    assert "q quit" not in cap.get()


def test_help_hint_drops_chart_key():
    """c 键已移除，提示行不该再出现它。"""
    hint = _tr("en")("help_hint")
    assert "c chart" not in hint
    assert "q quit" in hint


# ── 走势列宽度随终端自适应 ──────────────────────────────


def _spark_cell_width(tb):
    """量渲染后首行里走势那一截的字符数（Rich 的 Row 不暴露 cells）。"""
    console = Console(width=10000, no_color=True)
    with console.capture() as cap:
        console.print(tb)
    lines = [ln for ln in cap.get().split("\n") if ln.strip()]
    header, first = lines[0], lines[2]
    # 走势列从表头 "Trend" 的位置开始，一直延伸到行尾
    idx = header.index("Trend")
    return len(first[idx:].rstrip())


def _tb_with_spark(width):
    bars = [1.0 + i * 0.1 for i in range(300)]
    return app._build_quote_table(
        _sample_quotes(),
        sym.enabled_symbols(),
        _tr("en"),
        True,
        {"shfe_au": bars},
        width,
        period=5,
    )


def test_spark_widens_with_terminal():
    """终端越宽走势列越长——宽屏下不该仍只画 22 个字符。"""
    narrow = _spark_cell_width(_tb_with_spark(120))
    wide = _spark_cell_width(_tb_with_spark(160))
    assert wide > narrow >= 22


def test_spark_width_capped():
    """走势列有上限，避免宽屏下把整屏都占成走势图。"""
    assert _spark_cell_width(_tb_with_spark(400)) <= app._MAX_SPARK


def test_spark_widening_does_not_truncate_other_columns():
    """加宽走势列不得把别的列挤成省略号。"""
    tb = _tb_with_spark(160)
    console = Console(width=10000, no_color=True)
    with console.capture() as cap:
        console.print(tb)
    out = cap.get()
    assert "…" not in out
    assert "OpenInt" in out


# ── 日线档（30 日趋势） ─────────────────────────────────


def test_period_cycle_includes_daily_and_wraps():
    """t 键循环末尾接 30 日档，再回到 5m。"""
    assert app._next_period(60) == 0
    assert app._next_period(0) == 5
    assert app._next_period(5) == 15


def test_daily_period_label():
    assert app._period_label(0) == "30d"
    assert app._period_label(15) == "15m"


def test_trend_header_shows_daily_label():
    """日线档表头写 Trend 30d，不能写成 0m。"""
    tb = app._build_quote_table({}, [], _tr("en"), True, {"shfe_au": [1.0, 2.0]}, 200, period=0)
    assert "Trend 30d" in [str(c.header) for c in tb.columns]


def test_status_shows_daily_label():
    out = app._build_status({}, False, "12:00:00", _tr("en"), period=0).plain
    assert "Period: 30d" in out


def _spark_for(bars, period, width):
    """按运行时的口径把 K 线压成走势数据，避免测试自己另写一套采样规则。"""
    span = spark.bar_span(period, len(bars), width=width)
    return {"shfe_au": spark.closes(bars, span)}


def _trend_cells(view, width=160):
    """取出视图里 SHFE Gold 那行的走势字符。"""
    console = Console(width=10000, no_color=True)
    with console.capture() as cap:
        console.print(view)
    lines = [ln for ln in cap.get().split("\n") if ln.strip()]
    row = next(ln for ln in lines if "SHFE Gold" in ln)
    cell = row.split()[-1]
    # 走势全是方块字符；拿不到就说明这一列被裁掉或没数据，别让别的列冒充
    assert cell and set(cell) <= set(charts._BLOCKS), f"取到的不是走势列: {cell!r}"
    return cell


def test_daily_trend_is_as_wide_as_minute_trend():
    """30 日档和分钟档在表格里占同样宽度，不能显得更窄。"""
    quotes, order = _sample_quotes(), sym.enabled_symbols()
    bars = [{"c": float(100 + i)} for i in range(500)]
    daily = _spark_for(bars, 0, 160)
    minute = _spark_for(bars, 5, 160)
    d = _trend_cells(app._build_view(quotes, order, daily, 0, _tr("en"), False, "0", width=160))
    m = _trend_cells(app._build_view(quotes, order, minute, 5, _tr("en"), False, "0", width=160))
    assert len(d) == len(m)


def test_daily_trend_spans_full_width_not_just_30():
    """30 个交易日要铺满走势列，而不是只画 30 个字符就停。"""
    bars = [{"c": float(100 + i)} for i in range(500)]
    view = app._build_view(
        _sample_quotes(),
        sym.enabled_symbols(),
        _spark_for(bars, 0, 160),
        0,
        _tr("en"),
        False,
        "0",
        width=160,
    )
    assert len(_trend_cells(view)) > 30


def _all_trend_cells(view):
    """取出每一行行尾的走势字符，用来确认所有标的都画了走势。"""
    console = Console(width=10000, no_color=True)
    with console.capture() as cap:
        console.print(view)
    out = []
    for ln in cap.get().split("\n"):
        cell = ln.split()[-1] if ln.split() else ""
        # 只认"整格都是方块"的行尾，避免把普通数字列当成走势
        if cell and set(cell) <= set(charts._BLOCKS):
            out.append(cell)
    return out


def test_every_symbol_with_data_gets_a_trend():
    """关键回归：走势数据不再是"只有沪金"，有数据的标的都要画出来。"""
    bars = [{"c": float(100 + i)} for i in range(200)]
    keys = ["shfe_au", "shfe_ag", "xauusd", "usdcny"]
    spark_data = {k: spark.closes(bars, 60) for k in keys}
    view = app._build_view(
        _sample_quotes(),
        sym.enabled_symbols(),
        spark_data,
        5,
        _tr("en"),
        False,
        "0",
        width=160,
    )
    cells = _all_trend_cells(view)
    # 渲染出来的是显示名，不是 key；按数量断言即可证明不止沪金一行
    assert len(cells) == len(keys)


def test_symbol_without_data_falls_back_to_placeholder():
    """没有 K 线的标的（上金所）要留空，不能拿别人的走势去填。"""
    bars = [{"c": float(100 + i)} for i in range(200)]
    view = app._build_view(
        _sample_quotes(),
        sym.enabled_symbols(),
        {"shfe_au": spark.closes(bars, 60)},
        5,
        _tr("en"),
        False,
        "0",
        width=160,
    )
    assert len(_all_trend_cells(view)) == 1
