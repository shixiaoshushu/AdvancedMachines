# coding=utf-8
"""引用完整性自检：资源 / 界面 / 语言 / 配方之间不得出现悬空引用。

覆盖：
    1. 方块 netease:block_container.screen_name 指向的界面命名空间
       必须存在于 resource_pack/ui/_ui_defs.json，且客户端脚本里真的注册了
       同名界面类（machine_ui / capacitor_bank_ui）；
    2. 方块 / 物品的中英文名（tile.* / item.*）双向完整：每个 id 有名字，
       名字不指向不存在的 id；
    3. 物品图标贴图、方块材质贴图（terrain_texture 已登记且 png 存在）、
       自定义几何模型文件存在；
    4. 创造栏分组引用的 id 存在；
    5. 机件加工台配方 / 原版配方里引用的 advmachines:* 与 skybluetech:* 存在。

白名单 import 由 test_import_whitelist.py 单独检查；跨包模块路径由
test_addon_paths.py 检查。
"""
import glob
import io
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

BP = os.path.join(ROOT, "behavior_pack")
RP = os.path.join(ROOT, "resource_pack")
ST_ROOT = os.path.join(os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev")

FAILS = []
WARNS = []


def check(ok, msg):
    if ok:
        print("  OK   " + msg)
    else:
        print("  FAIL " + msg)
        FAILS.append(msg)
    return ok


def warn(msg):
    print("  WARN " + msg)
    WARNS.append(msg)


def _load(path):
    return json.load(io.open(path, encoding="utf-8"))


def collect_ids(root):
    blocks = set()
    items = set()
    for path in glob.glob(os.path.join(root, "behavior_pack", "netease_blocks",
                                       "**", "*.json"), recursive=True):
        try:
            data = _load(path)
        except Exception:
            continue
        ident = (data.get("minecraft:block", {}).get("description", {})
                 .get("identifier"))
        if ident:
            blocks.add(ident)
    for path in glob.glob(os.path.join(root, "behavior_pack", "netease_items_beh",
                                       "**", "*.json"), recursive=True):
        try:
            data = _load(path)
        except Exception:
            continue
        ident = (data.get("minecraft:item", {}).get("description", {})
                 .get("identifier"))
        if ident:
            items.add(ident)
    return blocks, items


def registered_screen_bases():
    """客户端脚本实际会注册的界面命名空间（基名）。

    machine_ui 走 UI_SPECS × 档位 + LINE_UI_BASE（基础合金炉界面）；
    电容库走 capacitor_bank_ui 的 UI_KEY*。
    """
    bases = set()
    machine_src = io.open(
        os.path.join(BP, "advmachines_scripts", "advmachines", "client",
                     "machine_ui.py"),
        encoding="utf-8",
    ).read()
    slots_src = io.open(
        os.path.join(BP, "advmachines_scripts", "advmachines", "common",
                     "machine_slots.py"),
        encoding="utf-8",
    ).read()
    single = set()
    m = re.search(r"^SINGLE_TIER\s*=\s*(\(.*?\))", slots_src, re.M | re.S)
    if m:
        single = set(re.findall(r'"([a-z0-9_]+)"', m.group(1)))
    # UI_SPECS = (("Base", "machine_key", ...), ...)
    for base_name, machine_key in re.findall(
        r'\(\s*"([A-Za-z0-9]+)",\s*"([a-z0-9_]+)"', machine_src
    ):
        if base_name.startswith("AdvMachines"):
            tiers = ("advanced",) if machine_key in single else (
                "advanced", "elite", "specialized"
            )
            for tier in tiers:
                bases.add("%s_%s" % (base_name, tier))
    lm = re.search(r'^LINE_UI_BASE\s*=\s*"([^"]+)"', machine_src, re.M)
    if lm:
        bases.add(lm.group(1))
    cap_src = ""
    for rel in (os.path.join("client", "capacitor_bank_ui.py"),
                os.path.join("common", "capacitor_bank_def.py")):
        path = os.path.join(BP, "advmachines_scripts", "advmachines", rel)
        if os.path.isfile(path):
            cap_src += io.open(path, encoding="utf-8").read()
    # 电容库三界面：UI_NAME* 常量 + ".main"（注册处拼出来的，直接扫常量值）
    for name in re.findall(r'"(AdvMachinesCapacitorBank[A-Za-z]*UI)(?:\.main)?"',
                           cap_src):
        bases.add(name)
    return bases


def main():
    if not os.path.isdir(ST_ROOT):
        warn("缺少前置目录 %s：无法核对 skybluetech:* 引用" % ST_ROOT)

    ours_blocks, ours_items = collect_ids(os.path.join(ROOT, "AdvancedMachines")
                                          if os.path.basename(ROOT) != "AdvancedMachines"
                                          else ROOT)
    if os.path.basename(ROOT) != "AdvancedMachines" and os.path.isdir(
        os.path.join(ROOT, "AdvancedMachines", "behavior_pack")
    ):
        ours_blocks, ours_items = collect_ids(
            os.path.join(ROOT, "AdvancedMachines")
        )
    if os.path.isdir(ST_ROOT):
        pre_blocks, pre_items = collect_ids(ST_ROOT)
    else:
        pre_blocks, pre_items = set(), set()

    def id_exists(ident):
        if ident.startswith("advmachines:"):
            return ident in ours_blocks or ident in ours_items
        if ident.startswith("skybluetech:"):
            return (not os.path.isdir(ST_ROOT)) or ident in pre_blocks or ident in pre_items
        if ident.startswith("minecraft:"):
            return True
        return False

    print("== 界面引用：screen_name -> ui_defs -> 客户端注册 ==")
    ui_defs = set(
        name.replace("ui/", "").replace(".json", "")
        for name in _load(os.path.join(RP, "ui", "_ui_defs.json"))["ui_defs"]
    )
    ui_files = set(
        os.path.splitext(os.path.basename(p))[0]
        for p in glob.glob(os.path.join(RP, "ui", "*.json"))
        if not os.path.basename(p).startswith("_")
    )
    check(ui_defs <= ui_files, "ui_defs 里登记的文件都存在（缺 %s）"
          % sorted(ui_defs - ui_files))
    check(ui_files <= ui_defs, "ui 目录里的界面文件都已登记（漏 %s）"
          % sorted(ui_files - ui_defs))

    registered = registered_screen_bases()
    referenced = set()
    for path in glob.glob(os.path.join(BP, "netease_blocks", "**", "*.json"),
                          recursive=True):
        data = _load(path)
        comp = data.get("minecraft:block", {}).get("components", {})
        screen = (comp.get("netease:block_container") or {}).get("screen_name")
        if not screen:
            continue
        base_name = screen.split(".")[0]
        referenced.add(base_name)
        check(base_name in ui_defs,
              "%s 的 screen_name %s 对应界面已登记" % (os.path.basename(path), screen))
        check(base_name in registered,
              "%s 的 screen_name %s 在客户端有注册" % (os.path.basename(path), screen))
    check(referenced <= registered,
          "不存在客户端注册了却没人引用的界面（%s）"
          % sorted(registered - referenced))

    print("== 方块容器槽位与界面定义一致 ==")
    for path in glob.glob(os.path.join(BP, "netease_blocks", "**", "*.json"),
                          recursive=True):
        data = _load(path)
        comp = data.get("minecraft:block", {}).get("components", {})
        container = comp.get("netease:block_container")
        screen = (container or {}).get("screen_name")
        if not screen:
            continue
        base_name = screen.split(".")[0]
        ui_path = os.path.join(RP, "ui", base_name + ".json")
        if not os.path.isfile(ui_path):
            continue
        ui = _load(ui_path)
        main = ui.get("main@common.inventory_screen_common") or {}
        upg = [main.get("$upgrade_slot%d" % i) for i in range(4)]
        size = container.get("container_size")
        if upg[0] is None:
            warn("%s 的界面 %s 没有升级槽变量，跳过槽位核对" % (os.path.basename(path), base_name))
            continue
        expect = [int(upg[0]) + i for i in range(4)]
        check(expect == [int(x) for x in upg if x is not None],
              "%s 升级槽连续（%r）" % (base_name, upg))
        check(max(expect) < size,
              "%s 的界面升级槽 %r 都在 container_size=%r 内"
              % (os.path.basename(path), expect, size))

    print("== 语言文件 ==")
    zh_lines = io.open(os.path.join(RP, "texts", "zh_CN.lang"),
                       encoding="utf-8").read().split("\n")
    en_lines = io.open(os.path.join(RP, "texts", "en_US.lang"),
                       encoding="utf-8").read().split("\n")
    zh = dict(line.split("=", 1) for line in zh_lines if "=" in line)
    en = dict(line.split("=", 1) for line in en_lines if "=" in line)
    check(set(zh) == set(en), "中英文 key 集合一致（差 %s）"
          % sorted(set(zh) ^ set(en))[:6])
    miss_zh = ["tile.%s.name" % b for b in ours_blocks if "tile.%s.name" % b not in zh]
    miss_zh += ["item.%s.name" % i for i in ours_items if "item.%s.name" % i not in zh]
    check(not miss_zh, "每个方块/物品都有中文名（缺 %s）" % miss_zh[:6])
    miss_en = ["tile.%s.name" % b for b in ours_blocks if "tile.%s.name" % b not in en]
    miss_en += ["item.%s.name" % i for i in ours_items if "item.%s.name" % i not in en]
    check(not miss_en, "每个方块/物品都有英文名（缺 %s）" % miss_en[:6])
    orphans = []
    for key in zh:
        if key.startswith("tile.") and key.endswith(".name"):
            if key[5:-5] not in ours_blocks:
                orphans.append(key)
        elif key.startswith("item.advmachines:") and key.endswith(".name"):
            if key[5:-5] not in ours_items:
                orphans.append(key)
    check(not orphans, "没有指向已删除方块/物品的名字（%s）" % orphans[:6])

    print("== 贴图与模型 ==")
    item_tex = _load(os.path.join(RP, "textures", "item_texture.json"))["texture_data"]
    bad_icon = []
    for path in glob.glob(os.path.join(BP, "netease_items_beh", "**", "*.json"),
                          recursive=True):
        data = _load(path)
        ident = data["minecraft:item"]["description"]["identifier"]
        # 没有 minecraft:icon 组件时按基岩版默认规则用物品 identifier 查 item_texture
        icon = (data["minecraft:item"].get("components", {})
                .get("minecraft:icon") or {}).get("texture") or ident
        if not icon:
            bad_icon.append((ident, "no-icon"))
            continue
        if icon not in item_tex:
            bad_icon.append((ident, icon))
            continue
        png = os.path.join(RP, item_tex[icon]["textures"] + ".png")
        if not os.path.isfile(png):
            bad_icon.append((ident, png))
    check(not bad_icon, "物品图标齐全（%s）" % bad_icon[:4])

    terrain = _load(os.path.join(RP, "textures", "terrain_texture.json"))["texture_data"]
    bad_tex = []
    geoms = set()
    for path in glob.glob(os.path.join(RP, "models", "**", "*.geo.json"),
                          recursive=True):
        data = _load(path)
        for key in ("minecraft:geometry", "geometry"):
            for g in data.get(key, []) or []:
                if isinstance(g, dict) and g.get("description", {}).get("identifier"):
                    geoms.add(g["description"]["identifier"])
    for path in glob.glob(os.path.join(BP, "netease_blocks", "**", "*.json"),
                          recursive=True):
        data = _load(path)
        comp = data.get("minecraft:block", {}).get("components", {})
        for _face, spec in (comp.get("minecraft:material_instances") or {}).items():
            tex = spec.get("texture")
            if not tex:
                continue
            if tex not in terrain:
                bad_tex.append((os.path.basename(path), tex, "atlas"))
            elif not os.path.isfile(
                os.path.join(RP, terrain[tex]["textures"] + ".png")
            ):
                bad_tex.append((os.path.basename(path), tex, "png"))
        geo = comp.get("minecraft:geometry") or {}
        ident = geo.get("identifier") if isinstance(geo, dict) else None
        if (ident and ident not in geoms
                and not ident.startswith("minecraft:geometry.")):
            bad_tex.append((os.path.basename(path), ident, "geo"))
    check(not bad_tex, "方块材质/模型引用都有实体（%s）" % bad_tex[:4])

    print("== 创造栏分组 ==")
    group = _load(os.path.join(BP, "netease_group", "advmachines_machinery.json"))
    bad_group = []
    for grp in group["groups"]:
        for ident in grp["list"]:
            if not id_exists(ident):
                bad_group.append((grp["group_name"], ident))
    check(not bad_group, "分组条目都指向存在的方块/物品（%s）" % bad_group[:4])

    print("== 配方材料引用 ==")
    station_src = io.open(
        os.path.join(BP, "advmachines_scripts", "advmachines", "common",
                     "workstation_recipes.py"),
        encoding="utf-8",
    ).read()
    refs = set(re.findall(r'"((?:advmachines|skybluetech):[a-z0-9_]+)"', station_src))
    bad_station = sorted(r for r in refs if not id_exists(r))
    check(not bad_station, "加工台配方材料都存在（缺 %s）" % bad_station[:6])

    bad_recipe = []
    for path in glob.glob(os.path.join(BP, "netease_recipes", "**", "*.json"),
                          recursive=True):
        text = io.open(path, encoding="utf-8").read()
        for ident in re.findall(r'"item"\s*:\s*"((?:advmachines|skybluetech):[a-z0-9_]+)"',
                                text):
            if not id_exists(ident):
                bad_recipe.append((os.path.basename(path), ident))
    check(not bad_recipe, "原版配方材料都存在（缺 %s）" % bad_recipe[:6])

    print("== 产线机器基础界面 ==")
    check("AdvMachinesAlloyFurnaceUI" in ui_defs,
          "基础合金炉界面（产线机器 screen_name 目标）已登记")
    check("AdvMachinesAlloyFurnaceUI" in registered,
          "客户端注册了基础合金炉界面类（产线机器可打开）")

    print()
    if WARNS:
        print("WARN: %d 条" % len(WARNS))
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
