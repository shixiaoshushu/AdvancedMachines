# -*- coding: utf-8 -*-
"""tooldelta 缺失符号自检（2026-12 前置更新适配）。

新版蔚蓝科技（dev 89c73bf6）使用了比公开 ToolDeltaMod `skybluetech` 分支
（8e502107）更新的 tooldelta 符号，公开仓库里没有：

    tooldelta.srv: GetItemComp / GetBlockInfoComp / GetBlockStateComp /
                   GetBlockEntityDataComp / GetChunkSourceComp
    tooldelta.events.client: PhysXPostSimulateClientEvent / PlaySoundClientEvent

这些符号已按网易 ModAPI 文档补进本地的 tooldelta 副本（参考目录与
AdvancedMachines 自带副本各一份）。本脚本做三件事：

    1. 静态扫描两个脚本包对 tooldelta 的全部 import，目标模块与导出名必须存在
       （以后更新前置时如果又多出新符号，这里会先报警）；
    2. 用桩引擎导入 tooldelta，逐个调用 5 个组件获取器，确认拿到对应工厂组件、
       且每次都按当前关卡 id 现取（不缓存，避免退档重进后对象失效）；
    3. 两个客户端事件的 unmarshal / marshal / cancel 与事件总线派发。

用法：
    python dev_tools/test_tooldelta_compat.py
"""
from __future__ import print_function

import ast
import io
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

SBT_SCRIPTS = os.path.join(
    os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev",
    "behavior_pack", "skybluetech_scripts")
AM_SCRIPTS = os.path.join(ROOT, "behavior_pack", "advmachines_scripts")

SCRIPT_ROOTS = (
    ("skybluetech_scripts", SBT_SCRIPTS),
    ("advmachines_scripts", AM_SCRIPTS),
)

FAILS = []

# 由所属包的 __init__.py 在运行时 setattr 挂到模块上的名字（`_typing/__init__.py`、
# `extensions/typing/__init__.py`），静态 AST 看不到，跳过。
RUNTIME_ATTACHED = {
    "_typing._void": ("Generic", "TypeVar"),
    "extensions.typing._fake": ("Generic", "TypeVar"),
}


def check(ok, msg):
    if ok:
        print("  PASS %s" % msg)
    else:
        print("  FAIL %s" % msg)
        FAILS.append(msg)


def _read(path):
    with io.open(path, encoding="utf-8") as fh:
        return fh.read()


# ---------------------------------------------------------------- 静态扫描


def _module_map(root, pkg):
    mods = {}
    for dp, dn, fn in os.walk(root):
        dn[:] = sorted(d for d in dn if d not in ("__pycache__", ".git"))
        for f in sorted(fn):
            if not f.endswith(".py"):
                continue
            p = os.path.join(dp, f)
            rel = os.path.relpath(p, root)[:-3].replace(os.sep, ".")
            if rel.endswith(".__init__"):
                rel = rel[:-9]
            mods[pkg + "." + rel] = p
    return mods


def _resolve(pkg, level, module):
    if not level:
        return module or ""
    parts = pkg.split(".")
    base = parts[:len(parts) - (level - 1)]
    if module:
        base.append(module)
    return ".".join(base)


def _iter_block_stmts(stmts):
    """模块层语句，连同 if/try/with/for/while 块内的语句（不进入函数与类体）。"""
    for st in stmts:
        yield st
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        for attr in ("body", "orelse", "finalbody"):
            sub = getattr(st, attr, None)
            if isinstance(sub, list):
                for inner in _iter_block_stmts(sub):
                    yield inner
        if isinstance(st, ast.Try):
            for handler in st.handlers:
                for inner in _iter_block_stmts(handler.body):
                    yield inner


