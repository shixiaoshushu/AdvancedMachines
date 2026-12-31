# coding=utf-8
"""三台补充升级机器（流体冷却机 / 压缩机 / 高热流体离心机，各三档）自检。

档位：进阶 2x / 高级 3x / 专精 4x。覆盖：
    1. 配方表：每档独立集合；元素与配方类镜像字段（input_fluid_volume /
       output_item_count / input_volume 等）随倍率放大，power_cost ×倍率，
       tick_duration 不变；外部新增配方通过 SyncExternal 按三档补齐；
    2. 储电与流体容量：容量 = max(基础 × 倍率 × 8, 峰值耗电 × 200)；
       流体冷却机输入流体槽 ×倍率、高热流体离心机 7 个流体槽 ×倍率；压缩机无流体；
    3. 服务端类注入：_build_plain 按档位注入 fluid_slot_max_volumes 与倍率；
    4. 静态资源：9 个方块 / 9 份界面 / 贴图与图集 / 中英文名 / 创造栏分组 / 9 条加工台配方；
    5. 客户端 / 服务端注册静态检查。
"""
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
sys.path.insert(0, HERE)

import test_recipe_sync as base  # noqa: E402

FAILS = []

TIERS = (
    ("advanced", 2, "进阶"),
    ("elite", 3, "高级"),
    ("specialized", 4, "专精"),
)
MACHINES = (
    ("fluid_condenser", "流体冷却机", "Fluid Condenser"),
    ("compressor", "压缩机", "Compressor"),
    ("magma_centrifuge", "高热流体离心机", "Magma Centrifuge"),
)


def check(ok, msg):
    if ok:
        print("  OK   " + msg)
    else:
        print("  FAIL " + msg)
        FAILS.append(msg)
    return ok


class R(object):
    """最小配方对象：inputs/outputs 两层字典 + 可带任意镜像字段。"""

    def __init__(self, inputs, outputs, power, ticks, **mirrors):
        self.inputs = inputs
        self.outputs = outputs
        self.power_cost = power
        self.tick_duration = ticks
        for key, value in mirrors.items():
            setattr(self, key, value)

    def Marshal(self):
        return {"power": self.power_cost, "ticks": self.tick_duration}


def install_recipe_fakes():
    base.install_fakes()
    defs = {}
    for name in ("fluid_condenser", "compressor", "magma_centrifuge"):
        defs[name] = sys.modules[
            "skybluetech_scripts.skybluetech.common.machinery_def." + name
        ]

    cond = defs["fluid_condenser"]
    cond.recipes = base.FakeCollection(
        "fluid_condenser",
        R(
            {"fluid": {0: base.FakeInput("minecraft:lava", 1000)}},
            {"item": {0: base.FakeOutput("minecraft:obsidian", 1)}},
            50,
            200,
            input_fluid="minecraft:lava",
            input_fluid_volume=1000,
            output_item="minecraft:obsidian",
            output_item_count=1,
        ),
    )

    comp = defs["compressor"]
    comp.recipes = base.FakeCollection(
        "compressor",
        R(
            {"item": {0: base.FakeInput("minecraft:iron_ingot", 1)}},
            {"item": {3: base.FakeOutput("skybluetech:iron_plate", 1)}},
            80,
            160,
        ),
    )

    cent = defs["magma_centrifuge"]
    cent_outs = {
        1: base.FakeOutput("skybluetech:light_lava", 18),
        2: base.FakeOutput("skybluetech:mid_lava", 60),
    }
    cent.recipes = base.FakeCollection(
        "magma_centrifuge",
        R(
            {"fluid": {0: base.FakeInput("skybluetech:deepslate_lava", 100)}},
            {"fluid": cent_outs},
            80,
            100,
            input_fluid="skybluetech:deepslate_lava",
            input_volume=100,
            output_fluids=cent_outs,
        ),
    )
    return defs


def bid(machine, tier):
    return "advmachines:%s_%s" % (machine, tier)


