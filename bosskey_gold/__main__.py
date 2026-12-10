"""CLI 入口：子命令路由（含 --lang 语言切换）"""

import argparse

from . import app, config
from . import symbols as sym
from .i18n import LANG_NAMES, lang


class _ZhHelpFormatter(argparse.RawDescriptionHelpFormatter):
    """帮助文本中文化：argparse 自带的 `usage: ` 前缀硬编码在 `add_usage()` 里，只能覆写。"""

    def add_usage(self, usage, actions, groups, prefix=None):
        super().add_usage(usage, actions, groups, "用法：" if prefix is None else prefix)


def _zh(parser):
    """把 argparse 的两个小标题换成中文。"""
    parser._positionals.title = "参数"
    parser._optionals.title = "选项"
    return parser


def _sub(sub, name, **kw):
    """建一个子命令 parser：中文帮助框架 + 中文 -h。"""
    p = sub.add_parser(name, formatter_class=_ZhHelpFormatter, add_help=False, **kw)
    p.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    return _zh(p)


def _build_parser():
    """构建 CLI 解析器。帮助文本一律中文，不随 --lang 切换。"""
    parser = argparse.ArgumentParser(
        prog="bosskey-gold",
        description="终端黄金盯盘工具 — 按一下 b 键，金价秒变 Docker 编译日志",
        formatter_class=_ZhHelpFormatter,
        add_help=False,
    )
    _zh(parser)
    parser.add_argument("-h", "--help", action="help", help="显示帮助并退出")
    parser.add_argument(
        "--lang",
        choices=sorted(LANG_NAMES),
        help="运行期输出语言，可选 "
        + ", ".join(sorted(LANG_NAMES))
        + "（默认取 ~/.bosskey-gold.toml 的 display.lang，未设置时英文；不影响帮助）",
    )
    parser.add_argument(
        "--list-langs",
        action="store_true",
        help="列出支持的语言并退出",
    )
    sub = parser.add_subparsers(dest="command", metavar="COMMAND")

    _sub(sub, "run", help="启动盯盘界面（默认）")

    _sub(sub, "list", help="列出全部可用标的")

    p_on = _sub(sub, "on", help="启用标的")
    p_on.add_argument("keys", nargs="+", metavar="KEY", help="标的 key，如 shfe_au")

    p_off = _sub(sub, "off", help="停用标的")
    p_off.add_argument("keys", nargs="+", metavar="KEY", help="标的 key，如 shfe_au")

    return parser


def _print_symbols(tr):
    """列出全部可用标的及其启用状态。"""
    enabled = set(config.get_enabled_keys())
    print(tr("cli_symbols"))
    for s in sym.SYMBOLS:
        mark = "✓" if s.key in enabled else " "
        print(f"  [{mark}] {s.key:<14} {s.name:<18} ({s.sina})")


def _set_enabled(keys, enabled, tr):
    """启用/停用标的；未知 key 报错，已是目标状态则跳过。"""
    current = config.get_enabled_keys()
    current_set = set(current)

    unknown = [k for k in keys if sym.resolve(k) is None]
    for k in unknown:
        print(tr("cli_unknown", key=k))
    if unknown:
        return

    if enabled:
        for k in keys:
            if k not in current_set:
                current.append(k)
                current_set.add(k)
        config.set_enabled_keys(current)
        print(tr("cli_enabled", codes=", ".join(keys)))
    else:
        remaining = [c for c in current if c not in set(keys)]
        config.set_enabled_keys(remaining)
        print(tr("cli_disabled", codes=", ".join(keys)))


def main():
    parser = _build_parser()
    args = parser.parse_args()

    if args.list_langs:
        for code in sorted(LANG_NAMES):
            print(f"{code}: {LANG_NAMES[code]}")
        return

    lang_code = args.lang if args.lang else config.get_lang()
    tr = lang(lang_code)["t"]

    cmd = args.command
    if cmd is None or cmd == "run":
        cfg = config.load()
        app.main_loop(cfg, lang_code=lang_code)
    elif cmd == "list":
        _print_symbols(tr)
    elif cmd == "on":
        _set_enabled(args.keys, True, tr)
    elif cmd == "off":
        _set_enabled(args.keys, False, tr)
    else:
        parser.print_help()


if __name__ == "__main__":
    main()
