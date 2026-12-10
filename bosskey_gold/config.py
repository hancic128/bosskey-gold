"""配置读写 ~/.bosskey-gold.toml"""

import os
from pathlib import Path

import tomlkit

from . import i18n

CONFIG_PATH = os.path.expanduser("~/.bosskey-gold.toml")

DEFAULT = {
    "display": {
        "refresh_interval": 3,
        "chart_period": 5,
        "show_chart": True,
        "lang": "en",
        "colorize": False,
    },
    "symbols": {
        "enabled": [
            "shfe_au",
            "shfe_ag",
            "sge_au9999",
            "xauusd",
            "usdcny",
            "etf_518880",
        ],
    },
}


def _ensure():
    """首次运行时创建默认配置文件。"""
    if not os.path.exists(CONFIG_PATH):
        Path(CONFIG_PATH).parent.mkdir(parents=True, exist_ok=True)
        save(DEFAULT)
        return DEFAULT
    return None


def load():
    """读取配置；文件不存在时先生成默认配置。"""
    _ensure()
    with open(CONFIG_PATH) as f:
        return tomlkit.load(f)


def save(cfg):
    """写回配置文件。"""
    with open(CONFIG_PATH, "w") as f:
        tomlkit.dump(cfg, f)


def get_lang():
    """返回规范化后的语言代码（未知值回落 en）。"""
    cfg = load()
    return i18n.resolve(cfg.get("display", {}).get("lang", "en"))


def get_colorize():
    """是否启用红绿着色；缺省 False（默认单色，延续伪装风格）。"""
    cfg = load()
    return bool(cfg.get("display", {}).get("colorize", False))


def set_colorize(value):
    """持久化着色开关。"""
    cfg = load()
    cfg.setdefault("display", {})["colorize"] = bool(value)
    save(cfg)


def get_display():
    """读取 display 段，缺省值由 DEFAULT 兜底。"""
    cfg = load()
    disp = cfg.get("display") or {}
    return {
        "refresh_interval": disp.get("refresh_interval", DEFAULT["display"]["refresh_interval"]),
        "chart_period": disp.get("chart_period", DEFAULT["display"]["chart_period"]),
        "show_chart": disp.get("show_chart", DEFAULT["display"]["show_chart"]),
        "lang": i18n.resolve(disp.get("lang", "en")),
        "colorize": disp.get("colorize", False),
    }


def get_enabled_keys():
    """返回启用的标的 key 列表（保序），过滤掉注册表里不存在的 key。"""
    from . import symbols as sym

    cfg = load()
    keys = list((cfg.get("symbols") or {}).get("enabled") or [])
    return [k for k in keys if sym.resolve(k) is not None]


def set_enabled_keys(keys):
    """持久化启用的标的 key 列表。"""
    cfg = load()
    cfg.setdefault("symbols", {})["enabled"] = list(keys)
    save(cfg)
