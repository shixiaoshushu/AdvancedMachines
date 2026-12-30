# -*- coding: utf-8 -*-
"""跨包路径检查：对着**真实前置**核验项目里每一处 RequireModule。

这次事故的教训：`server/machinery/interfaces` 是个包，`__init__.py` 只导出
8 个具体接口类，`BaseInterface` 在子模块 `interfaces/base_interface.py` 里。
从包上取 `BaseInterface` 会抛 AttributeError，而离线自检用的是"想当然"的假前置，
把这个错误盖住了 —— 结果整个电容库没注册、后面的模块也没执行。

本脚本不复刻前置行为，只做静态核对：
    1. 每个 RequireModule 的目标路径必须存在；
    2. 从模块/包上取的名字必须能被导出；
    3. 路径以点结尾或由本包子模块拼出来的，按运行时拼接处理。

用法：
    python dev_tools/test_addon_paths.py
"""
from __future__ import print_function

import io
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

SCRIPT_ROOTS = (
    ("skybluetech_scripts", os.path.join(
        os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev",
        "behavior_pack", "skybluetech_scripts")),
    ("advmachines_scripts", os.path.join(ROOT, "behavior_pack",
                                        "advmachines_scripts")),
)

CONST_RE = re.compile(r"^\s*(ST_[A-Z0-9_]+)\s*=\s*(.+)$", re.M)
DIRECT_RE = re.compile(
    r'RequireModule\(\s*(ST_[A-Z0-9_]+|"[^"]+")\s*\)\s*\.\s*([A-Za-z_]\w*)'
)
ASSIGN_RE = re.compile(
    r'([A-Za-z_]\w*)\s*=\s*RequireModule\(\s*(ST_[A-Z0-9_]+|"[^"]+")\s*\)'
    r'(?!\s*\.)'  # 后面紧跟 .Attr 的是"类/对象"，不是模块，跳过
)

FAILS = []


def check(cond, msg):
    if cond:
        return True
    FAILS.append(msg)
    print("  FAIL", msg)
    return False


def _parse_consts(src):
    """解析 ST_* 常量，支持 "a.b" 与 ST_X + "suffix" 两种写法。"""
    raw = {}
    for m in CONST_RE.finditer(src):
        raw[m.group(1)] = m.group(2).strip()
    resolved = {}

    def resolve(name, depth=0):
        if name in resolved:
            return resolved[name]
        if depth > 6 or name not in raw:
            return None
        expr = raw[name].strip()
        if expr.startswith("(") and expr.endswith(")"):
            expr = expr[1:-1].strip()
        # 纯字符串
        m = re.fullmatch(r'"([^"]*)"', expr)
        if m:
            resolved[name] = m.group(1)
            return resolved[name]
        # X + "suffix" / "prefix" + X / X + Y
        parts = [p.strip() for p in expr.split("+")]
        out = ""
        for p in parts:
            m = re.fullmatch(r'"([^"]*)"', p)
            if m:
                out += m.group(1)
                continue
            if re.fullmatch(r"[A-Za-z_]\w*", p):
                sub = resolve(p, depth + 1)
                if sub is None:
                    return None
                out += sub
                continue
            return None
        resolved[name] = out
        return out

    for name in raw:
        resolve(name)
    return resolved


def _resolve(path):
    # type: (str) -> tuple
    for prefix, root in SCRIPT_ROOTS:
        if path == prefix or path.startswith(prefix + "."):
            sub = path[len(prefix):].lstrip(".")
            target = os.path.join(root, sub.replace(".", os.sep))
            if os.path.isfile(target + ".py"):
                return "module", target + ".py"
            init = os.path.join(target, "__init__.py")
            if os.path.isfile(init):
                return "package", init
            return None, None
    return None, None


def _exports(src, name, file_path=None, depth=0):
    # type: (str, str, str, int) -> bool
    patterns = (
        r"\bclass\s+%s\b" % name,
        r"\bdef\s+%s\b" % name,
        r"^\s*%s\s*=" % name,
    )
    for pat in patterns:
        if re.search(pat, src, re.M):
            return True
    # 单行 import
    if re.search(r"import[^\n]*\b%s\b" % name, src):
        return True
    # 多行 import (...)
    for m in re.finditer(r"import\s*\(([^)]*)\)", src, re.S):
        if re.search(r"\b%s\b" % name, m.group(1)):
            return True
    # __all__
    for m in re.finditer(r"__all__\s*=\s*[\[(]([^\])]*)[\])]", src, re.S):
        if re.search(r"[\"']%s[\"']" % name, m.group(1)):
            return True
    # `from .x import *`：递归到被导入的模块看它导不导出
    if file_path and depth < 4:
        for m in re.finditer(r"from\s+(\.+)([\w.]*)\s+import\s+\*", src):
            dots, mod = m.group(1), m.group(2)
            base = os.path.dirname(file_path)
            for _ in range(len(dots) - 1):
                base = os.path.dirname(base)
            target = os.path.join(base, mod.replace(".", os.sep)) if mod else base
            for cand in (target + ".py", os.path.join(target, "__init__.py")):
                if os.path.isfile(cand):
                    sub = io.open(cand, encoding="utf-8").read()
                    if _exports(sub, name, cand, depth + 1):
                        return True
    return False


def main():
    sources = {}
    base = os.path.join(ROOT, "behavior_pack", "advmachines_scripts",
                        "advmachines")
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for name in filenames:
            if name.endswith(".py"):
                p = os.path.join(dirpath, name)
                sources[p] = io.open(p, encoding="utf-8").read()

    print("== 跨包路径 ==")
    checked = 0
    skipped = set()

    def verify(file_path, ref, attr):
        nonlocal checked
        # ref 可能是常量名，也可能是 "字面量"
        if ref.startswith('"'):
            path = ref.strip('"')
        else:
            path = _parse_consts(sources[file_path]).get(ref)
            if path is None:
                return  # 常量解析不了（跨文件/复杂表达式），由另一处检查兜底

        if path.endswith(".") or not path.count("."):
            skipped.add(path)
            return

        kind, resolved = _resolve(path)
        checked += 1
        if kind is None:
            check(False, "%s: 路径不存在 %s（取 .%s）"
                  % (os.path.basename(file_path), path, attr))
            return
        module_src = io.open(resolved, encoding="utf-8").read()
        if not _exports(module_src, attr, resolved):
            check(False, "%s: %s 是%s，但没有导出 %s"
                  % (os.path.basename(file_path), path,
                     "包" if kind == "package" else "模块", attr))
        else:
            print("  OK   %-72s .%s (%s)" % (path, attr, kind))

    for p, src in sorted(sources.items()):
        # 直接写法：RequireModule(x).attr
        for m in DIRECT_RE.finditer(src):
            verify(p, m.group(1), m.group(2))
        # 变量写法：m = RequireModule(x) 之后 m.attr
        for m in ASSIGN_RE.finditer(src):
            var, ref = m.group(1), m.group(2)
            for am in re.finditer(r"\b%s\s*\.\s*([A-Za-z_]\w*)" % var, src):
                verify(p, ref, am.group(1))

    print()
    print("检查 %d 处引用" % checked)
    if skipped:
        print("运行时拼接（跳过）: %s" % ", ".join(sorted(skipped)))
    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
