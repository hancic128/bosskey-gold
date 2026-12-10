"""走势数据：多标的覆盖、采样口径与后台加载器。"""

import threading
import time

import pytest

from bosskey_gold import data, spark
from bosskey_gold import symbols as sym
from bosskey_gold.symbols import Symbol

# ── bar_span / closes ───────────────────────────────────


def test_daily_span_is_exactly_30_trading_days():
    """30d 标签必须对应 30 个交易日，且不受窗口宽度影响。"""
    assert spark.bar_span(0, 500) == 30
    assert spark.bar_span(0, 500, width=300) == 30
    assert spark.bar_span(0, 12) == 12


def test_daily_span_never_exceeds_available():
    assert spark.bar_span(0, 5) == 5


def test_minute_span_fills_trend_column():
    """分钟档按列宽铺满，一列压 3 根。"""
    assert spark.bar_span(5, 5000, width=200) == (200 - 95) * 3
    # 宽度 100 只剩 5 列，命中 12 列下限
    assert spark.bar_span(5, 5000, width=100) == 12 * 3


def test_wider_terminal_shows_more_bars():
    assert spark.bar_span(60, 5000, width=200) > spark.bar_span(60, 5000, width=100)


def test_narrow_terminal_has_minimum_width():
    """极窄终端也不能算出零列。"""
    assert spark.bar_span(5, 5000, width=40) == 12 * 3


def test_minute_span_never_exceeds_available():
    assert spark.bar_span(5, 10, width=200) == 10
    assert spark.bar_span(60, 3, width=200) == 3


def test_closes_skips_none():
    bars = [{"c": None}, {"c": 2.0}, {"c": 3.0}]
    assert spark.closes(bars, 3) == [2.0, 3.0]


def test_closes_empty_on_no_bars():
    assert spark.closes(None, 10) == []
    assert spark.closes([], 10) == []


# ── 加载器：后台取数、周期切换、失败不清空 ─────────────


def _sym(key="a", sina="nf_A"):
    return Symbol(key=key, sina=sina, name="A", format="nf", group="futures", decimals=2)


def _bars(n=40):
    return [{"c": float(100 + i)} for i in range(n)]


def _wait(loader, period, timeout=2.0):
    """等这一轮全部取完（并发下数据是逐个到达的）。"""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        _, loading, _ = loader.snapshot()
        if loader.has(period) and not loading:
            return True
        time.sleep(0.01)
    return False


def test_loader_fills_all_symbols():
    calls = []

    def fetch(symbol, period):
        calls.append((symbol.key, period))
        return _bars()

    symbols = [_sym("a"), _sym("b", "nf_B")]
    loader = spark.SparkLoader(symbols, fetch, period=5).start()
    assert _wait(loader, 5)
    got, loading, _ = loader.snapshot()
    assert set(got) == {"a", "b"}
    assert loading is False
    assert all(len(v) > 1 for v in got.values())


def test_fast_symbol_shows_before_slow_one_finishes():
    """先回来的标的不该被最慢的拖住——这是加载器并发化的全部意义。"""
    release = threading.Event()

    def fetch(symbol, period):
        if symbol.key == "slow":
            release.wait(5)
        return _bars()

    symbols = [_sym("fast"), _sym("slow", "nf_SLOW")]
    loader = spark.SparkLoader(symbols, fetch, period=5).start()

    # 慢的那个还堵着，fast 应该已经能画出来了
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        got, loading, pending = loader.snapshot()
        if "fast" in got:
            break
        time.sleep(0.01)
    got, loading, pending = loader.snapshot()
    assert "fast" in got, "先回来的标的应该已经显示"
    assert "slow" not in got
    assert pending == {"slow"}, "未返回的标的应标为待取"
    assert loading is True, "还有标的未取完时仍算加载中"

    release.set()
    assert _wait(loader, 5)
    got, loading, pending = loader.snapshot()
    assert set(got) == {"fast", "slow"}
    assert not pending
    assert loading is False


def test_loader_keeps_previous_data_when_fetch_fails():
    """一次网络抖动不该把整列走势清空。"""
    ok = {"value": True}

    def fetch(symbol, period):
        return _bars() if ok["value"] else None

    loader = spark.SparkLoader([_sym()], fetch, period=5).start()
    assert _wait(loader, 5)
    ok["value"] = False
    # 触发重拉：换周期再换回来，且让缓存过期
    loader._times.clear()
    time.sleep(0.3)
    got, _, _ = loader.snapshot()
    assert "a" in got


def test_loader_survives_exception_in_one_symbol():
    def fetch(symbol, period):
        if symbol.key == "bad":
            raise RuntimeError("boom")
        return _bars()

    symbols = [_sym("bad"), _sym("good", "nf_G")]
    loader = spark.SparkLoader(symbols, fetch, period=5).start()
    assert _wait(loader, 5)
    got, _, _ = loader.snapshot()
    assert set(got) == {"good"}


