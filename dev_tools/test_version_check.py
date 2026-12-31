# -*- coding: utf-8 -*-
"""版本检查的离线自检（不需要启动游戏）。

验证：
    1. 达标 / 更高版本 -> 通过，不启动播报；
    2. 版本过低 / 未安装 / 取不到 MOD_VERSION / 格式异常 -> 不通过；
    3. 不通过时启动常驻播报，且发出的文本与发行说明逐字一致、带红色；
    4. 玩家进服事件会补发一条。

用法：
    python dev_tools/test_version_check.py
"""
from __future__ import print_function

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新，
# 工程内容放在 AdvancedMachines/ 下）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
SCRIPTS = os.path.join(ROOT, "behavior_pack", "advmachines_scripts")
sys.path.insert(0, os.path.dirname(SCRIPTS))

FAILS = []
SENT = []          # (player_id, message, color)
PLAYERS = ["p1", "p2"]
SCHEDULED = []     # (delay, func)


def check(cond, msg):
    if cond:
        return True
    FAILS.append(msg)
    print("  FAIL", msg)
    return False


class _FakeMsgComp(object):
    def __init__(self, player_id):
        self.player_id = player_id

    def NotifyOneMessage(self, player_id, message, color=""):
        SENT.append((player_id, message, color))


class _FakeCompFactory(object):
    def CreateMsg(self, player_id):
        return _FakeMsgComp(player_id)


def install_fakes(frontend_version, module_present=True, has_const=True):
    """搭一套假的 mod.server / mod.client / mod_log / tooldelta。"""
    for name in list(sys.modules):
        if name in ("mod", "mod.server", "mod.server.extraServerApi",
                    "mod.client", "mod.client.extraClientApi", "mod_log") \
                or name.startswith("advmachines_scripts"):
            del sys.modules[name]

    def make_api():
        api = types.ModuleType("api")

        def ImportModule(path):
            if not module_present:
                return None
            m = types.ModuleType(path)
            if has_const:
                m.MOD_VERSION = frontend_version
            return m

        api.ImportModule = ImportModule
        api.GetPlayerList = lambda: list(PLAYERS)
        api.GetEngineCompFactory = lambda: _FakeCompFactory()
        return api

    mod = types.ModuleType("mod")
    mod.__path__ = []
    sys.modules["mod"] = mod

    server = types.ModuleType("mod.server")
    server.__path__ = []
    sys.modules["mod.server"] = server
    api = make_api()
    api.__name__ = "mod.server.extraServerApi"
    sys.modules["mod.server.extraServerApi"] = api
    server.extraServerApi = api

    client = types.ModuleType("mod.client")
    client.__path__ = []
    sys.modules["mod.client"] = client
    capi = make_api()
    capi.__name__ = "mod.client.extraClientApi"
    sys.modules["mod.client.extraClientApi"] = capi
    client.extraClientApi = capi

    ml = types.ModuleType("mod_log")

    class _Logger(object):
        def info(self, *a):
            pass

        warning = info
        error = info
        debug = info

    ml.logger = _Logger()
    sys.modules["mod_log"] = ml

    # 包骨架
    for name, path in (
        ("advmachines_scripts", SCRIPTS),
        ("advmachines_scripts.advmachines",
         os.path.join(SCRIPTS, "advmachines")),
        ("advmachines_scripts.advmachines.common",
         os.path.join(SCRIPTS, "advmachines", "common")),
    ):
        pkg = types.ModuleType(name)
        pkg.__path__ = [path]
        sys.modules[name] = pkg

    # tooldelta：只提供版本检查用到的那两处
    td = types.ModuleType("advmachines_scripts.tooldelta")
    td.__path__ = []
    sys.modules["advmachines_scripts.tooldelta"] = td
    td_utils = types.ModuleType("advmachines_scripts.tooldelta.utils")
    td_utils.__path__ = []
    sys.modules["advmachines_scripts.tooldelta.utils"] = td_utils
    timer = types.ModuleType("advmachines_scripts.tooldelta.utils.timer")

    def ExecLater(delay, func, *args, **kwargs):
        SCHEDULED.append((delay, func))

    timer.ExecLater = ExecLater
    sys.modules[timer.__name__] = timer

    td_events = types.ModuleType("advmachines_scripts.tooldelta.events")
    td_events.__path__ = []
    sys.modules["advmachines_scripts.tooldelta.events"] = td_events
    td_server = types.ModuleType("advmachines_scripts.tooldelta.events.server")
    td_server.__path__ = []
    sys.modules["advmachines_scripts.tooldelta.events.server"] = td_server

    join_listeners = []

    class AddServerPlayerEvent(object):
        @classmethod
        def Listen(cls, priority=0):
            def deco(func):
                join_listeners.append(func)
                return func
            return deco

    td_server.AddServerPlayerEvent = AddServerPlayerEvent

    import advmachines_scripts.advmachines.common.version_check as vc
    return vc, join_listeners


def reset():
    del SENT[:]
    del SCHEDULED[:]


