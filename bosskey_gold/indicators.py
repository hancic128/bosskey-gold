"""指标计算：均线、ATR、振幅、持仓量变化、内外价差。

所有函数只吃纯数据（list[dict]），不碰网络与终端，便于单测。
"""

from .data import OZ_TO_GRAM


def sma(values, window):
    """简单移动均线；不足 window 根返回 None（不用不足窗口的平均值凑数）。"""
    if window <= 0 or len(values) < window:
        return None
    return sum(values[-window:]) / window


def true_range(high, low, prev_close):
    """单根真实波幅：max(高-低, |高-昨收|, |低-昨收|)。"""
    if high is None or low is None:
        return None
    if prev_close is None:
        return high - low
    return max(high - low, abs(high - prev_close), abs(low - prev_close))


def atr(bars, window=14):
    """平均真实波幅（ATR）。bars 需按时间升序且含 h/l/c。"""
    if len(bars) < window + 1:
        return None
    trs = []
    for i in range(1, len(bars)):
        tr = true_range(bars[i]["h"], bars[i]["l"], bars[i - 1]["c"])
        if tr is None:
            continue
        trs.append(tr)
    if len(trs) < window:
        return None
    return sum(trs[-window:]) / window


def amplitude(high, low, prev_settle):
    """日内振幅（%），以昨结算为基数。"""
    if high is None or low is None or not prev_settle:
        return None
    return round((high - low) / prev_settle * 100, 2)


def oi_change(open_interest, prev_open_interest):
    """持仓量变化量与变化率（%）。

    期货里「增仓上涨」与「减仓上涨」含义相反，是比价格本身更有信息量的
    信号，因此单独成项。
    """
    if open_interest is None or prev_open_interest is None:
        return None, None
    delta = open_interest - prev_open_interest
    pct = round(delta / prev_open_interest * 100, 2) if prev_open_interest else None
    return delta, pct


def domestic_price(xau_usd, usdcny):
    """国际金折算成人民币每克。

    XAU 为美元/盎司，USDCNY 为人民币/美元，金衡盎司 1 盎司 = 31.1034768 克。
    """
    if xau_usd is None or usdcny is None:
        return None
    return xau_usd * usdcny / OZ_TO_GRAM


def premium(shfe_price, xau_usd, usdcny):
    """内外价差：国内金相对国际金折算价的溢价。

    返回 (溢价率%, 价差元/克, 折算价元/克)。

    注意：XAU、USDCNY、沪金三个数据源的时间戳不同步（国际盘与国内盘
    交易时段错位），因此溢价是**估算值**，界面须标注，不可当作套利空间。
    """
    converted = domestic_price(xau_usd, usdcny)
    if converted is None or shfe_price is None or not converted:
        return None
    diff = shfe_price - converted
    return round(diff / converted * 100, 2), round(diff, 2), round(converted, 2)


def gold_silver_ratio(shfe_au, shfe_ag):
    """金银比：沪金（元/克）÷ 沪银（元/千克）。

    两者单位不同，沪银以元/千克计价，故需 ×1000 折算到元/克再相除。
    """
    if shfe_au is None or shfe_ag is None or not shfe_ag:
        return None
    return round(shfe_au / (shfe_ag / 1000.0), 2)


def price_series(bars, field="c"):
    """从 K 线提取价格序列。"""
    return [b[field] for b in bars if b.get(field) is not None]


def volume_series(bars):
    """从 K 线提取成交量序列。"""
    return [b.get("v") or 0.0 for b in bars]
