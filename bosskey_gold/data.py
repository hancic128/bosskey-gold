"""Sina Finance 行情数据层。

新浪对不同品种使用不同的字段布局，本模块按前缀分派解析器：

- ``nf_``  国内期货（44 字段）：开[2] 高[3] 低[4] 买[6] 卖[7] 最新[8]
  昨结算[10] 买量[11] 卖量[12] 持仓量[13] 成交量[14] 均价[27]
  五档自 [30]/[36] 起交替为买价/买量，[28]/[34] 为卖价/卖量。
  期货涨跌以**昨结算**为基数（不是昨收），与股票口径不同。
- ``gds_`` 上金所现货（14 字段）：最新[0] 开盘[2] 最高[4] 最低[5]
  时间[6] 昨收[7] 昨结算[8] 成交[9] 持仓[10] 增减[11] 日期[12] 名称[13]
- ``hf_``  国际期货（14 字段）：最新[0] 昨结算[1] 开盘[2] 最高[3]
  最低[5] 时间[6] 昨收[7] 日期[12] 名称[13]
- ``fx_``  外汇（18 字段）：时间[0] 最新[1] 开盘[2] 昨收[3] 最高[5]
  最低[7] 名称[9] 涨跌幅[10] 涨跌额[11] 振幅[12]
- ``s_``   场内基金简版（6 字段）：名称[0] 最新[1] 涨跌额[2]
  涨跌幅[3] 成交量[4] 成交额[5]

字段下标均经实测标定（多次快照对比 + 用涨跌额反推昨收验证）。
"""

import json
import re

import requests

SINA_URL = "https://hq.sinajs.cn/list={}"
HEADERS = {"Referer": "https://finance.sina.com.cn"}

# K 线接口：jsonp 包裹 JSON。分钟线用 getFewMinLine + type 参数，
# 日线用 getDailyKLine。注意 symbol 不带快照接口的品种前缀（nf_ / hf_ 等），
# 且 jsonp 的 var 名必须带周期后缀，否则新浪返回空。
KLINE_URL = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_{var}=/"
    "InnerFuturesNewService.{method}?symbol={symbol}{extra}"
)

# 金衡盎司 → 克。内外价差换算用精确值，31.1 的近似会引入约 0.01% 误差。
OZ_TO_GRAM = 31.1034768


class DataError(Exception):
    """数据层错误：网络失败或响应无法解析。"""


# ── 快照解析 ──────────────────────────────────────────────


def fetch(sina_codes, timeout=5):
    """批量拉取新浪快照，返回 {sina_code: quote dict}。

    网络异常返回 None（调用方据此进入离线态），单个标的解析失败则跳过，
    不影响其余标的——一个品种缺数不该让整屏挂掉。
    """
    if not sina_codes:
        return {}

    codes = list(dict.fromkeys(sina_codes))
    try:
        resp = requests.get(SINA_URL.format(",".join(codes)), headers=HEADERS, timeout=timeout)
        resp.encoding = "gbk"
        raw = resp.text.strip()
    except requests.RequestException:
        return None

    out = {}
    for line in raw.split("\n"):
        line = line.strip()
        if not line or '="' not in line:
            continue
        code = line.split("hq_str_")[1].split("=")[0]
        fields = line.split('"')[1].split(",")
        quote = _parse(code, fields)
        if quote is not None:
            out[code] = quote
    return out


def _parse(code, fields):
    """按符号前缀分派到对应的字段布局解析器。"""
    if code.startswith("nf_"):
        return _parse_futures(code, fields)
    if code.startswith("gds_"):
        return _parse_sge(code, fields)
    if code.startswith("hf_"):
        return _parse_intl(code, fields)
    if code.startswith("fx_"):
        return _parse_fx(code, fields)
    if code.startswith("s_"):
        return _parse_etf(code, fields)
    return None


