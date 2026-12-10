# bosskey-gold 项目记忆

## 数据层
- 新浪 K 线接口只支持 `period` in {5,15,30,60}（FewMin）；填 10/20 会拿到空响应。
- `fetch_kline(..., kind="Daily")` 可拿 4600+ 根日线（2008 至今），日线档够用。
- `app.py` 用 `period == 0` 作为「日线档」哨兵值（Trend 30d），不是真实周期。

## 渲染
- 走势列宽度 = 终端宽度 − 其余列自然宽，夹在 [22, 80]；窄屏整列隐藏。
- 采样密度（喂多少根 K 线）用 `width - 95` 粗估，故意估小：列多于数据是重复
  填充，数据多于列才会截断。
- `sparkline` 每列取段内最大值；用均值会抹平尖峰。

## 验证习惯
- 用 pty 实测按键循环：`t` 走 5m→15m→30m→60m→30d→5m。
- 渲染验证用 `Console(width=N, record=True)` + `export_text()`。不要试图读 Rich
  的 `row.cells`——Row 不暴露 cells，只能看到 `end_section`/`style`。
