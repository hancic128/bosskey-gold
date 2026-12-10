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
import threading
import time

import requests

SINA_URL = "https://hq.sinajs.cn/list={}"
HEADERS = {"Referer": "https://finance.sina.com.cn"}

# 复用同一条 TLS 连接。新浪每次请求都要重新握手，实测行情快照从 0.48s 降到
# 0.15s、单只 K 线从 1.4s 降到 0.2s——而这个工具是 3 秒一轮轮询，重建连接的
# 开销比取数据本身还大。Session 挂在进程级，进程退出自然释放。
_SESSION = None
_SESSION_LOCK = threading.Lock()


def _session():
    global _SESSION
    with _SESSION_LOCK:
        if _SESSION is None:
            s = requests.Session()
            s.headers.update(HEADERS)
            # 连接池按标的数上限放宽，避免并发时反复建连
            adapter = requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16)
            s.mount("https://", adapter)
            _SESSION = s
        return _SESSION


# K 线接口：jsonp 包裹 JSON。分钟线用 getFewMinLine + type 参数，
# 日线用 getDailyKLine。注意 symbol 不带快照接口的品种前缀（nf_ / hf_ 等），
# 且 jsonp 的 var 名必须带周期后缀，否则新浪返回空。
KLINE_URL = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_{var}=/"
    "InnerFuturesNewService.{method}?symbol={symbol}{extra}"
)

# 场内基金 K 线：scale 是分钟数（240 = 一个交易日），datalen 为返回根数上限。
ETF_KLINE_URL = (
    "https://quotes.sina.cn/cn/api/jsonp_v2.php/var%20_e=/"
    "CN_MarketDataService.getKLineData?symbol={symbol}&scale={scale}&ma=no&datalen={datalen}"
)

# 外汇 K 线：分钟级用 getMinKline；日线是另一支方法，返回
# "日期,开,高,低,收,|日期,..." 的竖线分隔串（1994 年至今，无成交量）。
FX_KLINE_URL = (
    "https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%20_f=/"
    "NewForexService.getMinKline?symbol={symbol}&scale={scale}&datalen={datalen}"
)
FX_DAILY_URL = (
    "https://vip.stock.finance.sina.com.cn/forex/api/jsonp.php/var%20_f_day=/"
    "NewForexService.getDayKLine?symbol={symbol}"
)

