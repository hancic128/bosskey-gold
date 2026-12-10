"""标的注册表 — 后续扩展只需在此增删条目。

每个 Symbol 描述一个可盯盘的行情标的，以及它在新浪接口里的符号与所属
板块。新浪对不同品种使用不同的字段布局（见 data.py 的分派表），所以每个
标的必须带上 `format` 供解析器选择正确的布局。

`group` 用于界面分区：沪金期货 / 国际金 / 汇率 / 现货 / ETF / 联动观察。
"""

from dataclasses import dataclass

# 板块标识 -> 界面显示顺序
GROUPS = ("futures", "spot", "intl", "fx", "etf", "linked")

# 新浪快照接口的品种前缀，决定字段布局
FMT_FUTURES = "nf"  # 44 字段：国内期货，含持仓量与五档
FMT_SGE = "gds"  # 14 字段：上金所现货
FMT_INTL = "hf"  # 14 字段：国际期货/现货（伦敦金、纽约银油）
FMT_FX = "fx"  # 18 字段：外汇
FMT_ETF = "s"  # 6 字段：场内基金简版


@dataclass(frozen=True)
class Symbol:
    """一个可盯盘的标的。

    key: 内部稳定标识（配置与图表索引用）
    sina: 新浪请求符号（不带前缀分隔形式）
    name: 显示名
    format: 字段布局，见本模块的 FMT_* 常量
    group: 所属板块
    decimals: 价格显示小数位
    enabled: 是否默认启用；False 表示已登记但默认不显示
    """

    key: str
    sina: str
    name: str
    format: str
    group: str
    decimals: int
    enabled: bool = True


# ── 标的清单 ──────────────────────────────────────────────
# enabled=True 的集合构成首屏「黄金闭环」：沪金主力 → 上金所现货 →
# 国际金 → 汇率 → 黄金 ETF，另加沪银作为金银比参照。

SYMBOLS = (
    # 沪金期货：AU0 是新浪的连续合约，实测其快照与日 K 序列均与当前主力
    # 合约（AU2702）逐字段一致，故直接用它即可获得主力视图与连续历史，
    # 无需自行维护换月映射。
    Symbol("shfe_au", "nf_AU0", "SHFE Gold", FMT_FUTURES, "futures", 2),
    Symbol("shfe_ag", "nf_AG0", "SHFE Silver", FMT_FUTURES, "linked", 0),
    # 上金所现货：国内黄金的实物基准
    Symbol("sge_au9999", "gds_AU9999", "SGE Au99.99", FMT_SGE, "spot", 2),
    # 国际金：伦敦现货金
    Symbol("xauusd", "hf_XAU", "London Gold", FMT_INTL, "intl", 2),
    # 美元兑人民币：内外价差的换算因子
    Symbol("usdcny", "fx_susdcny", "USD/CNY", FMT_FX, "fx", 4),
    # 场内黄金 ETF：境内资金对金价的另一种表达
    Symbol("etf_518880", "s_sh518880", "Gold ETF 518880", FMT_ETF, "etf", 3),
)

BY_KEY = {s.key: s for s in SYMBOLS}
BY_SINA = {s.sina: s for s in SYMBOLS}


def enabled_symbols():
    """返回默认启用的标的（保持注册顺序）。"""
    return [s for s in SYMBOLS if s.enabled]


def resolve(key):
    """按 key 取标的；未知 key 返回 None。"""
    return BY_KEY.get(key)


def all_sina_codes():
    """返回全部标的的新浪符号，供 CLI 一次性拉取。"""
    return [s.sina for s in SYMBOLS]