def test_loader_switch_period_fetches_new_and_keeps_old():
    seen = []

    def fetch(symbol, period):
        seen.append(period)
        return _bars()

    loader = spark.SparkLoader([_sym()], fetch, period=5).start()
    assert _wait(loader, 5)
    loader.request(15)
    assert _wait(loader, 15)
    assert loader.has(5) and loader.has(15)
    assert 15 in seen


def test_single_symbol_failure_keeps_its_old_series():
    """按标的合并：一个标的这轮失败，不该把它那一列抹掉。"""
    alive = {"value": True}

    def fetch(symbol, period):
        if symbol.key == "b" and not alive["value"]:
            return None
        return _bars()

    symbols = [_sym("a"), _sym("b", "nf_B")]
    loader = spark.SparkLoader(symbols, fetch, period=5).start()
    assert _wait(loader, 5)
    before, _, _ = loader.snapshot()
    assert set(before) == {"a", "b"}

    alive["value"] = False
    with loader._lock:
        loader._times.clear()  # 让缓存失效，逼出下一轮抓取
    # 等新一轮跑完（轮询而非固定 sleep：并发下时序不固定）
    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        with loader._lock:
            if loader._times.get(5):
                break
        time.sleep(0.02)
    after, _, _ = loader.snapshot()
    assert set(after) == {"a", "b"}, "b 的旧数据应被保留"


def test_width_changes_slice_locally_without_refetch():
    """调宽窗口只截取已存数据，不该再打一次网络请求。"""
    calls = []

    def fetch(symbol, period):
        calls.append(period)
        return _bars(500)

    loader = spark.SparkLoader([_sym()], fetch, period=5).start()
    assert _wait(loader, 5)
    n0 = len(calls)
    narrow, _, _ = loader.snapshot(width=100)
    wide, _, _ = loader.snapshot(width=200)
    assert len(wide["a"]) > len(narrow["a"])
    assert len(calls) == n0, "改窗口宽度不该触发重新抓取"


# ── 数据层分派 ──────────────────────────────────────────


def test_all_sina_prefixes_have_a_kline_source_or_are_known_missing():
    """注册表要显式覆盖每个标的的前缀，漏配会让该标的永远没有走势。"""
    for s in sym.SYMBOLS:
        prefix = s.sina.split("_", 1)[0]
        if prefix == "gds":
            # 新浪不提供上金所历史 K 线，走显式 None 而不是漏配
            assert prefix not in data.KLINE_SOURCES
        else:
            assert prefix in data.KLINE_SOURCES, f"{s.key} 缺 K 线数据源"


def test_unknown_prefix_returns_none_without_network():
    assert data.fetch_kline("zz_WHATEVER") is None


def test_sge_returns_none_without_network():
    """上金所没有 K 线接口，必须快速返回 None 而不是去请求一个不存在的地址。"""
    assert data.fetch_kline("gds_AU9999") is None


def test_futures_url_uses_period_suffix():
    """jsonp 的 var 名不带周期后缀时新浪返回空，这个后缀不能丢。"""
    url = data._futures_kline_url("nf_AU0", 15, "FewMin")
    assert "AU0_15" in url and "type=15" in url


def test_etf_daily_uses_240_scale():
    url = data._etf_kline_url("s_sh518880", 5, "Daily")
    assert "scale=240" in url


def test_fx_daily_uses_day_endpoint():
    """日线曾用 60 分钟线顶替，30 日档实际只有 2 天，要真的走日线方法。"""
    url = data._fx_kline_url("fx_susdcny", 5, "Daily")
    assert "getDayKLine" in url and "scale=" not in url


def test_fx_minute_uses_min_endpoint():
    url = data._fx_kline_url("fx_susdcny", 15, "FewMin")
    assert "getMinKline" in url and "scale=15" in url


def test_parse_fx_daily_string():
    raw = "2026-12-09,6.6750,6.6726,6.6779,6.6751,|2026-12-10,6.6716,6.6705,6.6750,6.6711"
    bars = data._parse_fx_daily(raw)
    assert len(bars) == 2
    assert bars[-1] == {
        "d": "2026-12-10",
        "o": 6.6716,
        "h": 6.6705,
        "l": 6.675,
        "c": 6.6711,
        "v": 0.0,
    }


def test_parse_fx_daily_drops_malformed_rows():
    raw = "garbage,|2026-12-10,1,2,0.5,1.5"
    bars = data._parse_fx_daily(raw)
    assert len(bars) == 1 and bars[0]["c"] == 1.5


def test_intl_daily_and_minute_use_different_methods():
    assert "DailyKLine" in data._intl_kline_url("hf_XAU", 5, "Daily")
    assert "MinLine" in data._intl_kline_url("hf_XAU", 5, "FewMin")


# ── 解析：各接口字段名不同，统一成同一结构 ─────────────


