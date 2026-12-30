# coding=utf-8
"""第三方配方增量同步的离线自检（不需要启动游戏）。

复现的问题：别的附属（「更多电力」）会在**自己初始化时**往前置的配方集合里
add_recipe。如果它比我们晚，BuildAll 深拷贝时那条配方还不存在，升级机器就
永远缺这一条（例如「更多电力」的无瑕紫水晶）。

本脚本用假前置模拟"BuildAll 之后再追加配方"，验证：
    1. sync 前升级机器的集合里没有新配方；
    2. SyncExternal() 能把它补进来，且数量/耗电按倍率放大；
    3. 补进来的配方类是**同一个**机器专属子类（客户端渲染器才对得上）；
    4. 再跑一次什么都不做（幂等）；
    5. 三个档位各自补齐，互不影响主表以外的集合。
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


# ------------------------------------------------------------ 假前置
class FakeElement(object):
    def __init__(self, item_id, count=1):
        self.id = item_id
        self.count = count

    def to_dict(self):
        return {"item": self.id, "count": self.count}


class FakeInput(FakeElement):
    pass


class FakeOutput(FakeElement):
    pass


class FakeRecipe(object):
    """结构与真实配方一致：inputs/outputs 是 {分类: {槽位: 元素}} 两层。

    `_scale_slots` 按两层遍历，做成一层会在 `.values()` 上炸。
    """

    def __init__(self, item_inputs, item_outputs, power_cost, tick_duration):
        self.item_inputs = dict(item_inputs)
        self.item_outputs = dict(item_outputs)
        self.inputs = {"item": self.item_inputs}
        self.outputs = {"item": self.item_outputs}
        self.power_cost = power_cost
        self.tick_duration = tick_duration

    def Marshal(self):
        return {
            "inputs": dict(
                (str(k), v.to_dict()) for k, v in self.item_inputs.items()
            ),
            "outputs": dict(
                (str(k), v.to_dict()) for k, v in self.item_outputs.items()
            ),
            "power": self.power_cost,
            "ticks": self.tick_duration,
        }


class FakeCollection(object):
    """最小集合：可迭代、可 add_recipe，记录全局登记（模拟 RegisterRecipe）。"""

    registry = []

    def __init__(self, name, *recipes):
        self.collection_name = name
        self._recipes = list(recipes)
        for recipe in recipes:
            self.registry.append(recipe)

    def add_recipe(self, recipe):
        self._recipes.append(recipe)
        self.registry.append(recipe)

    def __iter__(self):
        return iter(self._recipes)

    def __len__(self):
        return len(self._recipes)


def _recipe(item_in, count_in, item_out, count_out, power=100, ticks=200):
    return FakeRecipe(
        {0: FakeInput(item_in, count_in)},
        {1: FakeOutput(item_out, count_out)},
        power,
        ticks,
    )


def install_fakes():
    # mod_log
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

    # mod.server.extraServerApi
    mod = types.ModuleType("mod")
    mod.__path__ = []
    sys.modules["mod"] = mod
    server = types.ModuleType("mod.server")
    server.__path__ = []
    sys.modules["mod.server"] = server
    api = types.ModuleType("mod.server.extraServerApi")
    api.ImportModule = lambda name: sys.modules.get(name)
    sys.modules["mod.server.extraServerApi"] = api

    # tooldelta.internal
    td = types.ModuleType("advmachines_scripts.tooldelta")
    td.__path__ = []
    sys.modules["advmachines_scripts.tooldelta"] = td
    internal = types.ModuleType("advmachines_scripts.tooldelta.internal")
    internal.InServerEnv = lambda: True
    internal.inServerEnv = lambda: True
    internal.InClientEnv = lambda: False
    sys.modules["advmachines_scripts.tooldelta.internal"] = internal

    # 前置包结构
    for name in (
        "skybluetech_scripts",
        "skybluetech_scripts.skybluetech",
        "skybluetech_scripts.skybluetech.common",
        "skybluetech_scripts.skybluetech.common.machinery_def",
        "skybluetech_scripts.skybluetech.common.mini_jei",
    ):
        m = types.ModuleType(name)
        m.__path__ = []
        sys.modules[name] = m

    core = types.ModuleType("skybluetech_scripts.skybluetech.common.mini_jei.core")
    core.Input = FakeInput
    core.Output = FakeOutput
    core.RecipesCollection = FakeCollection
    sys.modules[core.__name__] = core

    def module(name):
        m = types.ModuleType(
            "skybluetech_scripts.skybluetech.common.machinery_def." + name
        )
        sys.modules[m.__name__] = m
        return m

    macerator = module("macerator")
    macerator.STORE_RF_MAX = 100000
    macerator.recipes = FakeCollection(
        "macerator", _recipe("minecraft:iron_ore", 1, "minecraft:iron_ingot", 1)
    )

    alloy = module("alloy_furnace")
    alloy.RF_MAX = 150000
    alloy.recipes = FakeCollection(
        "alloy_furnace",
        _recipe("skybluetech:steel_ingot", 2, "skybluetech:steel_block", 1),
    )

    def gen_preset_recipe(power_cost, tick_duration):
        def generate(inputs, outputs):
            return FakeRecipe(inputs, outputs, power_cost, tick_duration)

        return generate

    alloy.gen_preset_recipe = gen_preset_recipe

    redstone = module("redstone_furnace")
    redstone.STORE_RF_MAX = 80000

    magma = module("magma_furnace")
    magma.STORE_RF_MAX = 120000
    magma.recipes = FakeCollection(
        "magma_furnace", _recipe("minecraft:obsidian", 2, "skybluetech:magma", 1)
    )
    magma.magma_factory_recipes = FakeCollection("magma_factory")

    freezer = module("freezer")
    freezer.STORE_RF_MAX = 90000
    freezer.MAX_FLUID_VOLUME = 1000
    freezer_recipes = FakeCollection(
        "freezer", _recipe("minecraft:water_bucket", 1, "minecraft:ice", 1)
    )
    freezer_recipes.recipes_mapping = {0: freezer_recipes._recipes[0]}
    freezer.recipes = freezer_recipes

    # 补充机器（只跑进阶一档）：这里给最小假集合，具体缩放断言在 test_extra_machines.py
    cond = module("fluid_condenser")
    cond.STORE_RF_MAX = 8800
    cond.MAX_FLUID_VOLUME = 1000
    cond.recipes = FakeCollection("fluid_condenser")

    comp = module("compressor")
    comp.STORE_RF_MAX = 8800
    comp.recipes = FakeCollection("compressor")

    cent = module("magma_centrifuge")
    cent.STORE_RF_MAX = 8800
    cent.FLUID_SLOT_MAX_VOLUMES = {0: 2000, 1: 500}
    cent.recipes = FakeCollection("magma_centrifuge")

    return alloy


def main():
    alloy = install_fakes()

    from advmachines_scripts.advmachines.common import machine_recipes as mr

    print("== 初始构建 ==")
    mr.BuildAll()
    advanced = mr.GetCollection("advmachines:alloy_furnace_advanced")
    elite = mr.GetCollection("advmachines:alloy_furnace_elite")
    spec = mr.GetCollection("advmachines:alloy_furnace_specialized")
    check(advanced is not None and len(advanced) == 1, "进阶合金炉初始 1 条配方")
    base_cls = list(advanced)[0].__class__
    check(list(advanced)[0].power_cost == 200, "进阶配方耗电已 ×2（实际 %r）"
          % list(advanced)[0].power_cost)

    print("== 模拟第三方后注册 ==")
    # 「更多电力」的写法：直接往前置集合里追加
    third_party = _recipe(
        "sbtmp:amethyst_crystal", 1, "sbtmp:flawless_amethyst", 1,
        power=200, ticks=400,
    )
    alloy.recipes.add_recipe(third_party)

    added = mr.SyncExternal()
    check(len(added) == 3, "三个档位各补 1 条（实际 %d）" % len(added))
    check(len(advanced) == 2, "进阶合金炉现在 2 条")
    check(len(elite) == 2, "高级合金炉现在 2 条")
    check(len(spec) == 2, "专精合金炉现在 2 条")

    print("== 放大与子类 ==")
    new_advanced = list(advanced)[1]
    new_elite = list(elite)[1]
    new_spec = list(spec)[1]
    check(new_advanced.item_inputs[0].count == 2, "进阶输入 ×2（实际 %r）"
          % new_advanced.item_inputs[0].count)
    check(new_elite.item_inputs[0].count == 3, "高级输入 ×3（实际 %r）"
          % new_elite.item_inputs[0].count)
    check(new_spec.item_inputs[0].count == 4, "专精输入 ×4（实际 %r）"
          % new_spec.item_inputs[0].count)
    check(new_advanced.power_cost == 400, "进阶耗电 ×2（实际 %r）"
          % new_advanced.power_cost)
    check(new_advanced.__class__ is base_cls, "进阶新配方复用同一个子类")
    check(new_spec.__class__.__name__ != base_cls.__name__,
          "专精用的不是进阶的子类")
    check(new_spec.__class__.recipe_icon_id == "advmachines:alloy_furnace_specialized",
          "专精子类的 recipe_icon_id 指向自己的方块")

    print("== 幂等 ==")
    again = mr.SyncExternal()
    check(len(again) == 0, "再同步一次不再新增（实际 %d）" % len(again))
    check(len(advanced) == 2, "进阶仍然是 2 条")

    print("== 不污染基础机器 ==")
    check(len(alloy.recipes) == 2, "前置合金炉保持 2 条（我们只读）")
    check(alloy.recipes._recipes[0].item_inputs[0].count == 2,
          "前置配方数量没被我们改过")

    print("== 熔岩炉两套表 ==")
    third_magma = _recipe(
        "minecraft:netherrack", 4, "skybluetech:magma_cream", 1, power=50
    )
    sys.modules[
        "skybluetech_scripts.skybluetech.common.machinery_def.magma_furnace"
    ].magma_factory_recipes.add_recipe(third_magma)
    mr.SyncExternal()
    factory = mr.GetCollection(
        "advmachines:magma_furnace_advanced", "magma_factory_recipes"
    )
    check(factory is not None and len(factory) == 1,
          "岩浆工厂副表也补到了（%r）" % (len(factory) if factory else None))

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
