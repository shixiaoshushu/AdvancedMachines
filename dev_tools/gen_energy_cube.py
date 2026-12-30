# -*- coding: utf-8 -*-
"""能量立方与中间产物的资源生成。

做的事：
    1. 三档能量立方方块贴图（32x32）—— 直接取前置的 energy_cube_junior_texture，
       按色相分区重着色：绿色发光条 -> 等级主色，蓝色能量核心 -> 等级核心色，
       红/黄 IO 指示器保持不变（那是输入/输出的功能标识，改了就认不出来了）。
    2. 三个方块定义 JSON —— 复用前置的 geometry.skybluetech.energy_cube 与六个
       io_mode 状态，只换 identifier 与贴图键。
    3. 四个中间产物（能量导管 / 电容单元 / 谐振核心 / 通量稳定器）的 16x16 图标、
       物品定义、贴图键、工作台配方。
    4. 界面定义副本、创造栏分组、语言文件。

用法：
    python dev_tools/gen_energy_cube.py
"""
from __future__ import print_function

import io
import json
import os
import shutil

import numpy as np
from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新，
# 工程内容放在 AdvancedMachines/ 下）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
ST = os.path.join(os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev")

BP = os.path.join(ROOT, "behavior_pack")
RP = os.path.join(ROOT, "resource_pack")

NS = "advmachines"

# ---------------------------------------------------------------- 等级定义
# (tier_key, 中文, 主色, 核心色)
TIERS = (
    ("advanced", "进阶", (133, 147, 168), (176, 205, 236)),
    ("elite", "高级", (63, 208, 176), (140, 240, 222)),
    ("specialized", "专精", (166, 107, 255), (255, 201, 77)),
)

# ---------------------------------------------------------------- 中间产物
# (key, 中文, 英文)
INTERMEDIATES = (
    ("energy_conduit", "能量导管", "Energy Conduit"),
    ("capacitor_cell", "电容单元", "Capacitor Cell"),
    ("resonance_core", "谐振核心", "Resonance Core"),
    ("flux_stabilizer", "通量稳定器", "Flux Stabilizer"),
)


def jdump(path, data):
    d = os.path.dirname(path)
    if d and not os.path.isdir(d):
        os.makedirs(d)
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=4))
        f.write("\n")


def jload(path):
    with io.open(path, encoding="utf-8") as f:
        return json.load(f)


# ================================================================ 1. 贴图
def _recolor(src, main_color, core_color):
    """绿色系 -> 主色，蓝色系 -> 核心色，其余不动。"""
    arr = np.array(src).astype(np.float32)
    r, g, b = arr[:, :, 0], arr[:, :, 1], arr[:, :, 2]
    a = arr[:, :, 3]

    green = (a > 20) & (g > r + 30) & (g > b + 30)
    blue = (a > 20) & (b > r + 30) & (b > 60)

    for mask, target in ((green, main_color), (blue, core_color)):
        if not mask.any():
            continue
        # 用原像素的亮度当强度，保留原有的明暗层次
        v = arr[:, :, :3][mask].max(axis=1) / 255.0
        for ch in range(3):
            arr[:, :, ch][mask] = np.clip(v * target[ch], 0, 255)

    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")


def build_block_textures():
    src_path = os.path.join(
        ST, "resource_pack", "textures", "models", "energy_cube",
        "energy_cube_junior_texture.png",
    )
    src = Image.open(src_path).convert("RGBA")
    out_dir = os.path.join(RP, "textures", "models", "energy_cube")
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)

    for tier, _cn, main_color, core_color in TIERS:
        img = _recolor(src, main_color, core_color)
        path = os.path.join(out_dir, "%s_energy_cube_%s_texture.png" % (NS, tier))
        img.save(path)
        print("texture", os.path.basename(path))


# ================================================================ 2. 中间产物图标
def _px(d, x, y, c):
    if 0 <= x < 16 and 0 <= y < 16:
        d.point((x, y), fill=c)


def _mix(c1, c2, t):
    return tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3)) + (255,)


DARK = (28, 34, 44, 255)
DARK2 = (46, 56, 70, 255)
STEEL = (150, 162, 176, 255)
WHITE = (240, 248, 255, 255)