def _parse_futures(code, f):
    """国内期货（nf_）：涨跌幅以昨结算为基数，持仓量是期货独有的核心量。"""
    if len(f) < 28:
        return None
    price = _f(f[8])
    prev_settle = _f(f[10])
    high, low, open_ = _f(f[3]), _f(f[4]), _f(f[2])
    change = change_pct = None
    if price is not None and prev_settle:
        change = round(price - prev_settle, 2)
        change_pct = round(change / prev_settle * 100, 2)
    return {
        "code": code,
        "name": f[0],
        "price": price,
        "prev_settle": prev_settle,
        "open": open_,
        "high": high,
        "low": low,
        "change": change,
        "change_pct": change_pct,
        "volume": _i(f[14]),
        "open_interest": _i(f[13]),
        "avg_price": _f(f[27]),
        "bid": _f(f[6]),
        "ask": _f(f[7]),
        "date": f[17],
        "time": None,
    }


def _parse_sge(code, f):
    """上金所现货（gds_）：最新[0] 开盘[2] 最高[4] 最低[5] 时间[6] 昨收[7]
    昨结算[8] 成交量[9] 持仓量[10]，名称在 [13]。

    注意 [3] 是实时卖价而非最高价——最高/最低在 [4]/[5]。
    """
    if len(f) < 13:
        return None
    price = _f(f[0])
    prev_settle = _f(f[8])
    change = change_pct = None
    if price is not None and prev_settle:
        change = round(price - prev_settle, 2)
        change_pct = round(change / prev_settle * 100, 2)
    return {
        "code": code,
        "name": f[13] if len(f) > 13 else "SGE",
        "price": price,
        "prev_settle": prev_settle,
        "open": _f(f[2]),
        "high": _f(f[4]),
        "low": _f(f[5]),
        "change": change,
        "change_pct": change_pct,
        "volume": _i(f[9]),
        "open_interest": _i(f[10]),
        "avg_price": None,
        "bid": None,
        "ask": None,
        "date": f[12],
        "time": f[6],
    }


def _parse_intl(code, f):
    """国际期货（hf_）：最新[0] 昨结算[1] 开盘[2] 最高[3] 最低[5]
    时间[6] 昨收[7]，名称在 [13]。

    与 nf_ 布局一致，但最低价在 [5]（[4] 是昨结算参考位）。
    """
    if len(f) < 13:
        return None
    price = _f(f[0])
    prev_settle = _f(f[1])
    change = change_pct = None
    if price is not None and prev_settle:
        change = round(price - prev_settle, 2)
        change_pct = round(change / prev_settle * 100, 2)
    return {
        "code": code,
        "name": f[13] if len(f) > 13 else code,
        "price": price,
        "prev_settle": prev_settle,
        "open": _f(f[2]),
        "high": _f(f[3]),
        "low": _f(f[5]),
        "change": change,
        "change_pct": change_pct,
        "volume": None,
        "open_interest": None,
        "avg_price": None,
        "bid": None,
        "ask": None,
        "date": f[12],
        "time": f[6],
    }


def _parse_fx(code, f):
    """外汇（fx_）：最新[1] 昨收[3] 最高[5] 最低[7] 涨跌幅[10] 涨跌额[11]。

    字段下标经反推验证：用 [3]+[11] 与 [1] 互校、用 [11]/[3]*100 与 [10]
    互校，两个方向都精确吻合。涨跌幅直接采用接口值，不再自算，避免与接口
    口径产生末位偏差。
    """
    if len(f) < 13:
        return None
    price = _f(f[1])
    return {
        "code": code,
        "name": f[9] if len(f) > 9 else code,
        "price": price,
        "prev_settle": _f(f[3]),
        "open": _f(f[2]),
        "high": _f(f[5]),
        "low": _f(f[7]),
        "change": _f(f[11]),
        "change_pct": _f(f[10]),
        "volume": None,
        "open_interest": None,
        "avg_price": None,
        "bid": None,
        "ask": None,
        "date": f[17] if len(f) > 17 else None,
        "time": f[0],
    }


