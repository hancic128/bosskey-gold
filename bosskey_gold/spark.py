"""后台走势加载。

行情刷新是 3 秒一轮，但每个标的的 K 线要单独发一次请求。放在 UI 线程里会
直接卡住按键响应，所以走势一律在独立线程里取，界面只读它已经准备好的结果，
读不到就先留空。

一轮抓取会为每个标的起一个线程并发去取，谁先回来谁先上屏。这里值得并发的
原因不是带宽，而是新浪的 TLS 握手：全新连接要 1.4~2.6 秒，复用后只要 0.2 秒。
串行时这些握手成本会一个个累加，并发则被压平成最慢的那一个。
"""

import threading
import time

# 日线一天才变一次，没必要跟着秒级轮询重拉；分钟线跟行情节奏走。
DAILY_TTL = 600.0
MINUTE_TTL = 30.0

# 每个周期最多留多少根。分钟档要能铺满很宽的终端，留 600 根（约 72KB）；
# 日线只画 30 天，不必多存。
_KEEP = {0: 30}
_KEEP_DEFAULT = 600


def bar_span(period, available, width=None, daily_days=30):
    """当前周期下走势该画多少根 K 线。

    分钟档按走势列宽铺满：一列压 3 根，这样宽终端不会显得空旷、窄终端也不会
    挤成一团。周期越长跨越的时间自然越长（60m 铺满约 27 天），这正是看盘工具
    的常规语义——「60m」说的是每根代表 60 分钟，不是「只显示今天」。

    日线档例外：固定最近 ``daily_days`` 个交易日，与「30d」标签严格对应，
    不随窗口宽度漂移。
    """
    if available <= 0:
        return 0
    if period == 0:
        return max(1, min(available, daily_days))
    # 走势列宽 ≈ 终端宽减去其余各列
    cols = max(12, (width or 100) - 95)
    return min(available, cols * 3)


def closes(bars, span):
    """取最近 span 根收盘价，丢掉空值。"""
    if not bars:
        return []
    out = []
    for b in bars[-span:] if span else []:
        c = b.get("c")
        if c is not None:
            out.append(c)
    return out


class SparkLoader:
    """按周期在后台拉取所有标的的走势。

    每轮刷新调用 ``request`` 只是登记"要这个周期的数据"，真正抓取由工作线程
    完成；``snapshot`` 永远立即返回，不阻塞渲染。同一周期连续请求会被合并，
    不会堆积请求。

    存的是每个周期最近若干根收盘价，切多少根留到 ``snapshot`` 时按窗口宽度
    再算——这样调整终端大小也能立即跟着变，不必重新请求。
    """

    def __init__(self, symbols, fetch, period=5, eligible=None):
        # eligible 用来剔除根本没有历史 K 线源的标的（上金所现货）。它们既不
        # 该被请求，也不该算进「待取」——否则会永远显示加载中。
        syms = list(symbols)
        if eligible is not None:
            syms = [s for s in syms if eligible(s)]
        self._symbols = syms
        self._fetch = fetch
        self._lock = threading.Lock()
        self._data = {}  # period → {key: [close, ...]}
        self._times = {}  # period → 上次成功加载的 monotonic 时间
        self._want = period
        self._loading = True
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self):
        self._thread.start()
        return self

    # ── 供 UI 线程调用 ────────────────────────────────────
    def request(self, period):
        """登记想要的数据。换周期后旧周期数据仍然保留，切回来能立刻显示。"""
        with self._lock:
            if period != self._want:
                self._want = period
                if period not in self._data:
                    self._loading = True

    def snapshot(self, width=None):
        """当前周期的走势数据、仍在加载的标的，以及是否有任何数据。

        返回的列表长度已经按 ``width`` 裁好，渲染侧不需要再关心采样。
        """
        with self._lock:
            period = self._want
            raw = self._data.get(period, {})
            loading = self._loading
            out = {}
            for key, series in raw.items():
                span = bar_span(period, len(series), width=width)
                out[key] = series[-span:] if span else []
            pending = {s.key for s in self._symbols} - set(raw)
            return out, loading, pending

    def has(self, period):
        with self._lock:
            return period in self._data

    # ── 工作线程 ─────────────────────────────────────────
    def _run(self):
        while True:
            with self._lock:
                period = self._want
                ttl = DAILY_TTL if period == 0 else MINUTE_TTL
                loaded_at = self._times.get(period)
                fresh = loaded_at is not None and time.monotonic() - loaded_at < ttl
            if not fresh:
                self._load(period)
            # 200ms 一次的空转几乎不占 CPU，换来换周期后能立刻开工
            time.sleep(0.2)

    def _load(self, period):
        """并发取一轮，谁先回来谁先上屏。

        串行时总耗时是各标的延迟之和，而新浪的冷连接握手本身就是 1~3 秒，
        五个标的叠加起来首屏要等好几秒。并发后总耗时取决于最慢的一个。
        """
        keep = _KEEP.get(period, _KEEP_DEFAULT)
        results = {}
        lock = threading.Lock()

        def work(sym):
            try:
                bars = self._fetch(sym, period)
            except Exception:
                # 单个标的失败不该拖垮其余标的
                bars = None
            if bars:
                with lock:
                    results[sym.key] = closes(bars, keep)
                    # 每回来一个就提交一次，其余标的继续在后台取
                    self._commit(period, dict(results))

        threads = [threading.Thread(target=work, args=(s,), daemon=True) for s in self._symbols]
        for t in threads:
            t.start()
        # 超时兜底：有标的卡住时不要让 loading 一直挂着
        deadline = time.monotonic() + 20
        for t in threads:
            t.join(max(0.0, deadline - time.monotonic()))

        with self._lock:
            if period == self._want:
                self._loading = False

    def _commit(self, period, snapshot):
        with self._lock:
            # 按标的合并：本轮失败的标的保留上一份，整列不会突然空掉
            merged = dict(self._data.get(period, {}))
            merged.update(snapshot)
            self._data[period] = merged
            self._times[period] = time.monotonic()
            # 注意：这里不能清 _loading。它表示「这一轮还没取完」，由 _load 统一
            # 收尾；若第一个标的回来就清掉，状态行会提前说加载完成，而其余格子
            # 还挂着待取占位。