def icon_conduit():
    """能量导管：竖向金属管 + 中段发光环。"""
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    copper = (196, 122, 70, 255)
    copper_l = (232, 168, 108, 255)
    copper_d = (128, 74, 42, 255)
    glow = (92, 214, 255, 255)

    # 管身
    for y in range(2, 14):
        d.point((5, y), fill=copper_d)
        d.point((6, y), fill=copper)
        d.point((7, y), fill=copper_l)
        d.point((8, y), fill=copper)
        d.point((9, y), fill=copper_d)
    # 接口法兰
    for y in (1, 2, 13, 14):
        for x in range(4, 11):
            if y in (1, 14):
                c = DARK
            elif y == 2:
                c = copper_l
            else:
                c = copper_d
            _px(d, x, y, c)
    # 中段发光环
    for y in range(7, 10):
        for x in range(4, 11):
            d.point((x, y), fill=glow if 5 <= x <= 8 else (58, 150, 200, 255))
    # 高光
    for y in (6, 10):
        d.point((6, y), fill=WHITE)
        d.point((7, y), fill=WHITE)
    return img


def icon_capacitor():
    """电容单元：深色外壳 + 内部储能槽。"""
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    body = (58, 70, 88, 255)
    body_l = (86, 100, 122, 255)

    # 外壳
    d.rounded_rectangle([2, 3, 13, 14], radius=2, fill=body, outline=DARK)
    # 顶部引脚
    for x in (4, 5, 10, 11):
        d.point((x, 1), fill=STEEL)
        d.point((x, 2), fill=STEEL)
    # 储能槽
    for y in range(5, 12):
        for x in range(5, 11):
            d.point((x, y), fill=(30, 96, 150, 255))
    # 电量
    for y in range(8, 12):
        for x in range(5, 11):
            d.point((x, y), fill=(96, 214, 255, 255))
    for y in range(9, 11):
        for x in range(6, 10):
            d.point((x, y), fill=(200, 245, 255, 255))
    # 侧边金属条
    for y in range(4, 14):
        d.point((3, y), fill=body_l)
        d.point((12, y), fill=body_l)
    return img


def icon_resonance():
    """谐振核心：菱形晶体 + 内芯。"""
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    # 菱形外壳
    for y in range(16):
        half = abs(7 - y) // 1
        # 上尖细、下尖细的菱形：|x-7.5| + |y-7.5| <= 6
        for x in range(16):
            dist = abs(x - 7.5) + abs(y - 7.5)
            if dist <= 6.2:
                if dist > 5.2:
                    c = DARK
                elif dist > 4.2:
                    c = (60, 150, 160, 255)
                elif dist > 2.6:
                    c = (86, 206, 214, 255)
                else:
                    c = (198, 250, 255, 255)
                d.point((x, y), fill=c)
    # 高光面：左上受光
    for (x, y) in ((6, 5), (6, 6), (5, 6), (7, 5)):
        d.point((x, y), fill=(230, 255, 255, 255))
    return img


def icon_stabilizer():
    """通量稳定器：八边形环 + 中心金点 + 四角铆钉。"""
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    ring_out = (150, 96, 224, 255)
    ring_in = (96, 58, 156, 255)
    for y in range(16):
        for x in range(16):
            dx, dy = abs(x - 7.5), abs(y - 7.5)
            m = max(dx, dy) + min(dx, dy) * 0.45
            if 5.6 < m <= 6.9:
                d.point((x, y), fill=DARK)
            elif 4.4 < m <= 5.6:
                d.point((x, y), fill=ring_out if (x + y) % 2 == 0 else ring_in)
            elif 3.2 < m <= 4.4:
                d.point((x, y), fill=(22, 26, 36, 255))
    # 中心金点
    for y in range(6, 10):
        for x in range(6, 10):
            d.point((x, y), fill=(255, 201, 77, 255))
    d.point((7, 7), fill=(255, 240, 200, 255))
    d.point((8, 8), fill=(255, 240, 200, 255))
    return img


ICON_BUILDERS = {
    "energy_conduit": icon_conduit,
    "capacitor_cell": icon_capacitor,
    "resonance_core": icon_resonance,
    "flux_stabilizer": icon_stabilizer,
}


def build_item_icons():
    out_dir = os.path.join(RP, "textures", "items", NS)
    if not os.path.isdir(out_dir):
        os.makedirs(out_dir)
    for key, _cn, _en in INTERMEDIATES:
        img = ICON_BUILDERS[key]()
        path = os.path.join(out_dir, "%s_%s.png" % (NS, key))
        img.save(path)
        print("icon", os.path.basename(path))


# ================================================================ 3. 方块模型
# 前置的 energy_cube 是自定义 geo（六个 io_mode 骨块控制面板朝向），不是普通
# 六面方块。直接引用它的 identifier 也能跑，但只要前置改模型 UV，我们的贴图
# 就会整体错位，所以带一份自己的。
GEO_IDENTIFIER = "geometry.advmachines.energy_cube"


