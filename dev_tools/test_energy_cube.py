# -*- coding: utf-8 -*-
"""能量立方注册的离线自检（不需要启动游戏）。

用假前置验证三件事：
    1. 三个类的 block_name / bound_ui / store_rf_max / 功率上限是不是登记表里的数；
    2. 容量是不是严格 3 倍递增（1.2M / 3.6M / 10.8M）；
    3. AddPower / TakeoutPower 用的是实例功率上限，不是前置的 400 常量。

用法：
    python dev_tools/test_energy_cube.py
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
# 真正要进 sys.path 的是 advmachines_scripts 的父目录，
# 这样 `import advmachines_scripts.advmachines.common.xxx` 才能成立
sys.path.insert(0, os.path.dirname(SCRIPTS))

FAILS = []


def check(cond, msg):
    if cond:
        return True
    FAILS.append(msg)
    print("  FAIL", msg)
    return False


# ------------------------------------------------------------ 假前置
class FakeBasePowerProvider(object):
    """记录每次被调用的 rf，验证上层有没有按功率上限截断。"""

    log = []

    def AddPower(self, rf):
        FakeBasePowerProvider.log.append(("add", self, rf))
        capacity = self.store_rf_max
        overflow = max(0, self.store_rf + rf - capacity)
        self.store_rf = min(capacity, self.store_rf + rf)
        return overflow == 0 or True, overflow

    def TakeoutPower(self, rf):
        FakeBasePowerProvider.log.append(("take", self, rf))
        got = min(rf, self.store_rf)
        self.store_rf -= got
        return got

    def GetEnergyTransferLimits(self, period_ticks):
        return (
            max(0, self.store_rf_max - self.store_rf),
            max(0, self.store_rf),
        )


class FakeEnergyCubeJunior(object):
    block_name = "skybluetech:energy_cube_junior"
    bound_ui = "EnergyCubeUI"
    store_rf_max = 400000
    energy_io_mode = (0, 0, 0, 0, 0, 0)

    def __init__(self):
        self.store_rf = 0
        self.bdata = {}
        self._input_sum = 0
        self._output_sum = 0
        self._power_sample_ticks = 0
        self._power_output_faces = (1, 2, 3, 4, 5)
        self._last_rf_provided = 0
        self.enable_input = True
        self.enable_output = True
        self.synced = 0

    def CallSync(self):
        self.synced += 1

    def _output_nearby(self, rf):
        return True, rf

    # 前置的原版实现，被覆盖后不应再被调用
    def AddPower(self, rf):
        raise AssertionError("父类 AddPower 不应被调用")

    def TakeoutPower(self, rf):
        raise AssertionError("父类 TakeoutPower 不应被调用")


def install_fakes():
    # mod_log 是网易 ModSDK 的日志模块，离线环境用空实现顶掉
    if "mod_log" not in sys.modules:
        ml = types.ModuleType("mod_log")

        class _Logger(object):
            def info(self, *a):
                pass

            warning = info
            error = info
            debug = info

        ml.logger = _Logger()
        sys.modules["mod_log"] = ml

    pkg_names = (
        "skybluetech_scripts",
        "skybluetech_scripts.skybluetech",
        "skybluetech_scripts.skybluetech.server",
        "skybluetech_scripts.skybluetech.server.machinery",
        "skybluetech_scripts.skybluetech.server.machinery.basic",
        "skybluetech_scripts.skybluetech.server.export",
        "skybluetech_scripts.skybluetech.common",
        "skybluetech_scripts.skybluetech.common.machinery_def",
    )
    for name in pkg_names:
        m = types.ModuleType(name)
        m.__path__ = []
        sys.modules[name] = m

    cube_mod = types.ModuleType(
        "skybluetech_scripts.skybluetech.server.machinery.energy_cube"
    )
    cube_mod.EnergyCubeJunior = FakeEnergyCubeJunior
    sys.modules[cube_mod.__name__] = cube_mod

    basic = sys.modules["skybluetech_scripts.skybluetech.server.machinery.basic"]
    basic.BasePowerProvider = FakeBasePowerProvider

    export_mod = types.ModuleType(
        "skybluetech_scripts.skybluetech.server.export.machinery"
    )
    sys.modules[export_mod.__name__] = export_mod
    exported = export_mod
    exported.registered = []

    def register(cls):
        exported.registered.append(cls)
        return cls

    exported.RegisterMachine = register

    defn = types.ModuleType(
        "skybluetech_scripts.skybluetech.common.machinery_def.energy_cube"
    )
    sys.modules[defn.__name__] = defn
    defn.K_INPUT_POWER = "st:input_power"
    defn.K_OUTPUT_POWER = "st:output_power"

    # tooldelta 会 import 游戏内的 mod.* API，离线环境要整个挡掉
    td = types.ModuleType("advmachines_scripts.tooldelta")
    td.__path__ = []
    sys.modules["advmachines_scripts.tooldelta"] = td
    td_internal = types.ModuleType("advmachines_scripts.tooldelta.internal")
    td_internal.InServerEnv = lambda: True
    sys.modules["advmachines_scripts.tooldelta.internal"] = td_internal

    # 让 RequireModule 走 sys.modules
    import advmachines_scripts.advmachines.common.modules as modules

    modules.RequireModule = lambda path: sys.modules[path]

    # 日志
    import advmachines_scripts.advmachines.common.log as log_mod

    log_mod.log_info = lambda *a, **k: None
    log_mod.log_error = lambda fmt, *a: print("  [error]", fmt % a if a else fmt)


def main():
    install_fakes()

    from advmachines_scripts.advmachines.common.energy_cube_def import (
        CAPACITY,
        MAX_POWER,
        TIERS,
    )
    from advmachines_scripts.advmachines.server import energy_cubes

    print("== 注册 ==")
    energy_cubes.RegisterAll()
    registered = energy_cubes._registered
    check(len(registered) == 3, "应注册 3 台，实际 %d" % len(registered))

    print("== 类属性 ==")
    for cls, (tier, cn, capacity, power) in zip(registered, TIERS):
        check(cls.block_name == "advmachines:energy_cube_" + tier,
              "%s block_name 不对: %s" % (tier, cls.block_name))
        # 直接套用前置界面，bound_ui 必须就是前置的 key
        check(cls.bound_ui == "EnergyCubeUI",
              "%s bound_ui 不对: %s" % (tier, cls.bound_ui))
        check(cls.store_rf_max == capacity,
              "%s 容量不对: %d" % (tier, cls.store_rf_max))
        check(cls.max_input_power == power and cls.max_output_power == power,
              "%s 功率不对" % tier)
        print("  %-12s %-34s %12s RF  %6d RF/t"
              % (cn, cls.block_name, format(capacity, ","), power))

    print("== 容量 3 倍递增 ==")
    caps = [CAPACITY[t] for t in ("advanced", "elite", "specialized")]
    check(caps == [1200000, 3600000, 10800000], "容量序列不对: %r" % (caps,))
    check(caps[1] == caps[0] * 3 and caps[2] == caps[1] * 3,
          "不是严格 3 倍: %r" % (caps,))
    check(caps[0] == 400000 * 3, "进阶不是前置 40 万的 3 倍")

    print("== 功率截断 ==")
    for cls, (tier, cn, capacity, power) in zip(registered, TIERS):
        inst = cls()
        FakeBasePowerProvider.log = []
        inst.AddPower(10 ** 9)
        rec = [r for r in FakeBasePowerProvider.log if r[0] == "add"]
        check(bool(rec), "%s AddPower 没走到 BasePowerProvider" % tier)
        if rec:
            check(rec[0][2] == power * 5,
                  "%s 单次输入应截断到 %d，实际 %d"
                  % (tier, power * 5, rec[0][2]))

        inst.store_rf = capacity
        FakeBasePowerProvider.log = []
        inst.TakeoutPower(10 ** 9)
        rec = [r for r in FakeBasePowerProvider.log if r[0] == "take"]
        check(bool(rec), "%s TakeoutPower 没走到 BasePowerProvider" % tier)
        if rec:
            check(rec[0][2] == power * 5,
                  "%s 单次输出应截断到 %d，实际 %d"
                  % (tier, power * 5, rec[0][2]))

    print("== 传输上限 ==")
    for cls, (tier, cn, capacity, power) in zip(registered, TIERS):
        inst = cls()
        inst.store_rf = 0
        incoming, outgoing = inst.GetEnergyTransferLimits(1)
        check(incoming <= power, "%s 输入上限超过功率: %d" % (tier, incoming))
        inst.store_rf = capacity
        incoming, outgoing = inst.GetEnergyTransferLimits(1)
        check(outgoing <= power, "%s 输出上限超过功率: %d" % (tier, outgoing))

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
