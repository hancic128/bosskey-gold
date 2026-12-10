# bosskey-gold 项目记忆

## 数据层
- 新浪 K 线接口只支持 `period` in {5,15,30,60}（FewMin）；填 10/20 会拿到空响应。
- `fetch_kline(..., kind="Daily")` 可拿 4600+ 根日线（2008 至今），日线档够用。
- `app.py` 用 `period == 0` 作为「日线档」哨兵值（Trend 30d），不是真实周期。

### 各品种 K 线源（均已实测）
| 前缀 | 接口 | 注意 |
|---|---|---|
| `nf_` | InnerFuturesNewService getFewMinLine / getDailyKLine | 正常 |
| `s_` | CN_MarketDataService.getKLineData | ETF，scale 用分钟数 |
| `fx_` | getMinKline / **getDayKLine** | 日线是竖线分隔串，非 JSON |
| `hf_` | GlobalFuturesDailyKLine / **getGlobalFuturesMinLine** | 分钟线**只有 1 分钟粒度** |

- `hf_`（伦敦金）的分钟接口忽略周期，任何 period 都返回同一份 1 分钟序列。
  必须本地聚合（`data._aggregate`），否则 15m/60m 档画的其实是 1 分钟数据。
  已实测：聚合后 5/15/30/60 分钟相邻 bar 间隔分别为 5/15/30/60。
- `fx_` 日线此前用 60 分钟线顶替，导致 30d 档实际只有 2 天；已改走 getDayKLine
  （8074 根，1994 至今），解析在 `data._parse_fx_daily`。
- **`gds_`（上金所现货）没有可用的历史 K 线接口**。已实测 6 个候选端点：
  `getMinKline` 返回 `ticktime is null`，`GlobalFuturesDailyKLine`
  (AU9999 / gds_AU9999 / 带前缀) 与 `CN_MarketDataService.getKLineData` 全部
  返回 `null`，`getGlobalFuturesMinLine` 返回空数组 `minLine_1d: []`。
  实时报价（`hq.sinajs.cn`）有完整字段但只有当前快照。
  → Trend 列恒为 `--`，需要换数据源才能补齐。

## 渲染
- 走势列宽度 = 终端宽度 − 其余列自然宽，夹在 [22, 80]；窄屏整列隐藏。
- 采样密度（喂多少根 K 线）用 `width - 95` 粗估，故意估小：列多于数据是重复
  填充，数据多于列才会截断。
- `sparkline` 每列取段内最大值；用均值会抹平尖峰。
- 喂进去的点数不影响列宽：`sparkline` 内部 `_resample` 到恰好 `width` 字符。
  所以「60m 只有 8 根却显示 80 字符」不是 bug，是重采样后的结果。

## 走势跨度语义（已定）
- 分钟档：按列宽铺满（`cols*3` 根），「60m」= 每根 60 分钟，跨多少天随窗口变。
- 日线档：固定 30 个交易日，与 「30d」标签严格对应，不随窗口漂移。
- 曾误把分钟档也限制成「一个交易日」，导致宽屏列半空，已回退。

## 验证习惯
- 用 pty 实测按键循环：`t` 走 5m→15m→30m→60m→30d→5m。
- 渲染验证用 `Console(width=N, record=True)` + `export_text()`。不要试图读 Rich
  的 `row.cells`——Row 不暴露 cells，只能看到 `end_section`/`style`。
- 判断两个标的走势是否串了，要比较数值序列（`spark.closes`），不要比渲染字符：
  黄金各标的归一化后形状本就相似，肉眼易误判。

## bosskey-gold 走势性能（实测）
- 瓶颈不是带宽，是 TLS 建连：每请求新建 Session 时各平台冷连接 1.4-2.6s；
  同 Session 复用后稳定 0.20-0.21s。ETF(518880) 平台最慢（冷 2.6s，热仍 2.5-4s，本身响应慢）。
- 进程级持久 requests.Session 是最大单项收益；剩余成本靠并发摊平。
- SparkLoader 已改为「每标的一个线程 + 每回来一个就 _commit 上屏」。
  PTY 首屏出走势从 7-21s 降到 1.95s（含进程启动）；裸 loader 首格 0.80s / 全齐 2.18s，热后 0.2s。
- 坑：_commit 里不能清 _loading。它语义是「这一轮还没取完」，由 _load 收尾；
  第一个标的回来就清会让状态行提前宣布完成，而其余格子还挂占位。
- 坑：无 K 线源的标的（SGE Au99.99）必须用 SparkLoader(eligible=...) 排除，
  否则永远留在 pending，格子永久显示 …（比空白更像卡死）。判定用 data.has_kline_source()。
- 测试 _wait 必须等「有数据且 not loading」，不能只看 has(period)——并发下数据逐个到达。

## 发布到 GitHub（2026-12）
- 真实托管账号是 **hancic128**（= Hancic）。原 pyproject/README 写的
  `Angryshark128` 不存在（API 404），已修正为 hancic128。
- 目标仓库 `hancic128/bosskey-gold` 尚未创建。
- 推送阻塞点在 token 的 scope，不在代码：
  - classic `ghp_`（repo, write:packages）推含 `.github/workflows/` 的提交会被拒：
    "refusing to allow a Personal Access Token to create or update workflow ...
    without `workflow` scope"。需补 `workflow` scope。
  - fine-grained `github_pat_` 对该仓库返回 403 "Write access to repository not granted"，
    需在 token 设置里显式授予该仓库 Contents: Read and write。
  - 删除仓库另需 `delete_repo` scope。
- 验证手法：建一个私有临时库试推，比反复猜 scope 快。推完记得 `git remote remove`，
  不要把带 token 的 URL 留在 .git/config。

## PyPI 发布（已完成 0.1.0）
- 包名 `bosskey-gold`，入口命令 `bosskey-gold`（与 bosskey-stock 的 `bosskey` 并存不冲突）。
- 发布走 Trusted Publishing，无 PyPI token：publish.yml 由 release published 触发，
  environment 名固定为 `pypi`，必须与 PyPI 上登记的 pending publisher 逐字符一致
  （stock 用的是 `release`，gold 有意改成 `pypi`）。
- 首次发布前必须在 https://pypi.org/manage/account/publishing/ 登记：
  project=bosskey-gold, owner=hancic128, repo=bosskey-gold,
  workflow=publish.yml, environment=pypi。之后无需再登记。
- PyPI 版本号永久不可复用；0.1.0 已占用，后续必须升版本。
- README 改动（含徽章）只有重新发版才会反映到 PyPI 页面。
- 本地打包验证链路：python -m build → twine check → 干净 venv 装 wheel → 跑 list。
