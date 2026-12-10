# bosskey-gold

终端黄金盯盘工具。按一下 `b` 键，金价变成 Docker 编译日志。

```
$ docker build -t gold-pipeline:latest .
Step 3/17 : RUN pip install --no-cache-dir intl-spread==5.0.5
Step 4/17 : COPY shfe-au /app/data
Step 5/17 : WORKDIR /app
```

## 它是什么

一个跑在终端里的黄金行情看板：沪金主力、上金所现货、伦敦金、汇率、黄金 ETF
同屏显示，带内外价差计算和分时图表。

按 `b` 立刻切成一份黄金数据管线的构建日志——同事瞄一眼只当你在跑 CI。

## 边界

- **不交易、不推荐**。纯行情展示，没有下单、没有荐股、没有收益预测。
- **不联网存储**。只读取公开行情接口，不上传任何数据，不写数据库。
- **本地运行**。所有状态在内存里，关掉就没了。
- **轻量**。运行依赖只有 `rich` / `tomlkit` / `requests`，无 pandas / numpy / textual。

## 安装

```bash
git clone https://github.com/<your-name>/bosskey-gold
cd bosskey-gold
pip install -e .
```

需要 Python 3.10+。

## 使用

```bash
bosskey-gold            # 直接启动
bosskey-gold run        # 同上
bosskey-gold list       # 列出全部可用标的
bosskey-gold on shfe_au # 启用标的（写入配置）
bosskey-gold off shfe_au
bosskey-gold --lang zh  # 中文界面
```

首次运行会在 `~/.bosskey-gold.toml` 生成默认配置，可参考
[`bosskey-gold.example.toml`](bosskey-gold.example.toml) 调整。

### 快捷键

| 键 | 作用 |
|---|---|
| `b` | 进入 / 退出老板模式 |
| `c` | 显示 / 隐藏图表 |
| `t` | 切换 K 线周期（5 → 15 → 30 → 60） |
| `r` | 立即刷新 |
| `l` | 中 / 英文切换（仅本次会话） |
| `h` | 显示 / 隐藏快捷键提示 |
| `q` | 退出 |

老板模式下的日志始终是英文——翻译会破坏伪装效果。

## 界面

```
 Symbol            Last      Chg%     High      Low       Volume   OpenInt   Avg      Trend
────────────────────────────────────────────────────────────────────────────────────────────
 SHFE Gold         815.46    +0.60%   821.64    807.96    292.6k   172.2k    814.52   ▆▇█▆▅▁▂▂▂▂▂▂▄…
 SHFE Silver       10888     +1.21%   11200     10692     1.08M    296.6k    10955
 SGE Au99.99       811.45    +0.06%   818.00    806.00    228.5k   1.0k      --
 London Gold       3785.40   -1.23%   3785.75   3754.28   --       --        --
 USD/CNY           6.6710    -0.06%   6.6710    6.6705    --       --        --
 Gold ETF 518880   7.721     +0.86%   --        --        3.85M    --        --
      Domestic vs International
 London Gold                 3785.40
 USD/CNY                     6.6710
 Converted CNY/g             811.88
 Spread CNY/g                +3.58
 Premium                     +0.44%
 Gold/Silver Ratio           74.90
 estimated (async sources)
Intraday 5m  price: braille curve · volume: solid bars

                            ⢀        ⢀⢰⣀⣀⡀⢠⡀ ⣤⣤⣤⣠⣤⣄⣀ ⡀⣠⠾⠦⠤⢧⡤
                            ⡎⠎⠻⠶⠦⡄ ⢀⣤⠋⠉⠋⠙⠙⠋⠉⠑⠃  ⠁  ⠘⠛⠉⠁   ⠈⠁
  ⢀   ⣤⣀⡀      ⢀      ⡀   ⢀⡀⡇    ⢳ ⡏⠈
⢠⡾⠚⢶⣄⣤⡇⠉⠛⣇⡦⣤⣤⣀⣠⡜⠶⡀    ⡟⠳⠶⠶⠏⠙⠁    ⠈⠚⠇
⡸   ⠈    ⠈⠁ ⠈⠿⠁  ⠙⠙⠷⢾⠛
                                      █
                                   █  █
                            █      █  █

Last update: 12:00:00  Refresh: 3s  Period: 5m  Chart on
q quit · r refresh · c chart · t period · b boss mode · l language · h help
```

### 关于图表

价格曲线用**盲文点阵**（U+2800 区块）绘制，成交量用**实心方块**柱。
两种视觉语言——不依赖颜色，单色终端、字体缺失色块的终端上都能区分。

多曲线/多序列的区分靠**形状 + 粗细**，不是只靠颜色。

#### 休市断点

上期所黄金的交易时段是分段的（日盘 09:00–11:30 / 13:30–15:00，夜盘
21:00–次日 02:30），相邻 K 线之间会出现上百分钟的空档。如果直接连线，
隔夜停盘会被画成一条"价格平稳"的横线——这不是行情，是数据缺口。

所以曲线在休市处**断开**，底部用 `┆` 标出断点位置，图例里写明共几处：

```
Intraday 5m  price: braille curve · volume: solid bars  2 session gap(s)
                          ⠑⡄
   ⣀⡠⠤⠤⣀⡀                  ⠘⡄ ⢀             ⢀      ⢀⢀⣀
⠉⠊⠉     ⠈⠊⠉⠊⠉⠒⠒⠊⠉⠉⠉⠒⠢⣀⣀⣀⡠⠄  ⠑⡤⠃⠑⢄           ⡎⠑⠤⠔⠤⠔⠒⠁  ⠑⢄⠔⠤⠤⡀
                                ⠈⡆      ⡠⠊⠉⠙               ⠣
                                 ⢣⠤⠔⠤⠤⠔⠤⠃
                          █
                          █  █
                          ██ ██  █ █
                          ┆                         ┆
```

x 轴保持等距而不是按真实时长分配——否则一段 7 小时的隔夜停盘会把实际
走势压成几个字符宽。要看的是形态，不是时间标尺。

#### 末端跟随实时价

新浪的分钟 K 线只返回**已收盘**的 bar，正在形成的那根不在其中，所以曲线
天然会落后一个周期。程序会把行情快照里的实时价作为末点接上，让曲线末端
跟得上表格里的价格。

### 窄屏

终端太窄时，表格会从右往左依次隐藏次要列（迷你走势 → 均价 → 持仓量 →
成交量），保证「标的名 + 最新价 + 涨跌幅」始终可见。标的名不会折行。

## 数据源

全部来自新浪财经公开接口，无需 token：

| 用途 | 接口 |
|---|---|
| 实时快照 | `hq.sinajs.cn/list=...`（需 Referer，GBK 解码） |
| 分钟 K 线 | `InnerFuturesNewService.getFewMinLine` |
| 日 K 线 | `InnerFuturesNewService.getDailyKLine` |

腾讯 `qt.gtimg.cn` 可作为备用源预留。

## 开发

```bash
pip install -e ".[dev]"
ruff format bosskey_gold/ tests/
ruff check bosskey_gold/ tests/
pytest
```

## License

MIT
