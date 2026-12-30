# coding=utf-8
"""产物自动平分的离线自检。

背景（实测前置的真实入参）：
    `plan_item_outputs` 里每条产物的候选槽是**配方声明的那个槽**（合金炉恒为 4）。
    `_requirements` 只过滤掉不在输出槽集合里的槽，**不会**把产物扩展到其他输出槽。
    于是 maxStack=1 的产物（「更多电力」的无瑕紫水晶）×3 全部挤槽 4，
    容量 1 → 最大流无解 → `can_output` 返回 False → 界面报"输出已满"。
    实测：需求 3、槽位 (4,5,6,7)、上限 1 → 传 slots=(4,) 返回 None，
    传 slots=(4,5,6,7) 才返回 {4:1,5:1,6:1}。

`server/machines.py` 的 `_balanced_outputs` 绕开这个限制：产物可以进任意
输出槽（空槽或同类未满槽），按各自 maxStackSize 平分。

本脚本覆盖：
    1. maxStack=1、产物 3、4 空槽 → 3 个不同槽各 1；
    2. maxStack=64、产物 192、3 空槽 → 64/64/64；
    3. 容量不够时返回 None（不能凭空变出空间）；
    4. 优先填同类未满的槽，再开新槽；
    5. 不同产物不会混进同一个空槽；
    6. 已有其他物品的槽不被占用。
"""
from __future__ import print_function

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
SCRIPTS = os.path.join(ROOT, "behavior_pack", "advmachines_scripts")
sys.path.insert(0, os.path.dirname(SCRIPTS))

FAILS = []


def check(cond, msg):
    if cond:
        print("  OK   " + msg)
        return True
    FAILS.append(msg)
    print("  FAIL " + msg)
    return False


# ------------------------------------------------------------ 假环境
STACK = {}  # type: dict[str, int]


class FakeItem(object):
    def __init__(self, item_id, aux=0, count=1):
        self.id = item_id
        self.aux = aux
        self.count = count

    def GetBasicInfo(self):
        return types.SimpleNamespace(maxStackSize=STACK.get(self.id, 64))


class FakeElement(object):
    def __init__(self, item_id, count, prob=1):
        self.id = item_id
        self.count = count
        self.prob = prob


class FakeSlotItem(object):
    def __init__(self, item_id, count):
        self.id = item_id
        self.count = count


class FakePlan(object):
    def __init__(self, entries):
        self.outputs = {"item": entries}


class FakeReads(object):
    def __init__(self, entries, current):
        self._entries = entries
        self._current = current

    def plan_for(self, recipe):
        return FakePlan(self._entries)

    def outputs(self):
        return dict(self._current)


class FakeMachine(object):
    def __init__(self, slots):
        self.item_output_slots = tuple(slots)


def install_fakes():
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

    td = types.ModuleType("advmachines_scripts.tooldelta")
    td.__path__ = []
    sys.modules["advmachines_scripts.tooldelta"] = td
    internal = types.ModuleType("advmachines_scripts.tooldelta.internal")
    internal.InServerEnv = lambda: True
    internal.inServerEnv = lambda: True
    sys.modules["advmachines_scripts.tooldelta.internal"] = internal

    mod = types.ModuleType("mod")
    mod.__path__ = []
    sys.modules["mod"] = mod
    server = types.ModuleType("mod.server")
    server.__path__ = []
    sys.modules["mod.server"] = server
    api = types.ModuleType("mod.server.extraServerApi")
    api.ImportModule = lambda name: sys.modules.get(name)
    sys.modules["mod.server.extraServerApi"] = api


def total(alloc):
    return sum(alloc.values())


def main():
    install_fakes()
    from advmachines_scripts.advmachines.server.machines import _balanced_outputs

    class CategoryType(object):
        ITEM = "item"

    CATEGORY = CategoryType

    def plan_one(item_id, count, slots, current=None, stack=64):
        STACK[item_id] = stack
        entries = [((slots[0],), FakeElement(item_id, count))]
        reads = FakeReads(entries, current or {})
        machine = FakeMachine(slots)
        return _balanced_outputs(machine, None, reads, FakeItem, CATEGORY)

    print("== maxStack=1（无瑕紫水晶）==")
    alloc = plan_one("sbtmp:flawless", 3, (4, 5, 6, 7), stack=1)
    check(alloc is not None, "3 个产物 + 4 空槽能分配")
    if alloc:
        check(total(alloc[0]) == 3, "总量正确（实际 %d）" % total(alloc[0]))
        check(len(alloc[0]) == 3, "分到 3 个不同槽（实际 %d 个）" % len(alloc[0]))
        check(all(v == 1 for v in alloc[0].values()), "每槽 1 个（上限 1）")

    print("== maxStack=64、产物 192 ==")
    alloc = plan_one("minecraft:stone", 192, (4, 5, 6), stack=64)
    check(alloc is not None and total(alloc[0]) == 192, "192 个能放下")
    if alloc:
        check(sorted(alloc[0].values()) == [64, 64, 64],
              "按 64 平分（实际 %r）" % sorted(alloc[0].values()))

    print("== 容量不足 ==")
    alloc = plan_one("minecraft:stone", 200, (4, 5, 6), stack=64)
    check(alloc is None, "200 个 / 3 槽（192 容量）返回 None")

    print("== 优先填同类未满槽 ==")
    current = {4: FakeSlotItem("minecraft:stone", 32)}
    alloc = plan_one("minecraft:stone", 64, (4, 5, 6), current, stack=64)
    check(alloc is not None, "能分配")
    if alloc:
        check(alloc[0].get(4) == 32, "先补满已有的 32（实际 %r）" % alloc[0].get(4))
        check(alloc[0].get(5) == 32, "余下 32 进新槽（实际 %r）" % alloc[0].get(5))

    print("== 不占用已有其他物品的槽 ==")
    # 槽 4 被泥土占着（上限 1 已满），只剩 5/6；2 个产物正好放得下
    current = {4: FakeSlotItem("minecraft:dirt", 10)}
    alloc = plan_one("minecraft:stone", 2, (4, 5, 6), current, stack=1)
    check(alloc is not None, "能分配")
    if alloc:
        check(4 not in alloc[0], "没写进已有泥土的槽 4")
        check(sorted(alloc[0]) == [5, 6], "放进 5/6（实际 %r）" % sorted(alloc[0]))

    print("== 两种产物不混同一空槽 ==")
    STACK["a:item"] = 64
    STACK["b:item"] = 64
    entries = [
        ((4,), FakeElement("a:item", 64)),
        ((5,), FakeElement("b:item", 64)),
    ]
    reads = FakeReads(entries, {})
    machine = FakeMachine((4, 5, 6, 7))
    alloc = _balanced_outputs(machine, None, reads, FakeItem, CATEGORY)
    check(alloc is not None, "两种产物各 64 能分配")
    if alloc:
        a_slots = set(alloc[0])
        b_slots = set(alloc[1])
        check(not (a_slots & b_slots), "两种产物没有共用一个槽")

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