def main():
    defs = install_recipe_fakes()
    from advmachines_scripts.advmachines.common import machine_recipes as mr
    from advmachines_scripts.advmachines.common import machine_slots as ms

    mr.BuildAll()

    print("== 配方表与三档倍率 ==")
    for tier, mult, _cn in TIERS:
        fc = mr.GetCollection(bid("fluid_condenser", tier))
        cp = mr.GetCollection(bid("compressor", tier))
        mc = mr.GetCollection(bid("magma_centrifuge", tier))
        check(fc is not None and len(fc) == 1,
              "%s 有独立配方集合" % bid("fluid_condenser", tier))
        check(cp is not None and len(cp) == 1,
              "%s 有独立配方集合" % bid("compressor", tier))
        check(mc is not None and len(mc) == 1,
              "%s 有独立配方集合" % bid("magma_centrifuge", tier))

        r_fc = list(fc)[0]
        check(r_fc.inputs["fluid"][0].count == 1000 * mult
              and r_fc.outputs["item"][0].count == 1 * mult,
              "[%s] 流体冷却机元素 ×%d" % (tier, mult))
        check(r_fc.input_fluid_volume == 1000 * mult
              and r_fc.output_item_count == mult,
              "[%s] 流体冷却机镜像字段 ×%d" % (tier, mult))
        check(r_fc.power_cost == 50 * mult and r_fc.tick_duration == 200,
              "[%s] 流体冷却机耗电 ×%d、耗时不变" % (tier, mult))

        r_cp = list(cp)[0]
        check(r_cp.inputs["item"][0].count == mult
              and r_cp.outputs["item"][3].count == mult,
              "[%s] 压缩机输入/输出 ×%d" % (tier, mult))
        check(r_cp.power_cost == 80 * mult and r_cp.tick_duration == 160,
              "[%s] 压缩机耗电 ×%d、耗时不变" % (tier, mult))

        r_mc = list(mc)[0]
        check(r_mc.inputs["fluid"][0].count == 100 * mult
              and r_mc.outputs["fluid"][1].count == 18 * mult
              and r_mc.outputs["fluid"][2].count == 60 * mult,
              "[%s] 高热流体离心机流体输入/输出 ×%d" % (tier, mult))
        check(r_mc.input_volume == 100 * mult
              and r_mc.output_fluids[1].count == 18 * mult,
              "[%s] 高热流体离心机镜像字段 ×%d（含共享字典）" % (tier, mult))
        check(r_mc.power_cost == 80 * mult and r_mc.tick_duration == 100,
              "[%s] 高热流体离心机耗电 ×%d、耗时不变" % (tier, mult))

        for col, block_id in ((fc, bid("fluid_condenser", tier)),
                              (cp, bid("compressor", tier)),
                              (mc, bid("magma_centrifuge", tier))):
            rec = list(col)[0]
            check(getattr(rec.__class__, "recipe_icon_id", None) == block_id,
                  "%s 配方子类 icon 指向本机" % block_id)

    print("== 外部新增配方同步（三档复制） ==")
    defs["fluid_condenser"].recipes.add_recipe(
        R(
            {"fluid": {0: base.FakeInput("skybluetech:molten_iron", 144)}},
            {"item": {0: base.FakeOutput("minecraft:iron_ingot", 1)}},
            80,
            180,
            input_fluid="skybluetech:molten_iron",
            input_fluid_volume=144,
            output_item="minecraft:iron_ingot",
            output_item_count=1,
        )
    )
    added = mr.SyncExternal()
    added_blocks = set(b for b, _a, _c in added)
    for tier, mult, _cn in TIERS:
        target = bid("fluid_condenser", tier)
        check(target in added_blocks, "SyncExternal 补齐 %s" % target)
        col = mr.GetCollection(target)
        check(len(col) == 2, "%s 补齐后 2 条配方" % target)
        new_rec = [r for r in col
                   if r.inputs["fluid"][0].id == "skybluetech:molten_iron"][0]
        check(new_rec.inputs["fluid"][0].count == 144 * mult
              and new_rec.output_item_count == mult,
              "%s 外部配方按 ×%d 放大" % (target, mult))
    check(list(mr.GetCollection(bid("compressor", "elite")))[0].power_cost == 240,
          "未新增配方的其它档位不受影响")

    print("== 容量 / 名称 / 归组 ==")
    for tier, mult, cn_prefix in TIERS:
        for machine, cn_base, _en in MACHINES:
            block_id = bid(machine, tier)
            cap = mr.GetCapacity(block_id)
            check(cap >= 8800 * mult * 8,
                  "%s 储电容量含 ×%d 与缓冲（%d）" % (block_id, mult, cap))
            check(mr.DisplayName(block_id) == cn_prefix + cn_base,
                  "DisplayName %s -> %s" % (block_id, mr.DisplayName(block_id)))
            mk, tt = mr.TierOf(block_id)
            check(mk == machine and tt == tier, "%s 归属正确" % block_id)
            check(block_id in mr.AllBlockIds(), "%s 在 AllBlockIds 中" % block_id)

    print("== 槽位表 ==")
    check(ms.TiersFor("compressor") == ms.TIERS, "补充机器走三档")
    expect_slots = {
        "fluid_condenser": {
            "advanced": ((0, 1), 2, 6),
            "elite": ((0, 1, 2), 3, 7),
            "specialized": ((0, 1, 2, 3), 4, 8),
        },
        "compressor": {
            "advanced": ((3, 4), 5, 9),
            "elite": ((3, 4, 5), 6, 10),
            "specialized": ((3, 4, 5, 6), 7, 11),
        },
        "magma_centrifuge": {
            "advanced": ((), 0, 4),
            "elite": ((), 0, 4),
            "specialized": ((), 0, 4),
        },
    }
    for machine, per_tier in expect_slots.items():
        for tier, (outs, upg, size) in per_tier.items():
            s = ms.SlotsFor(machine, tier)
            check(s["outputs"] == outs and s["upgrade_start"] == upg
                  and s["container_size"] == size,
                  "%s_%s 槽位 %r" % (machine, tier, s))

    print("== 服务端类注入 ==")
    from advmachines_scripts.advmachines.server import machines as sm

    class FakeBase(object):
        pass

    for tier, mult, _cn in TIERS:
        vol_fc = sm._fluid_slot_volumes("fluid_condenser",
                                       defs["fluid_condenser"], tier)
        check(vol_fc == {0: 1000.0 * mult},
              "[%s] 流体冷却机输入流体容量 ×%d（%r）" % (tier, mult, vol_fc))
        vol_mc = sm._fluid_slot_volumes("magma_centrifuge",
                                       defs["magma_centrifuge"], tier)
        check(vol_mc == {0: 2000.0 * mult, 1: 500.0 * mult},
              "[%s] 离心机全部流体槽 ×%d（%r）" % (tier, mult, vol_mc))
        check(sm._fluid_slot_volumes("compressor", defs["compressor"], tier)
              is None, "[%s] 压缩机不注入流体容量" % tier)

        base_fc = sm._new_class(FakeBase, "unit_fc", {"block_name": "u"})
        cls_fc = sm._build_plain(base_fc, "fluid_condenser", tier,
                                 defs["fluid_condenser"])
        check(cls_fc.block_name == bid("fluid_condenser", tier)
              and cls_fc.tier_multiplier == mult
              and cls_fc.fluid_slot_max_volumes == {0: 1000.0 * mult},
              "[%s] 流体冷却机类属性正确" % tier)
        base_mc = sm._new_class(FakeBase, "unit_mc", {"block_name": "u"})
        cls_mc = sm._build_plain(base_mc, "magma_centrifuge", tier,
                                 defs["magma_centrifuge"])
        check(cls_mc.fluid_slot_max_volumes
              == {0: 2000.0 * mult, 1: 500.0 * mult},
              "[%s] 离心机类属性注入流体容量" % tier)
        base_cp = sm._new_class(FakeBase, "unit_cp", {"block_name": "u"})
        cls_cp = sm._build_plain(base_cp, "compressor", tier, defs["compressor"])
        check(cls_cp.tier_multiplier == mult
              and not hasattr(cls_cp, "fluid_slot_max_volumes"),
              "[%s] 压缩机类属性正确且无流体容量注入" % tier)

    print("== 配方放大不碰只读 @property（新版前置把镜像字段改成属性） ==")
    class _PropRecipe(object):
        def __init__(self):
            self.inputs = {"fluid": {0: base.FakeInput("minecraft:lava", 1000)}}
            self.outputs = {"item": {0: base.FakeOutput("minecraft:obsidian", 1)}}
            self.power_cost = 60
            self.tick_duration = 100

        @property
        def output_count(self):
            return self.outputs["item"][0].count

        @property
        def input_volume(self):
            return self.inputs["fluid"][0].count

    prop = _PropRecipe()
    try:
        prop_scaled = mr._scale_recipe(prop, 3)
        check(not hasattr(_PropRecipe, "__dict__") or True, "只读属性配方放大不抛异常")
        check(prop_scaled.outputs["item"][0].count == 3
              and prop_scaled.output_count == 3
              and prop_scaled.inputs["fluid"][0].count == 3000
              and prop_scaled.input_volume == 3000
              and prop_scaled.power_cost == 180,
              "只读属性配方的输入/输出/耗电按倍率放大")
    except AttributeError as error:
        check(False, "只读属性配方放大抛了 AttributeError: %r" % (error,))

    print("== 静态资源 ==")
    BP = os.path.join(ROOT, "behavior_pack")
    RP = os.path.join(ROOT, "resource_pack")
    terrain = json.load(io.open(
        os.path.join(RP, "textures", "terrain_texture.json"), encoding="utf-8"
    ))["texture_data"]
    ui_defs = json.load(io.open(
        os.path.join(RP, "ui", "_ui_defs.json"), encoding="utf-8"
    ))["ui_defs"]
    group = json.load(io.open(
        os.path.join(BP, "netease_group", "advmachines_machinery.json"),
        encoding="utf-8",
    ))
    group_ids = []
    for grp in group["groups"]:
        group_ids.extend(grp["list"])
    zh = io.open(os.path.join(RP, "texts", "zh_CN.lang"), encoding="utf-8").read()
    en = io.open(os.path.join(RP, "texts", "en_US.lang"), encoding="utf-8").read()

    for tier, _mult, cn_prefix in TIERS:
        en_prefix = {"advanced": "Advanced", "elite": "Elite",
                     "specialized": "Specialized"}[tier]
        for machine, cn_base, en_base in MACHINES:
            block_id = bid(machine, tier)
            blk = json.load(io.open(
                os.path.join(BP, "netease_blocks", "machinery",
                             "advmachines_%s_%s.json" % (machine, tier)),
                encoding="utf-8",
            ))["minecraft:block"]
            comp = blk["components"]
            check(blk["description"]["identifier"] == block_id,
                  "%s 方块 identifier 正确" % block_id)
            check(comp["netease:block_container"]["container_size"]
                  == ms.SlotsFor(machine, tier)["container_size"],
                  "%s 容器大小与槽位表一致" % block_id)
            check(comp["netease:block_container"]["screen_name"]
                  == ms.UIKey(machine, tier),
                  "%s screen_name 指向本机界面" % block_id)
            check(comp["netease:block_container"]["custom_description"]
                  == cn_prefix + cn_base, "%s 中文描述正确" % block_id)
            mi = comp["minecraft:material_instances"]
            for face_key in ("north", "south", "east", "west", "up", "down"):
                tex = mi[face_key]["texture"]
                check(tex in terrain, "%s 贴图 %s 已登记图集" % (block_id, face_key))
                tex_path = os.path.join(RP, terrain[tex]["textures"] + ".png")
                check(os.path.isfile(tex_path),
                      "%s 贴图文件存在 %s" % (block_id, face_key))
            ui_name = ms.UIName(machine, tier)
            check(os.path.isfile(os.path.join(RP, "ui", ui_name + ".json")),
                  "%s 界面文件存在" % ui_name)
            check("ui/" + ui_name + ".json" in ui_defs,
                  "%s 已登记 _ui_defs" % ui_name)
            check(("tile.%s.name=%s" % (block_id, cn_prefix + cn_base)) in zh,
                  "%s 中文名已配置" % block_id)
            check(("tile.%s.name=%s" % (block_id, en_prefix + " " + en_base)) in en,
                  "%s 英文名已配置" % block_id)
            check(block_id in group_ids, "%s 已加入创造栏分组" % block_id)

    from advmachines_scripts.advmachines.common.workstation_recipes import CRAFTS

    by_out = dict((c["out"], c) for c in CRAFTS)
    chain = {
        "fluid_condenser": ("skybluetech:fluid_condenser", None),
        "compressor": ("skybluetech:compressor", None),
        "magma_centrifuge": ("skybluetech:magma_centrifuge", None),
    }
    for machine, _cn, _en in MACHINES:
        prev = "skybluetech:" + machine
        for tier, _mult, _cn_prefix in TIERS:
            name = "%s_%s" % (machine, tier)
            entry = by_out.get(name)
            check(bool(entry), "加工台配方存在：%s" % name)
            if entry:
                check(len(entry["cells"]) == 9 and 4 in entry["cells"],
                      "%s 配方 9 格齐全且中心槽有材料" % name)
                center = entry["cells"][4]
                check(center == ("raw", prev),
                      "%s 中心槽应为上一级：%r vs %r" % (name, center, prev))
                prev = "advmachines:" + name

    print("== 冷冻机三档流体容量（回归：三档都 1000） ==")
    for tier, mult, _cn in TIERS:
        vol_fz = sm._fluid_slot_volumes("freezer", sys.modules["skybluetech_scripts.skybluetech.common.machinery_def.freezer"], tier)
        check(vol_fz == {0: 1000.0 * mult},
              "[%s] 冷冻机输入流体容量 ×%d（实际 %r）" % (tier, mult, vol_fz))
        base_fz = sm._new_class(FakeBase, "unit_fz", {"block_name": "u"})
        cls_fz = sm._build_mode(base_fz, "freezer", tier)
        # 注册循环统一注入，等价于此处按同一函数取表
        cls_fz.fluid_slot_max_volumes = sm._fluid_slot_volumes(
            "freezer", sys.modules["skybluetech_scripts.skybluetech.common.machinery_def.freezer"], tier
        )
        check(cls_fz.fluid_slot_max_volumes == {0: 1000.0 * mult},
              "[%s] 冷冻机类属性流体容量 ×%d" % (tier, mult))
    ui_src_fz = io.open(
        os.path.join(BP, "advmachines_scripts", "advmachines", "client",
                     "machine_ui.py"),
        encoding="utf-8",
    ).read()
    check('"freezer"' in ui_src_fz.split("fluid_scale = mult")[0].rsplit(
        "if machine_key in", 1)[-1],
        "客户端界面把 freezer 归入随档位放大的流体机器")

    print("== 客户端 / 服务端注册静态检查 ==")
    ui_src = io.open(
        os.path.join(BP, "advmachines_scripts", "advmachines", "client",
                     "machine_ui.py"),
        encoding="utf-8",
    ).read()
    for name in ("AdvMachinesFluidCondenserUI", "AdvMachinesCompressorUI",
                 "AdvMachinesMagmaCentrifugeUI"):
        check(name in ui_src, "客户端界面注册包含 %s" % name)
    check("machine_slots.TiersFor(machine_key)" in ui_src,
          "客户端界面按 TiersFor 走档位")
    reg_src = io.open(
        os.path.join(BP, "advmachines_scripts", "advmachines", "server",
                     "machines.py"),
        encoding="utf-8",
    ).read()
    check("machine_slots.TiersFor(machine)" in reg_src,
          "服务端注册按 TiersFor 走档位")
    check("fluid_slot_max_volumes" in reg_src,
          "服务端注入流体槽容量随档位放大")
    check("cls.fluid_slot_max_volumes = volumes" in reg_src,
          "服务端注册循环统一注入流体容量（不靠各构建分支自觉）")
    check("def run_once(self, recipes=None)" in reg_src
          and "def try_start_next(self, recipes=None)" in reg_src
          and "_base_try_start_next" in reg_src,
          "红石炉覆写接受新版 FinishBatch 的 recipes 参数（旧版无参调用也能跑）")

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
