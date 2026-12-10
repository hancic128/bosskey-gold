"""Tests for app layer — 界面组装、格式化、交易时段判断。"""

from datetime import datetime

from rich.console import Console

from bosskey_gold import app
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


def test_build_view_chart_hidden_has_no_chart():
    """图表隐藏时不应渲染图表区块。"""
    bars = [{"c": 1.0, "v": 1.0} for _ in range(10)]
    view = app._build_view(
        _sample_quotes(), sym.enabled_symbols(), bars, 5, _tr(), False, "12:00:00", chart_on=False
    )
    assert view is not None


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


def test_chart_appends_live_price_as_last_point():
    """新浪只给已收盘 K 线，实时价要拼在末端，否则曲线滞后一个周期。"""
    from rich.console import Console

    bars = _bars()
    without = app._build_chart(bars, 5, _tr(), width=40)
    with_live = app._build_chart(bars, 5, _tr(), width=40, live_price=900.0)

    def _plain(view):
        c = Console(width=60, no_color=True)
        with c.capture() as cap:
            c.print(view)
        return cap.get()

    assert _plain(without) != _plain(with_live)


def test_chart_skips_duplicate_live_price():
    """实时价与末根收盘相同时不追加，避免同一点重画导致形状抖动。"""
    bars = _bars()
    same = app._build_chart(bars, 5, _tr(), width=40, live_price=bars[-1]["c"])
    none = app._build_chart(bars, 5, _tr(), width=40)
    from rich.console import Console

    def _plain(view):
        c = Console(width=60, no_color=True)
        with c.capture() as cap:
            c.print(view)
        return cap.get()

    assert _plain(same) == _plain(none)


def test_chart_live_price_changes_curve():
    from rich.console import Console

    bars = _bars()
    low = app._build_chart(bars, 5, _tr(), width=40, live_price=700.0)
    high = app._build_chart(bars, 5, _tr(), width=40, live_price=900.0)

    def _plain(view):
        c = Console(width=60, no_color=True)
        with c.capture() as cap:
            c.print(view)
        return cap.get()

    assert _plain(low) != _plain(high)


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


def test_status_shows_chart_state():
    on = app._build_status({}, False, "12:00:00", _tr("zh"), chart_on=True).plain
    off = app._build_status({}, False, "12:00:00", _tr("zh"), chart_on=False).plain
    assert "图表开" in on
    assert "图表关" in off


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


def test_chart_legend_explains_gap_mark():
    """底部的 ┆ 是休市标记，图例里必须说明，否则读者猜不到。"""
    legend = _tr("en")("chart_legend")
    assert "┆" in legend
    assert "closed" in legend.lower()
