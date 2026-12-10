# bosskey-gold

<p>
  <img src="https://img.shields.io/badge/python-3.10%2B-blue" alt="Python">
  <img src="https://img.shields.io/badge/license-MIT-green" alt="License">
  <a href="https://pypi.org/project/bosskey-gold/"><img src="https://img.shields.io/pypi/v/bosskey-gold?label=pypi&color=orange" alt="PyPI"></a>
  <img src="https://img.shields.io/pypi/dw/bosskey-gold?label=downloads%2Fweek&color=blue" alt="Downloads/Week">
</p>

终端黄金盯盘工具。按一下 `b` 键，金价变成 Docker 编译日志。

```
$ docker build -t gold-pipeline:latest .
Step 3/17 : RUN pip install --no-cache-dir intl-spread==5.0.5
Step 4/17 : COPY shfe-au /app/data
Step 5/17 : WORKDIR /app
```

## 它是什么

一个跑在终端里的黄金行情看板：沪金主力、上金所现货、伦敦金、汇率、黄金 ETF
同屏显示，带内外价差计算和行内迷你走势。

按 `b` 立刻切成一份黄金数据管线的构建日志——同事瞄一眼只当你在跑 CI。

## 边界

- **不交易、不推荐**。纯行情展示，没有下单、没有荐股、没有收益预测。
- **不联网存储**。只读取公开行情接口，不上传任何数据，不写数据库。
- **本地运行**。所有状态在内存里，关掉就没了。
- **轻量**。运行依赖只有 `rich` / `tomlkit` / `requests`，无 pandas / numpy / textual。

## 安装

```bash
pip install bosskey-gold
```

需要 Python 3.10+。装完直接跑：

```bash
bosskey-gold          # 启动盯盘界面
bosskey-gold list     # 列出全部标的
```

### 从源码安装（开发用）

```bash
git clone https://github.com/hancic128/bosskey-gold
cd bosskey-gold
pip install -e ".[dev]"
```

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
| `t` | 切换走势周期（5m → 15m → 30m → 60m → 30d） |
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
 London Gold       3757.71   -1.95%   3758.06   3754.28   --       --        --                                
 USD/CNY           6.6706    -0.06%   6.6710    6.6699    --       --        --                                
 Gold ETF 518880   7.709     +0.71%   --        --        6.87M    --        --                                
      Domestic vs International      
 London Gold                 3757.71 
 USD/CNY                     6.6706  
 Converted CNY/g             805.90  
 Spread CNY/g                +8.60   
 Premium                     +1.07%  
 Gold/Silver Ratio           75.09   
 estimated (async sources)           
Last update: 14:45:12  Refresh: 3s  Period: 5m
q quit · r refresh · t period · b boss mode · l language · h help
```

底部快捷键提示默认显示，按 `h` 隐藏 / 再按恢复。

### 关于走势列

表格最右的 `Trend 5m` 用 `▁▂▃▄▅▆▇█` 画主标的最近的走势，一列一个字符、
8 级纵向细分。

早先做过一整块底部大图（价格柱 + 成交量柱 + 休市断点），三种画法都试过：

| 方案 | 结果 |
|---|---|
| 单点 `·` | 水平段就是 `······`，是一串点不是线 |
| box-drawing `─╭╮╰╯` | 能连线，但纵向只有行数那么多档位，密集波动碎成 `╰╯╰╯` |
| 方块柱 `▁▂▃▄▅▆▇█` | 8 级细分 + 面积铺底，是三者里最好的，但整块高度仍会压成一片色块 |

终端到底只有文字格，几种画法都在"太碎"和"太糊"之间摇摆，投入产出不成
正比。所以砍掉了这块大图，把纵向空间还给行情表——**盯盘真正要的信息是
数字本身，走势只做方向提示就够了**。

#### 走势列标级别

表格最右的 `Trend 5m` 是主标的的迷你走势，表头直接写明周期（切换周期键
`t` 时同步变化），避免看不出这是分钟级还是日级。窄屏（< 120 列）时该列
最先被裁掉。

按 `t` 可以在 5m / 15m / 30m / 60m 之间切换，再按一次是 **`Trend 30d`**：

- **分钟档**取该周期「最近若干根 K 线」，数量由走势列宽决定，不是只看当天。
  所以 `60m` 铺满一列时会跨越好几周——`60m` 说的是每根代表 60 分钟，不是
  「只显示今天」。周期越长，回看窗口自然越长。
- **日线档**固定最近 30 个交易日，严格对应 `30d` 标签，不随终端宽度漂移。

两者量级差很多，所以表头必须标清楚。

走势列宽度随终端自适应，宽屏下能铺到 80 列，采样密度同步跟上（每列约压
3 根 K 线），避免「画得比数据密」导致锯齿。

**各周期占同样的宽度**。30 个交易日比列宽少得多时，走势按线性插值铺满整列，
而不是只画 30 个字符就停——否则日线档看起来比分钟档窄一截，切换周期时整张
表还会左右跳。点数多于列宽时仍按段取最大值，保留尖峰。

### 窄屏

终端太窄时，表格会从右往左依次隐藏次要列（迷你走势 → 均价 → 持仓量 →
成交量），保证「标的名 + 最新价 + 涨跌幅」始终可见。标的名不会折行。
不带底部大图后，屏幕只需要容纳表格和状态栏。

## 数据源

全部来自新浪财经公开接口，无需 token：

| 用途 | 接口 |
|---|---|
| 实时快照 | `hq.sinajs.cn/list=...`（需 Referer，GBK 解码） |
| 分钟 K 线 | `InnerFuturesNewService.getFewMinLine` |
| 日 K 线 | `InnerFuturesNewService.getDailyKLine` |
| ETF K 线 | `CN_MarketDataService.getKLineData` |

上金所现货（`SGE Au99.99`）没有可用的历史 K 线端点，实测多种新浪分时/日线
接口都返回空，因此该标的走势列显示 `--`，只保留实时价格。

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