def test_parse_etf_fields():
    text = (
        'var _e=([{"day":"2026-12-10","open":"7.1","high":"7.2","low":"7.0",'
        '"close":"7.15","volume":"100"}]);'
    )
    bars = data._parse_kline(text)
    assert bars[0]["c"] == 7.15 and bars[0]["d"] == "2026-12-10" and bars[0]["v"] == 100.0


def test_parse_intl_daily_fields():
    text = (
        'var _i=([{"date":"2026-12-10","open":"3800","high":"3810","low":"3790",'
        '"close":"3805","volume":"0","position":"0"}]);'
    )
    bars = data._parse_kline(text)
    assert bars[0]["c"] == 3805.0 and bars[0]["d"] == "2026-12-10"


def test_parse_intl_minute_inherits_date():
    """首条带日期，后续只有 HH:MM——日期要从前一条继承，否则时间轴断裂。"""
    text = (
        'var _i=({"minLine_1d":[["2026-12-10","3832.5","LIFFE","","07:00",'
        '"3825.0","0","0","3830.3","2026-12-10 07:00:00"],'
        '["07:01","3827.9","0","0","3828.2","2026-12-10 07:01:00"]]});'
    )
    bars = data._parse_kline(text)
    assert len(bars) == 2
    assert bars[0]["d"] == "2026-12-10 07:00:00"
    assert bars[1]["d"] == "2026-12-10 07:01:00"
    assert bars[1]["c"] == 3828.2


def test_parse_jsonp_null_returns_none():
    assert data._parse_kline("var _s=(null);") is None


def test_parse_garbage_returns_none():
    assert data._parse_kline("<html>nope</html>") is None


# ── 1 分钟 → N 分钟聚合 ────────────────────────────────


def _min_bar(t, o, hi, lo, c, v=1.0):
    return {"d": f"2026-12-10 {t}:00", "o": o, "h": hi, "l": lo, "c": c, "v": v}


def test_aggregate_ohlc_into_buckets():
    bars = [
        _min_bar("07:00", 10, 12, 9, 11),
        _min_bar("07:07", 11, 15, 8, 14),
        _min_bar("07:14", 14, 16, 13, 13),
        _min_bar("07:15", 13, 14, 12, 12),
    ]
    out = data._aggregate(bars, 15)
    assert len(out) == 2
    first = out[0]
    assert first["o"] == 10 and first["h"] == 16 and first["l"] == 8 and first["c"] == 13
    assert first["v"] == 3.0


def test_aggregate_aligns_to_bucket_boundaries():
    """60 分钟线必须落在整点，不能是"从第一根起每 60 根"。"""
    bars = [
        _min_bar("07:00", 1, 1, 1, 1),
        _min_bar("07:59", 2, 2, 2, 2),
        _min_bar("08:00", 3, 3, 3, 3),
    ]
    out = data._aggregate(bars, 60)
    assert len(out) == 2
    assert out[0]["c"] == 2 and out[1]["c"] == 3


def test_aggregate_does_not_merge_across_days():
    a = {"d": "2026-12-09 23:59:00", "o": 1, "h": 1, "l": 1, "c": 1, "v": 1}
    b = {"d": "2026-12-10 00:00:00", "o": 2, "h": 2, "l": 2, "c": 2, "v": 1}
    assert len(data._aggregate([a, b], 60)) == 2


def test_aggregate_noop_for_one_minute():
    bars = [_min_bar("07:00", 1, 1, 1, 1)]
    assert data._aggregate(bars, 1) is bars


# ── 缓存 ────────────────────────────────────────────────


@pytest.fixture
def clean_cache():
    data._KLINE_CACHE.clear()
    yield
    data._KLINE_CACHE.clear()


def test_cache_serves_second_call_without_refetch(clean_cache, monkeypatch):
    calls = []

    def fake(sina_code, period=5, kind="FewMin", timeout=8):
        calls.append(sina_code)
        return _bars()

    monkeypatch.setattr(data, "fetch_kline", fake)
    data.fetch_kline_cached("nf_AU0", period=5, ttl=60)
    data.fetch_kline_cached("nf_AU0", period=5, ttl=60)
    assert len(calls) == 1


def test_cache_falls_back_on_failure(clean_cache, monkeypatch):
    state = {"ok": True}

    def fake(sina_code, period=5, kind="FewMin", timeout=8):
        return _bars() if state["ok"] else None

    monkeypatch.setattr(data, "fetch_kline", fake)
    first = data.fetch_kline_cached("nf_AU0", period=5, ttl=0)
    state["ok"] = False
    second = data.fetch_kline_cached("nf_AU0", period=5, ttl=0)
    assert second is first


def test_cache_separates_periods(clean_cache, monkeypatch):
    calls = []

    def fake(sina_code, period=5, kind="FewMin", timeout=8):
        calls.append(period)
        return _bars()

    monkeypatch.setattr(data, "fetch_kline", fake)
    data.fetch_kline_cached("nf_AU0", period=5, ttl=60)
    data.fetch_kline_cached("nf_AU0", period=15, ttl=60)
    assert calls == [5, 15]
