"""老板模式 — 模拟黄金数据管线的 Docker build 日志。

比通用 Docker 日志更贴合本项目：构建的是「黄金行情管道」，步骤涉及
数据源抓取、字段对齐、溢价计算等，让伪装在扫一眼时更自洽。
"""

import random
from datetime import datetime

# 管道组件名（伪包名）
_PACKAGES = [
    "sina-quote",
    "sina-kline",
    "gold-premium",
    "shfe-parser",
    "sge-parser",
    "fx-normalizer",
    "oz-gram",
    "intl-spread",
    "braille-render",
    "oi-delta",
    "atr-window",
    "sma-window",
    "etf-link",
    "silver-ratio",
]

# 数据源名（伪镜像名）
_SOURCES = [
    "shfe-au",
    "sge-au9999",
    "london-gold",
    "usdcny",
    "gold-etf",
]


class BossGenerator:
    """生成循环滚动的 Docker build 伪日志。"""

    def __init__(self):
        self._start = datetime.now()
        self._lines = self._build_log()

    def _build_log(self):
        lines = []
        total = random.randint(12, 22)
        for i in range(total):
            step = i + 1
            r = random.random()
            if r < 0.06:
                lines.append(
                    f"Step {step}/{total} : WARNING: pipeline stage X has requirement Y, "
                    "but you'll have incompatible version Z"
                )
            elif r < 0.28:
                pkg = random.choice(_PACKAGES)
                ver = f"{random.randint(1, 5)}.{random.randint(0, 9)}.{random.randint(0, 9)}"
                lines.append(f"Step {step}/{total} : RUN pip install --no-cache-dir {pkg}=={ver}")
            elif r < 0.44:
                src = random.choice(_SOURCES)
                lines.append(
                    f"Step {step}/{total} : RUN apt-get update && apt-get install -y "
                    f"{random.choice(['ca-certificates', 'curl', 'tzdata', 'jq'])} && "
                    f"fetch {src} --retry 3"
                )
            elif r < 0.62:
                src = random.choice(_SOURCES)
                lines.append(f"Step {step}/{total} : COPY {src} /app/data")
            elif r < 0.8:
                lines.append(f"Step {step}/{total} : WORKDIR /app")
            else:
                base = random.choice(["3.10", "3.11", "3.12"])
                lines.append(f"Step {step}/{total} : FROM python:{base}-slim")

        # 重复若干次供循环滚动
        return lines * 5

    def reset(self):
        """重新生成日志并重置计时（切换进 boss 模式时调用）。"""
        self._start = datetime.now()
        self._lines = self._build_log()

    def render(self, tr=None, status=None):
        """渲染当前窗口的日志文本。

        status 为可选的底部提示（本地化），伪装时仍能知道当前状态。
        """
        elapsed = datetime.now() - self._start
        elapsed_str = f"{elapsed.seconds // 60:02d}:{elapsed.seconds % 60:02d}"
        # 每秒滚 2 行
        offset = (elapsed.seconds * 2) % len(self._lines)
        window = self._lines[offset : offset + 15]
        if len(window) < 15:
            window += self._lines[: 15 - len(window)]

        lines = ["$ docker build -t gold-pipeline:latest ."]
        for line in window:
            lines.append(line)
        lines.append("")
        # 日志主体是英文 Docker 命令（翻译反而穿帮），仅底部状态行本地化
        if tr is not None:
            lines.append(tr("boss_running", elapsed=elapsed_str))
        else:
            lines.append(f"Running time: {elapsed_str}")
        if status:
            lines.append(status)
        return "\n".join(lines)