def build_geometry():
    src = jload(os.path.join(
        ST, "resource_pack", "models", "blocks", "energy_cube.geo.json",
    ))
    geo = src["minecraft:geometry"][0]
    geo["description"]["identifier"] = GEO_IDENTIFIER
    out = os.path.join(RP, "models", "blocks", "advmachines_energy_cube.geo.json")
    jdump(out, src)
    print("geometry", os.path.basename(out))


# ================================================================ 4. 方块定义


def build_blocks():
    src = jload(os.path.join(
        ST, "behavior_pack", "netease_blocks", "machinery",
        "skybluetech_energy_cube_junior.json",
    ))
    out_dir = os.path.join(BP, "netease_blocks", "machinery")

    capacity_note = {
        "advanced": "§7可以贮存能量，或转接不同的电线线缆。\n§b进阶：§f3 倍于标准能量立方",
        "elite": "§7可以贮存能量，或转接不同的电线线缆。\n§b高级：§f9 倍于标准能量立方",
        "specialized": "§7可以贮存能量，或转接不同的电线线缆。\n§b专精：§f27 倍于标准能量立方",
    }

    for tier, cn, _main, _core in TIERS:
        data = json.loads(json.dumps(src))  # 深拷贝
        block = data["minecraft:block"]
        block["description"]["identifier"] = "%s:energy_cube_%s" % (NS, tier)
        # 前置用的是 skybluetech 分类；附属统一挂在自己的分类下，
        # 否则创造栏的 itemCategory 分组会把它算进前置里
        block["description"]["category"] = NS
        block["components"]["minecraft:material_instances"]["*"]["texture"] = (
            "%s:energy_cube_%s" % (NS, tier)
        )
        block["components"]["minecraft:geometry"]["identifier"] = GEO_IDENTIFIER
        block["components"]["netease:custom_tips"]["value"] = capacity_note[tier]
        jdump(os.path.join(out_dir, "%s_energy_cube_%s.json" % (NS, tier)), data)
        print("block", "%s_energy_cube_%s.json" % (NS, tier))


# ================================================================ 4. 物品与配方
# 中间产物合成：(key, 产出数量, [(物品 id, 数量), ...])
INTERMEDIATE_RECIPES = (
    ("energy_conduit", 4, [
        ("skybluetech:steel_ingot", 2),
        ("minecraft:copper_ingot", 2),
        ("skybluetech:gold_plate", 1),
    ]),
    ("capacitor_cell", 2, [
        ("advmachines:energy_conduit", 3),
        ("minecraft:redstone_block", 1),
        ("skybluetech:steel_plate", 1),
    ]),
    ("resonance_core", 1, [
        ("advmachines:capacitor_cell", 2),
        ("minecraft:diamond", 2),
        ("skybluetech:gold_plate", 2),
        ("advmachines:energy_conduit", 2),
    ]),
    ("flux_stabilizer", 1, [
        ("advmachines:resonance_core", 2),
        ("minecraft:netherite_ingot", 1),
        ("skybluetech:titanium_plate", 2),
        ("advmachines:energy_conduit", 2),
    ]),
)


def build_items_and_recipes():
    items_beh = os.path.join(BP, "netease_items_beh", NS)
    items_res = os.path.join(RP, "netease_items_res")
    recipes = os.path.join(BP, "netease_recipes", NS)

    for key, _cn, _en in INTERMEDIATES:
        ident = "%s:%s" % (NS, key)
        jdump(os.path.join(items_beh, "%s_%s.json" % (NS, key)), {
            "format_version": "1.10",
            "minecraft:item": {
                "components": {},
                "description": {"category": NS, "identifier": ident},
            },
        })
        jdump(os.path.join(items_res, "%s_%s.json" % (NS, key)), {
            "format_version": "1.10",
            "minecraft:item": {
                "components": {"minecraft:icon": ident},
                "description": {"identifier": ident},
            },
        })

    for out_key, count, ings in INTERMEDIATE_RECIPES:
        identifiers = []
        result = {"item": "%s:%s" % (NS, out_key), "count": count}
        for item, n in ings:
            for _ in range(n):
                identifiers.append({"item": item})
        jdump(os.path.join(recipes, "%s_%s_craft.json" % (NS, out_key)), {
            "format_version": "1.20.10",
            "minecraft:recipe_shapeless": {
                "description": {
                    "identifier": "%s:%s_craft" % (NS, out_key),
                },
                "ingredients": identifiers,
                "result": result,
                "tags": ["crafting_table"],
                "unlock": {"context": "AlwaysUnlocked"},
            },
        })
        print("recipe", out_key, len(identifiers), "ingredients")