def _exports(mod, mods, cache, busy):
    if mod in cache:
        return cache[mod]
    path = mods.get(mod)
    if path is None:
        return set()
    if mod in busy:
        return set()
    busy.add(mod)
    is_pkg = os.path.basename(path) == "__init__.py"
    pkg = mod if is_pkg else mod.rsplit(".", 1)[0]
    out = set()
    tree = ast.parse(_read(path))
    for st in _iter_block_stmts(tree.body):
        if isinstance(st, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            out.add(st.name)
        elif isinstance(st, ast.Assign):
            for target in st.targets:
                if isinstance(target, ast.Name):
                    out.add(target.id)
                elif isinstance(target, (ast.Tuple, ast.List)):
                    for elt in target.elts:
                        if isinstance(elt, ast.Name):
                            out.add(elt.id)
        elif isinstance(st, ast.AnnAssign) and isinstance(st.target, ast.Name):
            out.add(st.target.id)
        elif isinstance(st, ast.Import):
            for alias in st.names:
                out.add(alias.asname or alias.name.split(".")[0])
        elif isinstance(st, ast.ImportFrom):
            target = _resolve(pkg, st.level, st.module)
            for alias in st.names:
                if alias.name == "*":
                    out |= _exports(target, mods, cache, busy)
                else:
                    out.add(alias.asname or alias.name)
    busy.discard(mod)
    cache[mod] = out
    return out


def _missing_tooldelta_imports(script_root, pkg):
    mods = _module_map(script_root, pkg)
    cache, busy = {}, set()
    missing = {}
    for mod, path in sorted(mods.items()):
        pkgname = mod if os.path.basename(path) == "__init__.py" else mod.rsplit(".", 1)[0]
        tree = ast.parse(_read(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                target = _resolve(pkgname, node.level, node.module)
                if "tooldelta" not in target.split("."):
                    continue
                if target not in mods:
                    missing.setdefault(target, set()).add("<module>")
                    continue
                have = _exports(target, mods, cache, busy)
                for alias in node.names:
                    if alias.name == "*":
                        continue
                    if alias.name in have or (target + "." + alias.name) in mods:
                        continue
                    attached = ()
                    for suffix, names in RUNTIME_ATTACHED.items():
                        if target.endswith("." + suffix) or target == suffix:
                            attached = names
                    if alias.name in attached:
                        continue
                    missing.setdefault(target, set()).add(alias.name)
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if "tooldelta" in alias.name.split(".") and alias.name not in mods:
                        missing.setdefault(alias.name, set()).add("<module>")
    return missing


# ---------------------------------------------------------------- 运行时桩


class _PermissiveEnum(object):
    """GetMinecraftEnum() 的最小桩：任何枚举属性都返回自己（只用于 import 期赋值）。"""

    def __getattr__(self, name):
        return _PermissiveEnum()


class _RecordedComp(object):
    def __init__(self, create_name, level_id):
        self.create_name = create_name
        self.level_id = level_id


class _Factory(object):
    def __init__(self, calls):
        self.calls = calls

    def __getattr__(self, name):
        if name.startswith("Create"):
            def creator(level_id):
                self.calls.append((name, level_id))
                return _RecordedComp(name, level_id)
            return creator
        raise AttributeError(name)


def _install_engine_stubs(state):
    """在 sys.modules 里放最小的 mod.* 桩；state 记录工厂调用。"""
    extra_server = types.ModuleType("mod.server.extraServerApi")
    extra_server.GetComponent = lambda level_id, ns, name: ("component", level_id, ns, name)
    extra_server.GetLevelId = lambda: state["level_id"]
    extra_server.GetEngineCompFactory = lambda: _Factory(state["calls"])
    extra_server.GetMinecraftEnum = lambda: _PermissiveEnum()
    extra_server.GetEngineNamespace = lambda: "minecraft"
    extra_server.GetEngineSystemName = lambda: "engine"

    extra_client = types.ModuleType("mod.client.extraClientApi")
    extra_client.GetMinecraftEnum = lambda: _PermissiveEnum()
    extra_client.GetEngineNamespace = lambda: "minecraft"
    extra_client.GetEngineSystemName = lambda: "engine"
    extra_client.GetLevelId = lambda: state["level_id"]
    extra_client.GetEngineCompFactory = lambda: _Factory(state["calls"])

    mod = types.ModuleType("mod")
    server = types.ModuleType("mod.server")
    client = types.ModuleType("mod.client")
    server.extraServerApi = extra_server
    client.extraClientApi = extra_client
    mod.server = server
    mod.client = client

    mod_log = types.ModuleType("mod_log")
    mod_log.logger = types.SimpleNamespace(
        info=lambda *a, **k: None, warning=lambda *a, **k: None,
        error=lambda *a, **k: None, debug=lambda *a, **k: None)

    sys.modules["mod"] = mod
    sys.modules["mod.server"] = server
    sys.modules["mod.server.extraServerApi"] = extra_server
    sys.modules["mod.client"] = client
    sys.modules["mod.client.extraClientApi"] = extra_client
    sys.modules["mod_log"] = mod_log


class _FakeClientSystem(object):
    def __init__(self):
        self.listeners = []

    def ListenForEvent(self, namespace, system_name, event_name, system, handler, priority=0):
        self.listeners.append((namespace, system_name, event_name, system, handler))

    def UnListenForEvent(self, *args, **kwargs):
        pass


def _patch_typing_for_py3():
    """tooldelta 的 FakeGeneric 用的是 Python 2 的 __metaclass__ 写法；py3 下
    EventBus(Generic[SystemT]) 会 TypeError。真实引擎（py2）不受影响，这里只给
    py3 测试环境补一个可下标的占位类，让事件总线能被导入以验证派发逻辑。"""
    from skybluetech_scripts.tooldelta import _typing as td_typing

    if sys.version_info[0] < 3 or hasattr(td_typing.Generic, "__class_getitem__"):
        return

    class _Py3Generic(object):
        @classmethod
        def __class_getitem__(cls, item):
            return cls

    td_typing.Generic = _Py3Generic


def _runtime_checks():
    sbt_root = os.path.dirname(SBT_SCRIPTS)
    if sbt_root not in sys.path:
        sys.path.insert(0, sbt_root)
    state = {"level_id": 7, "calls": []}
    _install_engine_stubs(state)

    from skybluetech_scripts.tooldelta import internal
    from skybluetech_scripts.tooldelta.events import client as client_events
    from skybluetech_scripts.tooldelta import srv

    # 1) 5 个组件获取器：每次现取工厂 + 当前关卡 id
    getters = (
        ("GetItemComp", "CreateItem"),
        ("GetBlockInfoComp", "CreateBlockInfo"),
        ("GetBlockStateComp", "CreateBlockState"),
        ("GetBlockEntityDataComp", "CreateBlockEntityData"),
        ("GetChunkSourceComp", "CreateChunkSource"),
    )
    for getter_name, create_name in getters:
        getter = getattr(srv, getter_name, None)
        check(callable(getter), "srv.%s 可调用" % getter_name)
        if not callable(getter):
            continue
        before = len(state["calls"])
        comp = getter()
        check(
            comp.create_name == create_name and comp.level_id == 7,
            "srv.%s() -> %s(%d)" % (getter_name, comp.create_name, comp.level_id))
        check(len(state["calls"]) == before + 1, "srv.%s() 每次调用工厂" % getter_name)
    # 切关卡后必须按新 id 现取，不能复用旧组件
    state["level_id"] = 11
    comp = srv.GetBlockInfoComp()
    check(comp.level_id == 11, "srv 组件获取器不缓存旧关卡 id")
    check(srv.GetLevelComponent("ns", "name") == ("component", srv.LEVEL_ID, "ns", "name"),
          "srv.GetLevelComponent 兼容保留")

    # 2) 客户端事件类可从 events.client 导入
    ps_cls = getattr(client_events, "PlaySoundClientEvent", None)
    px_cls = getattr(client_events, "PhysXPostSimulateClientEvent", None)
    check(ps_cls is not None, "events.client.PlaySoundClientEvent 存在")
    check(px_cls is not None, "events.client.PhysXPostSimulateClientEvent 存在")
    if ps_cls is None or px_cls is None:
        return
    check(getattr(ps_cls, "name", "") == "PlaySoundClientEvent",
          "PlaySoundClientEvent.name 与引擎事件名一致")
    check(getattr(px_cls, "name", "") == "PhysXPostSimulateClientEvent",
          "PhysXPostSimulateClientEvent.name 与引擎事件名一致（PhysX 大写）")

    # 3) PlaySoundClientEvent：unmarshal / marshal / cancel + 事件总线派发
    raw = {"name": "armor.equip_iron", "pos": [1, 2, 3], "volume": 0.5,
           "pitch": 1.0, "cancel": False}
    ev = ps_cls.unmarshal(raw)
    check(ev.soundName == "armor.equip_iron" and ev.pos == (1.0, 2.0, 3.0)
          and ev.volume == 0.5 and ev.pitch == 1.0,
          "PlaySoundClientEvent 字段映射（soundName/pos/volume/pitch）")
    check(ev.marshal()["name"] == "armor.equip_iron", "PlaySoundClientEvent.marshal")

    seen = []
    fake_client = _FakeClientSystem()
    internal.SetClient(fake_client)
    _patch_typing_for_py3()

    @ps_cls.Listen()
    def _on_play_sound(event):
        seen.append(event.soundName)
        event.cancel()

    handler = [x for x in fake_client.listeners if x[2] == "PlaySoundClientEvent"]
    check(len(handler) == 1, "PlaySoundClientEvent.Listen 已向引擎注册监听")
    if handler:
        # 用引擎同款方式回放：handler(data) -> EventBus 转成事件对象再回调
        raw2 = {"name": "armor.equip_gold", "pos": [0, 0, 0], "volume": 1.0,
                "pitch": 1.0, "cancel": False}
        handler[0][4](raw2)
        check(seen == ["armor.equip_gold"], "PlaySoundClientEvent 监听回调被调用")
        check(raw2["cancel"] is True, "PlaySoundClientEvent.cancel 写回原始事件 cancel=True")
    else:
        check(False, "PlaySoundClientEvent 事件总线派发未执行")

    # 4) PhysXPostSimulateClientEvent
    ev3 = px_cls.unmarshal({"dimensionId": 0, "deltaTime": 0.05})
    check(ev3.dimensionId == 0 and ev3.deltaTime == 0.05,
          "PhysXPostSimulateClientEvent 字段映射（dimensionId/deltaTime）")
    ev4 = px_cls.unmarshal({"dimensionId": 2})
    check(ev4.dimensionId == 2 and ev4.deltaTime == 0.05,
          "PhysXPostSimulateClientEvent deltaTime 缺省 0.05")
    check(ev3.marshal() == {"dimensionId": 0, "deltaTime": 0.05},
          "PhysXPostSimulateClientEvent.marshal")


def main():
    print("== 1. 静态：脚本包对 tooldelta 的 import 必须全部可解析")
    for pkg, root in SCRIPT_ROOTS:
        if not os.path.isdir(root):
            check(False, "%s 目录不存在: %s" % (pkg, root))
            continue
        missing = _missing_tooldelta_imports(root, pkg)
        if missing:
            for mod in sorted(missing):
                print("      缺失 %s -> %s" % (mod, ", ".join(sorted(missing[mod]))))
            check(False, "%s: 存在 %d 个缺失目标" % (pkg, len(missing)))
        else:
            check(True, "%s: 没有缺失的 tooldelta 导入" % pkg)

    print()
    print("== 2. 运行时：补全符号按 ModAPI 文档返回组件 / 事件")
    try:
        _runtime_checks()
    except Exception as exc:  # noqa
        import traceback
        traceback.print_exc()
        check(False, "运行时检查抛异常: %r" % (exc,))

    print()
    print("== 3. 两份 tooldelta 副本的补丁文件必须一致")
    sbt_td = os.path.join(SBT_SCRIPTS, "tooldelta")
    am_td = os.path.join(AM_SCRIPTS, "tooldelta")
    for rel in ("srv.py", os.path.join("events", "client", "__init__.py"),
                os.path.join("events", "client", "sound.py"),
                os.path.join("events", "client", "physx.py")):
        p1 = os.path.join(sbt_td, rel)
        p2 = os.path.join(am_td, rel)
        ok = (os.path.isfile(p1) and os.path.isfile(p2)
              and _read(p1).replace("\r\n", "\n") == _read(p2).replace("\r\n", "\n"))
        check(ok, "tooldelta/%s 两份副本一致" % rel.replace(os.sep, "/"))

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        for line in FAILS:
            print("  - %s" % line)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