def _parse_etf(code, f):
    """场内基金简版（s_）：[2] 涨跌额、[3] 涨跌幅（接口已给百分比）。"""
    if len(f) < 6:
        return None
    price = _f(f[1])
    change = _f(f[2])
    change_pct = _f(f[3])
    if change is not None and price is not None and change_pct is None:
        prev = price - change
        if prev:
            change_pct = round(change / prev * 100, 2)
    return {
        "code": code,
        "name": f[0],
        "price": price,
        "prev_settle": (price - change) if (price is not None and change is not None) else None,
        "open": None,
        "high": None,
        "low": None,
        "change": change,
        "change_pct": change_pct,
        "volume": _i(f[4]),
        "open_interest": None,
        "avg_price": None,
        "bid": None,
        "ask": None,
        "date": None,
        "time": None,
    }


# ── K 线 ──────────────────────────────────────────────────


def fetch_kline(sina_code, period=5, kind="FewMin", timeout=8):
    """拉取 K 线，返回 [{d, o, h, l, c, v, p, s}, ...]，时间升序。

    sina_code 是快照符号（如 nf_AU0），K 线接口需去掉品种前缀（AU0）。
    period 仅对 kind="FewMin" 有效（5/15/30/60 分钟）；kind="Daily" 时忽略。
    新浪每日限量返回 1023 根分钟线，历史深度足够画图。
    """
    # 去掉品种前缀：nf_AU0 → AU0
    symbol = sina_code.split("_", 1)[1] if "_" in sina_code else sina_code

    if kind == "FewMin":
        method = "getFewMinLine"
        url = KLINE_URL.format(
            var=f"{symbol}_{period}", method=method, symbol=symbol, extra=f"&type={period}"
        )
    else:
        method = "getDailyKLine"
        url = KLINE_URL.format(var=symbol, method=method, symbol=symbol, extra="")

    try:
        resp = requests.get(url, headers=HEADERS, timeout=timeout)
        text = resp.text
    except requests.RequestException:
        return None

    m = re.search(r"=\((\[.*?\])\);", text, re.S)
    if not m:
        return None
    try:
        rows = json.loads(m.group(1))
    except json.JSONDecodeError:
        return None

    out = []
    for r in rows:
        try:
            out.append(
                {
                    "d": r["d"],
                    "o": float(r["o"]),
                    "h": float(r["h"]),
                    "l": float(r["l"]),
                    "c": float(r["c"]),
                    "v": float(r["v"]) if r.get("v") else 0.0,
                    "p": float(r["p"]) if r.get("p") else 0.0,
                    "s": float(r["s"]) if r.get("s") else 0.0,
                }
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


# ── 工具 ──────────────────────────────────────────────────


def _f(v):
    try:
        return float(v) if v and v.strip() else None
    except (ValueError, AttributeError):
        return None


def _i(v):
    try:
        return int(float(v)) if v and v.strip() else None
    except (ValueError, AttributeError):
        return None


# ── 交易时段间隙 ──────────────────────────────────────────
#
# 上期所黄金的交易时段被切成几段，相邻 K 线之间会出现大间隔。这些间隔是
# **交易制度造成的正常休市**，不是数据丢失，但图表必须能区分二者：
# 把休市段连成直线会让人误读成"价格平稳横盘"。
#
# 日盘 09:00-10:15 / 10:30-11:30 / 13:30-15:00，夜盘 21:00-次日 02:30。

# 超过该分钟数即视为跨越了交易时段边界
GAP_THRESHOLD_MIN = 20


def _parse_dt(s):
    """解析新浪 K 线时间戳 'YYYY-MM-DD HH:MM:SS'。"""
    from datetime import datetime

    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M:%S")
    except (TypeError, ValueError):
        return None


def bar_gaps(bars):
    """返回相邻 bar 之间的休市间隔。

    返回 [(索引, 间隔分钟数), ...]，索引 i 表示 bars[i] 与 bars[i+1] 之间断开。
    """
    gaps = []
    for i in range(len(bars) - 1):
        t0 = _parse_dt(bars[i].get("d"))
        t1 = _parse_dt(bars[i + 1].get("d"))
        if t0 is None or t1 is None:
            continue
        minutes = (t1 - t0).total_seconds() / 60
        if minutes > GAP_THRESHOLD_MIN:
            gaps.append((i, minutes))
    return gaps