def main():
    print("== 版本判定 ==")
    cases = (
        ((2, 0, 0), True, "恰好 2.0.0 应通过"),
        ((2, 1, 5), True, "更高版本应通过"),
        ((3, 0, 0), True, "大版本更高应通过"),
        ((1, 9, 9), False, "1.9.9 应不通过"),
        ((2, 0, -1), False, "2.0.-1 应不通过"),
        (None, False, "未安装应不通过"),
    )
    for version, expect, label in cases:
        reset()
        if version is None:
            vc, _ = install_fakes(None, module_present=False)
        else:
            vc, _ = install_fakes(version)
        got = vc.ServerVersionOK()
        check(got == expect, "%s（版本 %r，实际 %r）" % (label, version, got))

    print("== 读不到模块是瞬态，不能永久缓存失败（加载顺序） ==")
    reset()
    vc, _ = install_fakes(None, module_present=False)
    check(vc.ServerVersionState() == "unknown", "模块不可导入时状态应为 unknown")
    check(vc.ServerVersionOK() is False, "unknown 时 ServerVersionOK 应为 False")
    # 模拟前置稍后才可导入（真实游戏里本附属可能先初始化）
    api = sys.modules["mod.server.extraServerApi"]
    later = types.ModuleType("later")
    later.MOD_VERSION = (2, 0, 0)
    api.ImportModule = lambda path: later
    check(vc.ServerVersionState() == "ok" and vc.ServerVersionOK() is True,
          "前置稍后可导入后应变为 ok（之前的失败不应被缓存）")
    # 低版本会被缓存为 low；Recheck 后重读
    reset()
    vc, _ = install_fakes((1, 0, 0))
    check(vc.ServerVersionState() == "low", "低版本状态应为 low")
    api = sys.modules["mod.server.extraServerApi"]
    newer = types.ModuleType("newer")
    newer.MOD_VERSION = (2, 0, 0)
    api.ImportModule = lambda path: newer
    check(vc.ServerVersionState() == "low", "低版本状态应被缓存")
    vc.Recheck("server")
    check(vc.ServerVersionState() == "ok", "Recheck 后应重新读取并变 ok")

    print("== 取不到版本号 ==")
    for label, args, kwargs in (
        ("模块里没有 MOD_VERSION", ((2, 0, 0),), dict(has_const=False)),
        ("MOD_VERSION 格式异常", ("not-a-version",), {}),
    ):
        reset()
        vc, _ = install_fakes(*args, **kwargs)
        check(not vc.ServerVersionOK(), "%s 应不通过" % label)

    print("== 达标时不播报 ==")
    reset()
    vc, listeners = install_fakes((2, 0, 0))
    check(vc.CheckAndWarn() is True, "达标时 CheckAndWarn 应返回 True")
    check(not SENT, "达标时不应发任何消息")
    check(not SCHEDULED, "达标时不应排定时器")
    check(not listeners, "达标时不应监听进服事件")

    print("== 不达标时持续播报 ==")
    reset()
    vc, listeners = install_fakes((1, 0, 0))
    check(vc.CheckAndWarn() is False, "不达标时 CheckAndWarn 应返回 False")
    check(len(SENT) == len(PLAYERS),
          "应给每个在线玩家发一条，实际 %d 条" % len(SENT))
    check(all(pid in PLAYERS for pid, _m, _c in SENT), "应只发给在线玩家")
    expected = vc.VERSION_ERROR_TEXT
    check(all(msg == "§c" + expected for _p, msg, _c in SENT),
          "消息内容应与发行说明逐字一致并带红色")
    check(all(color == "§c" for _p, _m, color in SENT), "颜色参数应为红色")
    check(len(SCHEDULED) == 1 and SCHEDULED[0][0] == vc.WARN_INTERVAL,
          "应排下一次播报（间隔 %s），实际 %r" % (vc.WARN_INTERVAL, SCHEDULED))

    # 手动推进一轮，确认会续上
    reset()
    vc._loop()
    check(len(SENT) == len(PLAYERS), "续播应再次发给所有玩家")
    check(len(SCHEDULED) == 1, "续播后应继续排下一次")

    print("== 进服补发 ==")
    reset()
    check(len(listeners) == 1, "应注册进服监听")
    listeners[0](types.SimpleNamespace(id="p9"))
    check(len(SCHEDULED) == 1 and SCHEDULED[0][0] == vc.JOIN_DELAY,
          "进服后应延迟 %s 再发" % vc.JOIN_DELAY)
    _delay, fn = SCHEDULED.pop()
    fn()
    check(any(pid == "p9" for pid, _m, _c in SENT), "进服玩家应收到警报")

    print("== 文本逐字核对 ==")
    reset()
    vc, _ = install_fakes((2, 0, 0))
    want = ("在启动运行时发生了一个错误,蔚蓝科技 高级机器需要前置蔚蓝科技版本至少为2.0.0;"
            "而您当前未安装或者安装了未知的版本，请检查后再试")
    check(vc.VERSION_ERROR_TEXT == want, "警报文本应与用户给定的原文逐字一致")
    check(vc.FRONTEND_MIN_VERSION == (2, 0, 0), "最低版本应为 2.0.0")

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