# ================================================================ 5. 贴图表
def build_texture_maps():
    # 方块贴图
    terrain_path = os.path.join(RP, "textures", "terrain_texture.json")
    terrain = jload(terrain_path)
    td = terrain["texture_data"]
    for tier, _cn, _m, _c in TIERS:
        td["%s:energy_cube_%s" % (NS, tier)] = {
            "textures": "textures/models/energy_cube/%s_energy_cube_%s_texture"
                        % (NS, tier)
        }
    jdump(terrain_path, terrain)

    # 物品贴图
    item_path = os.path.join(RP, "textures", "item_texture.json")
    item = jload(item_path)
    idata = item["texture_data"]
    for key, _cn, _en in INTERMEDIATES:
        idata["%s:%s" % (NS, key)] = {
            "textures": "textures/items/%s/%s_%s" % (NS, NS, key)
        }
    jdump(item_path, item)
    print("texture maps updated")


# ================================================================ 6. 界面
# 界面已改为直接套用前置 EnergyCubeUI，不再生成自己的界面定义。
# 保留原实现备查：
# def build_ui():
#     src_path = os.path.join(ST, "resource_pack", "ui", "EnergyCubeUI.json")
#     raw = io.open(src_path, encoding="utf-8").read()
#     raw = raw.replace('"namespace": "EnergyCubeUI"',
#                       '"namespace": "AdvMachinesEnergyCubeUI"')
#     raw = raw.replace('"EnergyCubeUI.screen_root"',
#                       '"AdvMachinesEnergyCubeUI.screen_root"')
#     out = os.path.join(RP, "ui", "AdvMachinesEnergyCubeUI.json")
#     with io.open(out, "w", encoding="utf-8", newline="\n") as f:
#         f.write(raw)

#     defs_path = os.path.join(RP, "ui", "_ui_defs.json")
#     defs = jload(defs_path)
#     entry = "ui/AdvMachinesEnergyCubeUI.json"
#     if entry not in defs["ui_defs"]:
#         defs["ui_defs"].append(entry)
#         jdump(defs_path, defs)
#     print("ui built")


# # ================================================================ 7. 分组与语言
#

def build_group_and_lang():
    group_path = os.path.join(BP, "netease_group", "advmachines_machinery.json")
    groups = jload(group_path)
    wanted = "itemGroup.advmachines.energy"
    groups["groups"] = [g for g in groups["groups"] if g["group_name"] != wanted]
    groups["groups"].insert(0, {
        "group_name": wanted,
        "icon": "%s:energy_cube_specialized" % NS,
        "list": (
            ["%s:energy_cube_specialized" % NS,
             "%s:energy_cube_elite" % NS,
             "%s:energy_cube_advanced" % NS]
            + ["%s:%s" % (NS, k) for k, _c, _e in INTERMEDIATES]
        ),
    })
    jdump(group_path, groups)

    # 语言
    lines_zh = ["itemGroup.advmachines.energy=能量设备"]
    lines_en = ["itemGroup.advmachines.energy=Energy Devices"]
    zh_names = {"advanced": "进阶能量立方", "elite": "高级能量立方",
                "specialized": "专精能量立方"}
    en_names = {"advanced": "Advanced Energy Cube", "elite": "Elite Energy Cube",
                "specialized": "Specialized Energy Cube"}
    for tier, _cn, _m, _c in TIERS:
        lines_zh.append("tile.%s:energy_cube_%s.name=%s" % (NS, tier, zh_names[tier]))
        lines_en.append("tile.%s:energy_cube_%s.name=%s" % (NS, tier, en_names[tier]))
    for key, cn, en in INTERMEDIATES:
        lines_zh.append("item.%s:%s.name=%s" % (NS, key, cn))
        lines_en.append("item.%s:%s.name=%s" % (NS, key, en))

    for lang, new_lines in (("zh_CN.lang", lines_zh), ("en_US.lang", lines_en)):
        path = os.path.join(RP, "texts", lang)
        with io.open(path, encoding="utf-8") as f:
            existing = [ln for ln in f.read().splitlines() if ln.strip()]
        keys = set(ln.split("=", 1)[0] for ln in existing)
        for ln in new_lines:
            k = ln.split("=", 1)[0]
            if k not in keys:
                existing.append(ln)
        # 排序：表头固定，其余按 key
        head = [ln for ln in existing if ln.startswith(("pack.", "itemCategory."))]
        rest = [ln for ln in existing if ln not in head]
        rest.sort()
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(head + rest) + "\n")
    print("group & lang updated")


def main():
    build_block_textures()
    build_item_icons()
    build_geometry()
    build_blocks()
    build_items_and_recipes()
    build_texture_maps()
    build_group_and_lang()


if __name__ == "__main__":
    main()
