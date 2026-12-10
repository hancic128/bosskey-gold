"""多语言文案：中英双语切换（默认英文，维持伪装）。

所有用户可见文案（表头/状态栏/图表标题/CLI 输出/老板模式）统一走本模块，
`lang()` 返回 {code, t} 按当前语言取文案。
"""

# 语言显示名（用于 --list-langs / l 键切换时的状态提示）
LANG_NAMES = {"en": "English", "zh": "中文"}

# 文案表：key -> (en, zh)
_T = {
    # 板块标题
    "grp_futures": ("SHFE Futures", "上期所期货"),
    "grp_spot": ("SGE Spot", "上金所现货"),
    "grp_intl": ("International", "国际市场"),
    "grp_fx": ("FX", "外汇"),
    "grp_etf": ("ETF", "场内基金"),
    "grp_linked": ("Linked", "联动观察"),
    # 表头
    "col_symbol": ("Symbol", "标的"),
    "col_price": ("Last", "最新价"),
    "col_chg_pct": ("Chg%", "涨跌幅"),
    "col_high": ("High", "最高"),
    "col_low": ("Low", "最低"),
    "col_vol": ("Volume", "成交量"),
    "col_oi": ("OpenInt", "持仓量"),
    "col_avg": ("Avg", "均价"),
    "col_spark": ("Trend", "走势"),
    # 溢价区块
    "premium_title": ("Domestic vs International", "内外价差"),
    "premium_xau": ("London Gold", "伦敦金"),
    "premium_fx": ("USD/CNY", "美元人民币"),
    "premium_converted": ("Converted CNY/g", "折算元/克"),
    "premium_diff": ("Spread CNY/g", "价差 元/克"),
    "premium_pct": ("Premium", "溢价率"),
    "premium_note": (
        "estimated (async sources)",
        "估算值（数据源异步）",
    ),
    "gold_silver_ratio": ("Gold/Silver Ratio", "金银比"),
    # 图表
    "chart_title": ("Intraday {period}m", "分时 {period}分钟"),
    "chart_legend": (
        "price: braille curve · volume: solid bars",
        "价格：盲文曲线 · 成交量：实心柱",
    ),
    "chart_period": ("Period", "周期"),
    # 休市断点标记（图表底部的断续提示）
    "gap_marker": ("┆", "┆"),
    "chart_gaps": ("{n} session gap(s)", "{n} 处休市断开"),
    # 状态栏
    "offline": ("[Offline]", "[离线]"),
    "after_hours": ("[Closed]", "[休市]"),
    "last_update": ("Last update:", "最近刷新:"),
    "refresh": ("Refresh:", "刷新间隔:"),
    "chart_on": ("Chart on", "图表开"),
    "chart_off": ("Chart off", "图表关"),
    "boss_mode": ("[Boss Mode]", "[老板模式]"),
    # 老板模式
    "boss_running": ("Running time: {elapsed}", "运行时间: {elapsed}"),
    # 快捷键提示
    "help_hint": (
        "q quit · r refresh · c chart · t period · b boss mode · l language · h help",
        "q 退出 · r 刷新 · c 图表 · t 周期 · b 老板模式 · l 中英 · h 隐藏提示",
    ),
    # CLI
    "cli_symbols": ("Symbols:", "标的:"),
    "cli_no_symbols": ("No symbols enabled.", "未启用任何标的。"),
    "cli_enabled": ("Enabled: {codes}", "已启用: {codes}"),
    "cli_disabled": ("Disabled: {codes}", "已停用: {codes}"),
    "cli_unknown": ("Unknown symbol: {key}", "未知标的: {key}"),
    "cli_lang": ("Language: {code}", "语言: {code}"),
}


_LANGS = ("en", "zh")


def _t(entry, fmt):
    s = entry
    return s.format(**fmt) if fmt else s


def lang(lang_code="en"):
    """返回当前语言的文案取词函数 t(key, **fmt)。"""
    idx = _LANGS.index(resolve(lang_code))
    return {
        "code": _LANGS[idx],
        # 形参命名为 _key：文案占位符允许叫 {key}（tr("x", key=...)）而不与形参冲突
        "t": lambda _key, **fmt: _t(_T[_key][idx], fmt),
    }


def resolve(code):
    """配置值 → 规范化语言代码；未知值回落 en。"""
    return code if code in _LANGS else "en"
