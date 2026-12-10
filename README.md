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

### 安装报 `No module named 'json'` 怎么办

极少数环境下 `pip install -e .` 会失败，输出长这样：

```
Error processing line 1 of .../__editable__.bosskey_gold-0.1.0.pth
Error in sitecustomize; set PYTHONVERBOSE for traceback:
ModuleNotFoundError: No module named 'traceback'
File ".../pyproject_hooks/_in_process/_in_process.py", line 15, in <module>
  import json
ModuleNotFoundError: No module named 'json'
```

**stdlib 没有坏。** `json` 和 `traceback` 都是标准库，正常解释器不可能缺。
真实原因是：某个 `.pth` 文件在 site 初始化阶段抛了异常，pip 的构建子进程
在 import 链还没建立好时就被打断，于是后续任何 import 都报"找不到"。
报错里点名的那个"缺失模块"，只是级联故障的第一个受害者，不是病因。

先找出元凶——列出 site-packages 里所有带可执行代码的 `.pth`：

```bash
python3.11 -c "import sysconfig,glob,os
sp=sysconfig.get_paths()['purelib']
for f in glob.glob(os.path.join(sp,'*.pth')):
    if open(f,errors='ignore').read().startswith(('import ','import\t')):
        print(f)"
```

删掉报错里点名的那一个（通常是某个包的 editable 残留，它引用的 finder
模块已经被删了），然后重装：

```bash
rm -f /usr/local/lib/python3.11/site-packages/__editable__*bosskey*.pth
rm -f /usr/local/lib/python3.11/site-packages/__editable___bosskey*.py
python3.11 -m pip install -e .
```

### 不安装直接跑

彻底绕开 `.pth` 与 editable 钩子的方式——只装依赖，从源码运行：

```bash
pip install rich tomlkit requests
python -m bosskey_gold
```

或者用普通（非 editable）安装，同样不产生 `.pth`：

```bash
pip install .          # 而不是 pip install -e .
```

代价是改代码后要重新安装。想边改边跑又要隔离，用 venv：

```bash
python3.11 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/bosskey-gold
```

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
 Symbol            Last      Chg%     High      Low       Volume   OpenInt   Avg      Trend 5m                 
───────────────────────────────────────────────────────────────────────────────────────────────────────────────
 SHFE Gold         814.50    +0.48%   821.64    807.96    336.2k   172.3k    814.42   ▆▆██▆▆▅▅▅▅▅▄▇▇▅▂▃▅▄▅▄▄▄▅ 
 SHFE Silver       10847     +0.83%   11200     10692     1.20M    290.2k    10944                             
 SGE Au99.99       811.99    +0.12%   818.00    806.00    504.6k   1         --                                
 London Gold       3771.72   -1.59%   3772.07   3754.28   --       --        --                                
 USD/CNY           6.6707    -0.06%   6.6710    6.6699    --       --        --                                
 Gold ETF 518880   7.709     +0.71%   --        --        6.87M    --        --                                
      Domestic vs International      
 London Gold                 3771.72 
 USD/CNY                     6.6707  
 Converted CNY/g             808.91  
 Spread CNY/g                +5.59   
 Premium                     +0.69%  
 Gold/Silver Ratio           75.09   
 estimated (async sources)           
Intraday 5m  price: line · volume: solid bars · ┆ market closed

                ─╯                                          
                 │                                          
──────────╯      ╭────╯           ╰─────── ─────╯        ╰──
          ╭────       ╭╯       ╰──╮             ╭────────╮  
                       │      ╰╮                            
                       ╭──────╮                             
               █                                            
               █  █                                         
               ██ ██   █ █                                  
                ┆                          ┆                

