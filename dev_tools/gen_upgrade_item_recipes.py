# -*- coding: utf-8 -*-
"""升级物品的配方生成器。

背景：5 个升级物品（升级框架 / 注入升级框架 / 高级升级核心 / 奇点升级核心 /
升级模块）此前只有物品定义和创造栏入口，**没有任何合成配方**，而 15 台升级机器
的配方都要用其中 3 个做材料 —— 生存模式下整套升级机器无法获得。

成本口径（参考前置同类部件）：
    * 机体框架 = 锡锭 x4 + 铁锭 x4 + 红石通量核心
    * 高级电路 = 基础电路 + 金板 x2 + 银板 + 铜棒 x4
    * 蔚蓝核心 = 钻石 x4 + 红石通量核心 + 轻蔚蓝锭 x4
    升级物品按档位递进：钢/青铜 -> 钛/殷钢/高级电路 -> 铂/轻蔚蓝/蔚蓝核心。

配方形式：部件类用有序合成（与前置部件风格一致），
"注入 / 奇点"这两个由已有升级件再加工的用无序合成。

用法：
    python dev_tools/gen_upgrade_item_recipes.py
"""
from __future__ import print_function

import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新，
# 工程内容放在 AdvancedMachines/ 下）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
OUT_DIR = os.path.join(ROOT, "behavior_pack", "netease_recipes", "advmachines")
NS = "advmachines"

# (文件名后缀, 产物 id, 数量, key, pattern)
SHAPED = (
    (
        "upgrade_frame",
        "advmachines:upgrade_frame",
        2,
        {
            "P": {"item": "skybluetech:steel_plate"},
            "B": {"item": "skybluetech:bronze_ingot"},
            "F": {"item": "skybluetech:machinery_frame"},
        },
        ["P P", "BFB", "P P"],
    ),
    (
        "upgrade_core_elite",
        "advmachines:upgrade_core_elite",
        2,
        {
            "T": {"item": "skybluetech:titanium_ingot"},
            "I": {"item": "skybluetech:invar_ingot"},
            "C": {"item": "skybluetech:control_circuit_advanced"},
        },
        ["TIT", "ICI", "TIT"],
    ),
    (
        "upgrade_module",
        "advmachines:upgrade_module",
        2,
        {
            "P": {"item": "skybluetech:platinum_ingot"},
            "L": {"item": "skybluetech:light_skyblue_ingot"},
            "S": {"item": "skybluetech:skyblue_core"},
        },
        ["PLP", "LSL", "PLP"],
    ),
)

# (文件名后缀, 产物 id, 数量, ingredients)
SHAPELESS = (
    (
        "upgrade_frame_infused",
        "advmachines:upgrade_frame_infused",
        1,
        [
            {"item": "advmachines:upgrade_frame"},
            {"item": "skybluetech:redstoneflux_core"},
            {"item": "skybluetech:control_circuit_basic"},
        ],
    ),
    (
        "upgrade_core_singularity",
        "advmachines:upgrade_core_singularity",
        1,
        [
            {"item": "advmachines:upgrade_core_elite"},
            {"item": "skybluetech:skyblue_core"},
            {"item": "skybluetech:ultraheatinum_ingot"},
            {"item": "skybluetech:control_circuit_professional"},
        ],
    ),
)


def jdump(path, data):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=4))
        f.write("\n")


def _common(suffix):
    return {
        "description": {"identifier": "%s:%s_craft" % (NS, suffix)},
        "tags": ["crafting_table"],
        "unlock": {"context": "AlwaysUnlocked"},
    }


def build():
    count = 0
    for suffix, out_id, amount, key, pattern in SHAPED:
        body = _common(suffix)
        body["key"] = key
        body["pattern"] = pattern
        body["result"] = {"item": out_id, "count": amount}
        jdump(
            os.path.join(OUT_DIR, "%s_%s_craft.json" % (NS, suffix)),
            {"format_version": "1.20.10", "minecraft:recipe_shaped": body},
        )
        count += 1
        print("shaped   ", suffix, "x%d" % amount)

    for suffix, out_id, amount, ingredients in SHAPELESS:
        body = _common(suffix)
        body["ingredients"] = ingredients
        body["result"] = {"item": out_id, "count": amount}
        jdump(
            os.path.join(OUT_DIR, "%s_%s_craft.json" % (NS, suffix)),
            {"format_version": "1.20.10", "minecraft:recipe_shapeless": body},
        )
        count += 1
        print("shapeless", suffix, "x%d" % amount)

    print("recipes: %d" % count)


if __name__ == "__main__":
    build()
