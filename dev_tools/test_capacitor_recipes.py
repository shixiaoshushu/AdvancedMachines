# coding=utf-8
"""电容库四条工作台配方的静态检查 + 平衡性口径。

两条要求被钉成断言，防止以后被改回去：

1. **控制器 / 两个接口的配方必须各含至少 2 个电容库框架。**
   这样"一套能用的结构"（控制器 + 2 框架 + 2 接口）最少要 6 个框架，
   不会只靠钛锭/钢板就把容量拿到手。
2. **框架中心必须是进阶能量立方，一次出 2 块。**
   框架是多放置件，单价必须被"能量设备"托底，而不是堆廉价板材；
   换材料只能更贵，不允许回退（对照上一版：4 钛板 + 4 电容单元）。
3. **单框架 1200 万 RF。** 前置满级电池仓是核心 27 槽 x 10 万 = 270 万，
   单块电池只要「2 锡板 + 1 铜板 + 1 绝缘锡线 + 1 失活红石」，
   电容库的容量溢价必须靠造价而不是廉价材料来体现。

同时校验材料 id 都能在前置 / 本模组 / 原版白名单里解析（自定义方块可以当材料，
前置有 85 条先例）。
"""
import io
import json
import glob
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

RECIPE_DIR = os.path.join(
    ROOT, "behavior_pack", "netease_recipes", "advmachines"
)
DEF_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "capacitor_bank_def.py",
)
ST_PACK = os.path.join(
    os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev", "behavior_pack"
)

FRAME = "advmachines:capacitor_bank_frame"
TIER_BLOCKS = (
    "advmachines:capacitor_bank_controller",
    "advmachines:capacitor_bank_io_input",
    "advmachines:capacitor_bank_io_output",
)
MIN_FRAMES_IN_TIER = 2
EXPECTED_CAPACITY = 12000000

VANILLA = {
    "minecraft:diamond", "minecraft:gold_ingot", "minecraft:redstone",
    "minecraft:iron_ingot", "minecraft:copper_ingot", "minecraft:redstone_block",
    "minecraft:glass", "minecraft:netherite_ingot",
}

FAILS = []


def check(ok, message):
    if ok:
        print("  OK   " + message)
    else:
        print("  FAIL " + message)
        FAILS.append(message)


def identifiers(pattern, key):
    got = set()
    for path in _glob(pattern):
        try:
            d = json.load(io.open(path, encoding="utf-8"))
        except Exception:
            continue
        ident = d.get(key, {}).get("description", {}).get("identifier")
        if ident:
            got.add(ident)
    return got


def _glob(pattern):
    return glob.glob(pattern, recursive=True)


def load_recipe(block_id):
    name = block_id.split(":")[1]
    path = os.path.join(RECIPE_DIR, "advmachines_%s_craft.json" % name)
    if not os.path.isfile(path):
        return None
    data = json.load(io.open(path, encoding="utf-8"))
    for key, value in data.items():
        if key.endswith("recipe_shaped"):
            return value
    return None


def main():
    ours = identifiers(
        os.path.join(ROOT, "behavior_pack", "netease_items_beh", "**", "*.json"),
        "minecraft:item",
    )
    ours |= identifiers(
        os.path.join(ROOT, "behavior_pack", "netease_blocks", "**", "*.json"),
        "minecraft:block",
    )
    external = identifiers(os.path.join(ST_PACK, "netease_items_beh", "**", "*.json"),
                           "minecraft:item")
    external |= identifiers(os.path.join(ST_PACK, "netease_blocks", "**", "*.json"),
                            "minecraft:block")

    print("== 容量口径 ==")
    src = io.open(DEF_FILE, encoding="utf-8").read()
    m = re.search(r"FRAME_CAPACITY\s*=\s*(\d+)", src)
    capacity = int(m.group(1)) if m else 0
    check(capacity == EXPECTED_CAPACITY,
          "单框架容量为 %s（实际 %s）" % (format(EXPECTED_CAPACITY, ","),
                                    format(capacity, ",")))

    print("== 配方存在与结构 ==")
    by_result = {}
    for block_id in ("advmachines:capacitor_bank_frame",) + TIER_BLOCKS:
        recipe = load_recipe(block_id)
        check(recipe is not None, "%s 有工作台配方" % block_id)
        if recipe is None:
            continue
        by_result[block_id] = recipe
        pattern = recipe.get("pattern") or []
        check(len(pattern) == 3 and all(len(row) == 3 for row in pattern),
              "%s 是 3x3 有序配方" % block_id)
        keys = set(recipe.get("key") or {})
        used = set("".join(pattern)) - {" "}
        check(used <= keys, "%s 图案字符都有对应 key" % block_id)

    print("== 材料都能解析 ==")
    bad = []
    for block_id, recipe in by_result.items():
        for char, spec in (recipe.get("key") or {}).items():
            item_id = spec.get("item")
            if not item_id:
                continue
            if item_id not in ours and item_id not in external and item_id not in VANILLA:
                bad.append((block_id, char, item_id))
    check(not bad, "材料 id 全部存在%s" % ("" if not bad else "：%r" % bad))

    print("== 造价门槛：控制器/接口必须含框架 ==")
    for block_id in TIER_BLOCKS:
        recipe = by_result.get(block_id)
        if recipe is None:
            continue
        count = 0
        for row in recipe["pattern"]:
            for char in row:
                if char == " ":
                    continue
                spec = (recipe.get("key") or {}).get(char) or {}
                if spec.get("item") == FRAME:
                    count += 1
        check(count >= MIN_FRAMES_IN_TIER,
              "%s 含 %d 个电容库框架（要求 >= %d）"
              % (block_id, count, MIN_FRAMES_IN_TIER))

    print("== 框架不再是廉价材料 ==")
    frame = by_result.get("advmachines:capacitor_bank_frame")
    if frame is not None:
        frame_items = {
            spec.get("item")
            for spec in (frame.get("key") or {}).values()
        }
        check("skybluetech:steel_ingot" not in frame_items,
              "框架不再用钢锭")
        check("skybluetech:titanium_plate" in frame_items,
              "框架用钛板（比钢高一档）")
        # 中心必须是进阶能量立方：框架的容量靠"塞进去一台能量立方"来托底，
        # 不是靠堆廉价板材。
        pattern = frame.get("pattern") or ["", "", ""]
        center = pattern[1][1] if len(pattern) > 1 and len(pattern[1]) > 1 else " "
        center_item = ((frame.get("key") or {}).get(center) or {}).get("item")
        check(center_item == "advmachines:energy_cube_advanced",
              "框架中心是进阶能量立方（实际 %s）" % center_item)
        result = frame.get("result") or {}
        check(result.get("count") == 2,
              "一次合成出 2 块框架（实际 %s）" % result.get("count"))

    print("== 控制器 / 接口的材料档次 ==")
    tiers = {
        "advmachines:capacitor_bank_controller": (
            "skybluetech:skyblue_core", "skybluetech:control_circuit_professional"),
        "advmachines:capacitor_bank_io_input": (
            "skybluetech:control_circuit_advanced", "skybluetech:redstoneflux_core"),
        "advmachines:capacitor_bank_io_output": (
            "skybluetech:control_circuit_professional", "advmachines:resonance_core"),
    }
    for block_id, required in tiers.items():
        recipe = by_result.get(block_id)
        if recipe is None:
            continue
        items = {
            spec.get("item")
            for spec in (recipe.get("key") or {}).values()
        }
        for item in required:
            check(item in items, "%s 含 %s" % (block_id, item))


    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