Last update: 14:45:12  Refresh: 3s  Period: 5m  Chart on
q quit · r refresh · c chart · t period · b boss mode · l language · h help
```

底部快捷键提示默认显示，按 `h` 隐藏 / 再按恢复。

### 关于图表

价格曲线用 box-drawing 字符（`─│╭╮╰╯`）连接，和 `asciichartpy` 这类成熟
终端图表库是同一套画法。三种方案都试过：

| 方案 | 问题 |
|---|---|
| 方块填充（U+2580 区） | 每列被涂实，整条线像一条粗带子，形态被糊掉 |
| 单点 `·` | 水平段就是 `······`，是一串点而不是线 |
| box-drawing | 水平段连续实线，升降段 `╭╮╰╯` 转折 + `│` 补竖线 |

终端一个字符就是一个像素，想画出**连续**的线只能用 box-drawing。
渲染前会先做一次 3 点中值滤波：密集的 1 行来回跳动会让折线退化成
`╰╯╰╯` 碎片，中值能抹掉孤立毛刺而不改变趋势。

视觉语言**不依赖颜色**——单色终端、缺色块字体的终端上同样可读：

| 元素 | 表现 |
|---|---|
| 价格 | `─│╭╮╰╯` 折线，连续实线 |
| 成交量 | 实心方块柱，与价格曲线之间留空行 |
| 休市 | 曲线断开，底部 `┆` 标出位置 |

#### 走势列标级别

表格最右的 `Trend 5m` 是主标的最近约一个交易日的迷你走势，表头直接写明
周期（切换周期键 `t` 时同步变化），避免看不出这是分钟级还是日级。
窄屏（< 120 列）时该列最先被裁掉。

#### 休市断点

上期所黄金分日盘（09:00–11:30 / 13:30–15:00）和夜盘（21:00–次日 02:30），
相邻 K 线之间有 125~395 分钟的空档。直接连线会把停盘画成一条"价格平稳"
的横线——这不是行情，是数据缺口，对盯盘是最坏的误导。

所以曲线在这些位置**断开**，底部用 `┆` 标出断在哪儿：

```
 Symbol            Last      Chg%     High      Low       Volume   OpenInt   Avg      Trend 5m                 
───────────────────────────────────────────────────────────────────────────────────────────────────────────────
 SHFE Gold         814.50    +0.48%   821.64    807.96    336.2k   172.3k    814.42   ▆▆██▆▆▅▅▅▅▅▄▇▇▅▂▃▅▄▅▄▄▄▅ 
 SHFE Silver       10847     +0.83%   11200     10692     1.20M    290.2k    10944                             
 SGE Au99.99       811.99    +0.12%   818.00    806.00    504.6k   1         --                                
 London Gold       3771.72   -1.59%   3772.07   3754.28   --       --        --                                
 USD/CNY           6.6707    -0.06%   6.6710    6.6699    --       --        --                                
 Gold ETF 518880   7.709     +0.71%   --        --        6.87M    --        --                                
      Domestic vs International      
 London Gold                 3771.72 
 USD/CNY                     6.6707  
 Converted CNY/g             808.91  
 Spread CNY/g                +5.59   
 Premium                     +0.69%  
 Gold/Silver Ratio           75.09   
 estimated (async sources)           
Intraday 5m  price: line · volume: solid bars · ┆ market closed

                ─╯                                          
                 │                                          
──────────╯      ╭────╯           ╰─────── ─────╯        ╰──
          ╭────       ╭╯       ╰──╮             ╭────────╮  
                       │      ╰╮                            
                       ╭──────╮                             
               █                                            
               █  █                                         
               ██ ██   █ █                                  
                ┆                          ┆                

Last update: 14:45:12  Refresh: 3s  Period: 5m  Chart on
q quit · r refresh · c chart · t period · b boss mode · l language · h help
```

x 轴保持等距而不是按真实时长分配——否则一段 7 小时的隔夜停盘会把实际走势
压成几个字符宽。要看的是形态，不是时间标尺。

#### 末端跟随实时价

新浪的分钟 K 线只返回**已收盘**的 bar，正在形成的那根不在其中，所以曲线
天然落后一个周期。程序把行情快照里的实时价作为末点接上，让曲线末端跟得上
表格里的价格。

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