# 国际期货/现货：日线与分钟线是两个不同的方法。
INTL_DAILY_URL = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_i=/"
    "GlobalFuturesService.getGlobalFuturesDailyKLine?symbol={symbol}"
)
INTL_MIN_URL = (
    "https://stock2.finance.sina.com.cn/futures/api/jsonp.php/var%20_i=/"
    "GlobalFuturesService.getGlobalFuturesMinLine?symbol={symbol}&type=1"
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
        resp = _session().get(SINA_URL.format(",".join(codes)), timeout=timeout)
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
    """拉取 K 线，返回 [{d, o, h, l, c, v, p, s}, ...]，时间升序。拿不到返回 None。

    各品种走不同的接口，按符号前缀分派（见下方 KLINE_SOURCES）。统一成同一
    种 bar 结构，调用方不必关心原始字段名。

    period 仅对 kind="FewMin" 有效（5/15/30/60 分钟）；kind="Daily" 时忽略。
    上金所现货（gds_）没有历史 K 线接口，恒返回 None。
    """
    source = KLINE_SOURCES.get(_prefix(sina_code))
    if source is None:
        return None
    text = _get_kline_text(source(sina_code, period, kind), timeout)
    if text is None:
        return None
    bars = _parse_kline(text)
    if bars and _prefix(sina_code) in _ONE_MINUTE_ONLY and kind == "FewMin" and period > 1:
        # 这些接口只有 1 分钟线，周期得自己合；否则 15m 档画的是 1 分钟数据
        bars = _aggregate(bars, period)
    return bars


def fetch_kline_cached(sina_code, period=5, kind="FewMin", ttl=None):
    """带缓存的 fetch_kline。

    新浪偶发返回空响应，而一次刷新要给每个标的各发一个请求，失败率会叠加。
    缓存有两个作用：一是扛住偶发失败（失败时退回上一份数据），二是把每轮
    刷新的请求量摊薄——日线一天才变一次，没必要跟着 3 秒的行情轮询重拉。
    """
    key = (sina_code, 5 if kind == "FewMin" else 0, period if kind == "FewMin" else 0)
    now = time.monotonic()
    with _KLINE_LOCK:
        hit = _KLINE_CACHE.get(key)
        if hit and ttl is not None and now - hit[0] < ttl:
            return hit[1]
    bars = fetch_kline(sina_code, period=period, kind=kind)
    with _KLINE_LOCK:
        if bars:
            _KLINE_CACHE[key] = (now, bars)
            return bars
        # 失败时退回旧数据，哪怕过期——比整列走势消失好
        return _KLINE_CACHE[key][1] if key in _KLINE_CACHE else None


# (bar 类型, 分钟周期) → (取到的时间, bars)。日线用 period=0 占位。
_KLINE_CACHE = {}
_KLINE_LOCK = threading.Lock()


def has_kline_source(sina_code):
    """该标的有历史 K 线可拉吗。上金所现货没有，走势列只能留空。"""
    return _prefix(sina_code) in KLINE_SOURCES


def _prefix(sina_code):
    """取符号前缀：nf_AU0 → nf。"""
    return sina_code.split("_", 1)[0] if "_" in sina_code else ""


def _symbol(sina_code):
    """去掉品种前缀：nf_AU0 → AU0。"""
    return sina_code.split("_", 1)[1] if "_" in sina_code else sina_code


def _get_kline_text(url, timeout):
    try:
        return _session().get(url, timeout=timeout).text
    except requests.RequestException:
        return None


def _jsonp_value(text):
    """从 jsonp 响应里抠出 JSON 值（数组或对象）。"""
    m = re.search(r"=\((.*)\);", text, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return None


def _futures_kline_url(sina_code, period, kind):
    symbol = _symbol(sina_code)
    if kind == "FewMin":
        return KLINE_URL.format(
            var=f"{symbol}_{period}",
            method="getFewMinLine",
            symbol=symbol,
            extra=f"&type={period}",
        )
    return KLINE_URL.format(var=symbol, method="getDailyKLine", symbol=symbol, extra="")


def _etf_kline_url(sina_code, period, kind):
    """场内基金：scale=240 即日线（一个交易日 240 分钟）。"""
    scale = 240 if kind != "FewMin" else period
    # datalen 给足，日线也要能覆盖 30 个交易日以上
    return ETF_KLINE_URL.format(symbol=_symbol(sina_code), scale=scale, datalen=1023)


def _fx_kline_url(sina_code, period, kind):
    """外汇：日线走 getDayKLine，分钟线走 getMinKline。"""
    if kind != "FewMin":
        return FX_DAILY_URL.format(symbol=sina_code)
    return FX_KLINE_URL.format(symbol=sina_code, scale=period, datalen=1023)


def _intl_kline_url(sina_code, period, kind):
    """国际期货：日线是独立方法，分钟线只有一个交易日的 1 分钟数据。"""
    if kind != "FewMin":
        return INTL_DAILY_URL.format(symbol=_symbol(sina_code))
    return INTL_MIN_URL.format(symbol=_symbol(sina_code))


# 符号前缀 → 取 URL 的函数。gds_ 刻意缺席：新浪不提供上金所历史 K 线。
KLINE_SOURCES = {
    "nf": _futures_kline_url,
    "s": _etf_kline_url,
    "fx": _fx_kline_url,
    "hf": _intl_kline_url,
}

# 只提供 1 分钟序列的接口：周期切换时得本地聚合，否则 15m/60m 画的是同一份
# 1 分钟数据，标签和实际分辨率对不上。
_ONE_MINUTE_ONLY = frozenset({"hf"})


def _aggregate(bars, period):
    """把 1 分钟 bar 合成 period 分钟 bar，按时间桶对齐。

    时间戳是 "YYYY-MM-DD HH:MM:SS"，直接按字符串切掉分钟位即可得到桶边界：
    15 分钟桶取 :00/:15/:30/:45，60 分钟桶取整点。跨日时日期前缀不同，天然
    不会合到一起。
    """
    if period <= 1 or not bars:
        return bars
    out = []
    bucket = None
    for bar in bars:
        d = bar.get("d") or ""
        stamp = d[:16]  # "2026-12-10 07:15"
        if len(stamp) < 16:
            continue
        try:
            minute = int(stamp[14:16])
        except ValueError:
            continue
        key = f"{stamp[:13]}{(minute // period) * period:02d}"
        if key != bucket:
            bucket = key
            out.append(
                {
                    "d": bar["d"],
                    "o": bar.get("o"),
                    "h": bar.get("h"),
                    "l": bar.get("l"),
                    "c": bar.get("c"),
                    "v": bar.get("v") or 0.0,
                }
            )
            continue
        cur = out[-1]
        for f, fn in (("h", max), ("l", min), ("c", lambda a, b: b)):
            if bar.get(f) is not None:
                cur[f] = bar[f] if cur.get(f) is None else fn(cur[f], bar[f])
        if bar.get("v"):
            cur["v"] = (cur.get("v") or 0.0) + bar["v"]
    return out


def _parse_kline(text):
    """把各接口的原始响应解析成统一的 bar 列表。

    nf_ 用 d/o/h/l/c/v/p/s；ETF 用 day/open/high/low/close/volume；外汇用
    d/o/h/l/c 且无成交量；国际日线用 date/open/high/low/close/volume/position。
    国际分钟线是 {"minLine_1d": [[...], ...]} 这种带壳对象，需要单独展开。
    """
    rows = _jsonp_value(text)
    if rows is None:
        return None
    if isinstance(rows, str):
        # 外汇日线是 "日期,开,高,低,收,|..." 的竖线串，不是 JSON
        return _parse_fx_daily(rows)
    if isinstance(rows, dict):
        rows = _intl_minute_rows(rows)
        if rows is None:
            return None

    out = []
    for r in rows:
        bar = _normalize_bar(r)
        if bar is not None:
            out.append(bar)
    return out


def _parse_fx_daily(raw):
    """外汇日线：``日期,开,高,低,收,|日期,...``。

    ``_jsonp_value`` 会把这段当普通字符串取出；这里按竖线切成记录，字段顺序
    固定为 日期,开,高,低,收，没有成交量。
    """
    out = []
    for chunk in raw.split("|"):
        parts = chunk.strip().strip(",").split(",")
        if len(parts) < 5:
            continue
        try:
            o, hi, lo, c = (float(x) for x in parts[1:5])
        except ValueError:
            continue
        out.append({"d": parts[0].strip(), "o": o, "h": hi, "l": lo, "c": c, "v": 0.0})
    return out or None


def _normalize_bar(r):
    """单个原始记录 → 统一 bar；字段缺失或非数值时返回 None。"""
    if not isinstance(r, dict):
        return None

    def pick(*names):
        for n in names:
            if n in r and r[n] not in (None, ""):
                return r[n]
        return None

    try:
        close = float(pick("c", "close"))
        return {
            "d": pick("d", "day", "date"),
            "o": float(pick("o", "open")),
            "h": float(pick("h", "high")),
            "l": float(pick("l", "low")),
            "c": close,
            "v": _num(pick("v", "volume")),
            "p": _num(pick("p", "position")),
            "s": _num(pick("s")),
        }
    except (TypeError, ValueError):
        return None


def _num(v):
    try:
        return float(v) if v not in (None, "") else 0.0
    except (TypeError, ValueError):
        return 0.0


def _intl_minute_rows(payload):
    """国际期货分钟线 → 统一记录列表。

    这是唯一结构异常的数据源：首条记录带日期/交易所/时段等完整列
    （["2026-12-10", 开, "LIFFE", "", "07:00", 收, "0", "0", 均价, 时间]），
    后续每条却是 ["07:01", 开, "0", "0", 均价, 时间]——少了日期列。
    必须按首条判断布局，且把日期从前一条继承下来。
    """
    rows = payload.get("minLine_1d")
    if not rows:
        return None

    out = []
    day = None
    for r in rows:
        if not isinstance(r, list):
            continue
        try:
            stamp = str(r[9] if len(r) >= 9 and _is_date(r[0]) else r[5])
            if _is_date(r[0]):
                day = r[0]
                o, c = r[1], r[5]
            else:
                o, c = r[1], r[4]
            # 部分记录只给 "07:01"，补上首条记录的日期
            when = stamp if " " in stamp else f"{day} {stamp}"
            out.append(
                {
                    "d": when,
                    "o": float(o),
                    "h": float(o),
                    "l": float(o),
                    "c": float(c),
                    "v": 0.0,
                    "p": 0.0,
                    "s": 0.0,
                }
            )
        except (IndexError, TypeError, ValueError):
            continue
    return out


def _is_date(v):
    return bool(re.match(r"\d{4}-\d{2}-\d{2}$", str(v)))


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
