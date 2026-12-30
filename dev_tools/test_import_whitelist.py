# coding=utf-8
"""Python 模块白名单检查（打包审核「违规导入模块」的回归防护）。

中国版打包审核会按模块白名单扫描脚本包内全部 .py 文件的 import 语句，
白名单以外的模块（如 typing / weakref / threading / re / os / sys）会直接打回。
本脚本扫描 AdvancedMachines 的脚本包，列出任何越界导入。
"""
import ast
import io
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
SCRIPTS = os.path.join(ROOT, "behavior_pack", "advmachines_scripts")

# https://dev.mc.163.com/dev/mcmanual/mc-dev-test/mcguide/36-审核与下架/
# 课程07-Python模块白名单.html
ALLOWED_ROOTS = frozenset(
    (
        "__future__", "_md5", "_random", "logging", "mod_log", "traceback",
        "random", "json", "math", "time", "copy", "base64", "bisect",
        "calendar", "ast",
    )
)
ALLOWED_PREFIXES = ("mod.", "client.", "Preset.")
# 脚本包内自定义模块（扫描时从 entry.py 所在目录出发，一级包名都算本地）
LOCAL_ROOTS = frozenset(("advmachines_scripts", "entry", "modMain"))

FAILS = []


def check(ok, message):
    if ok:
        print("  OK   " + message)
    else:
        print("  FAIL " + message)
        FAILS.append(message)


def _allowed(name):
    root = name.split(".", 1)[0]
    if root in ALLOWED_ROOTS or root in LOCAL_ROOTS:
        return True
    return any(name.startswith(p) for p in ALLOWED_PREFIXES)


def main():
    bad = []
    files = 0
    for dirpath, _dirs, names in os.walk(SCRIPTS):
        for name in names:
            if not name.endswith(".py"):
                continue
            path = os.path.join(dirpath, name)
            files += 1
            src = io.open(path, encoding="utf-8").read()
            try:
                tree = ast.parse(src)
            except Exception as error:
                bad.append((path, 0, "<syntax error: %r>" % (error,)))
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for alias in node.names:
                        if not _allowed(alias.name):
                            bad.append((path, node.lineno, alias.name))
                elif isinstance(node, ast.ImportFrom):
                    if node.level == 0 and node.module:
                        if not _allowed(node.module):
                            bad.append((path, node.lineno, node.module))
    check(files > 0, "找到脚本文件（%d 个）" % files)
    for path, line, mod in bad:
        print("    违规导入: %s:%d -> %s" % (
            os.path.relpath(path, SCRIPTS), line, mod))
    check(not bad, "全部 import 都在网易模块白名单内（违规 %d 处）" % len(bad))

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
