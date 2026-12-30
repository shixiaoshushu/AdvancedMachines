# coding=utf-8
"""机件加工台配方的静态检查（不用启动游戏，也不依赖假前置）。

检查项：
    1. 每条配方 9 个槽位齐全、槽位号 0-8 不重复；
    2. ("raw", id) 的物品必须真实存在（我方物品/方块、前置物品/方块、原版白名单）；
    3. ("const", 名字) 必须在**前置 id_enum 源码**里定义（`Machinery.X` 形式去对应类的
       模块里找），这条是防"常量名写错、运行时才 AttributeError"——这类错误离线自检
       如果只靠手写白名单是抓不到的；
    4. ("tag", 名字) 必须在 tag_enum 源码里定义；
    5. 产物必须是我方的方块；
    6. 能量立方的中心槽必须是"上一级"能量立方（防止有人把链条改回去）。
"""
import ast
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

WS_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "workstation_recipes.py",
)
# 前置源码在工作目录的 内容参考/ 下（不在模组目录里），从 ROOT 往上找
ST_ROOT = os.path.join(
    os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev", "behavior_pack",
    "skybluetech_scripts", "skybluetech",
)
ID_ENUM_DIR = os.path.join(ST_ROOT, "common", "define", "id_enum")
TAG_ENUM_DIR = os.path.join(ST_ROOT, "common", "define", "tag_enum")

FAILS = []


def check(ok, message):
    if ok:
        print("  OK   " + message)
    else:
        print("  FAIL " + message)
        FAILS.append(message)


# ------------------------------------------------------------ 前置常量索引
def _collect_consts(directory):
    """{模块名: {常量名: 值}}，按 `NAME = "..."` 的字面量收集。"""
    table = {}
    if not os.path.isdir(directory):
        return table
    for name in os.listdir(directory):
        if not name.endswith(".py"):
            continue
        path = os.path.join(directory, name)
        src = io.open(path, encoding="utf-8").read()
        consts = dict(re.findall(r'^([A-Z][A-Z0-9_]*)\s*=\s*"([^"]*)"', src, re.M))
        # 类里的常量：class Xxx: 下的 NAME = "..."
        for cls_name, body in re.findall(
            r"^class\s+([A-Za-z_]\w*)[^\n]*:\n((?:[ \t]+.*\n|\s*\n)*)", src, re.M
        ):
            inner = dict(re.findall(r'^\s+([A-Z][A-Z0-9_]*)\s*=\s*"([^"]*)"', body, re.M))
            if inner:
                consts[cls_name] = inner
        table[name[:-3]] = consts
    return table


def _resolve_const(name, id_table):
    """模拟 workstation_recipes._resolve 的取法，返回 (ok, 值或原因)。"""
    parts = name.split(".")
    if len(parts) == 1:
        for module in id_table.values():
            if parts[0] in module and isinstance(module[parts[0]], str):
                return True, module[parts[0]]
        return False, "id_enum 里没有顶层常量 " + parts[0]
    if len(parts) == 2:
        cls, attr = parts
        found_cls = False
        for module in id_table.values():
            if cls in module and isinstance(module[cls], dict):
                found_cls = True
                if attr in module[cls]:
                    return True, module[cls][attr]
        if found_cls:
            return False, "%s 里没有 %s" % (cls, attr)
        return False, "id_enum 里没有类 " + cls
    return False, "常量层级过深: " + name


def _resolve_tag(name, tag_table):
    parts = name.split(".")
    if len(parts) != 2:
        return False, "标签应为 类.成员: " + name
    cls, attr = parts
    for module in tag_table.values():
        if cls in module and isinstance(module[cls], dict) and attr in module[cls]:
            return True, module[cls][attr]
    return False, "tag_enum 里没有 %s.%s" % (cls, attr)


# ------------------------------------------------------------ 本方与前置 id
def _identifiers(pattern, key):
    found = set()
    for path in json_files(pattern):
        try:
            d = json.load(io.open(path, encoding="utf-8"))
        except Exception:
            continue
        ident = d.get(key, {}).get("description", {}).get("identifier")
        if ident:
            found.add(ident)
    return found


def json_files(pattern_root):
    out = []
    for dirpath, _dirs, files in os.walk(pattern_root):
        for name in files:
            if name.endswith(".json"):
                out.append(os.path.join(dirpath, name))
    return out


VANILLA = {
    "minecraft:diamond", "minecraft:gold_ingot", "minecraft:redstone",
    "minecraft:iron_ingot", "minecraft:copper_ingot", "minecraft:piston",
    "minecraft:iron_block", "minecraft:blast_furnace", "minecraft:netherite_ingot",
    "minecraft:glass_pane", "minecraft:redstone_block", "minecraft:glass",
}


def main():
    src = io.open(WS_FILE, encoding="utf-8").read()
    tree = ast.parse(src)
    crafts = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and getattr(node.targets[0], "id", "") == "CRAFTS":
            crafts = ast.literal_eval(node.value)
            break
    if crafts is None:
        print("FAIL 找不到 CRAFTS")
        return 1

    ours_items = _identifiers(
        os.path.join(ROOT, "behavior_pack", "netease_items_beh"), "minecraft:item")
    ours_blocks = _identifiers(
        os.path.join(ROOT, "behavior_pack", "netease_blocks"), "minecraft:block")
    ours = ours_items | ours_blocks

    st_pack = os.path.join(os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev",
                           "behavior_pack")
    st_items = _identifiers(os.path.join(st_pack, "netease_items_beh"), "minecraft:item")
    st_blocks = _identifiers(os.path.join(st_pack, "netease_blocks"), "minecraft:block")
    external = st_items | st_blocks | VANILLA

    id_table = _collect_consts(ID_ENUM_DIR)
    tag_table = _collect_consts(TAG_ENUM_DIR)

    print("== 结构 ==")
    check(len(crafts) == 32, "应有 32 条加工台配方（3 能量立方 + 5 产线 + 15 升级机器 + 9 补充机器），实际 %d" % len(crafts))
    for craft in crafts:
        slots = sorted(craft["cells"])
        label = craft["out"]
        check(slots == list(range(9)), "%s 槽位应为 0-8，实际 %s" % (label, slots))
        out_id = "advmachines:" + label
        check(out_id in ours, "%s 产物已定义" % out_id)

    print("== 材料 ==")
    bad = []
    for craft in crafts:
        for slot, spec in craft["cells"].items():
            kind, name = spec
            if kind == "raw":
                if name not in ours and name not in external:
                    bad.append((craft["out"], slot, name))
            elif kind == "const":
                ok, info = _resolve_const(name, id_table)
                if not ok:
                    bad.append((craft["out"], slot, info))
                elif info not in ours and info not in external:
                    bad.append((craft["out"], slot, info + "（解析出的 id 不存在）"))
            elif kind == "tag":
                ok, info = _resolve_tag(name, tag_table)
                if not ok:
                    bad.append((craft["out"], slot, info))
            else:
                bad.append((craft["out"], slot, "未知类型 " + kind))
    check(not bad, "材料全部可解析%s" % ("" if not bad else "，问题: %r" % (bad,)))

    print("== 能量立方升级链 ==")
    by_out = dict((c["out"], c) for c in crafts)
    chain = (
        ("energy_cube_advanced", "Machinery.ENERGY_CUBE_JUNIOR"),
        ("energy_cube_elite", "advmachines:energy_cube_advanced"),
        ("energy_cube_specialized", "advmachines:energy_cube_elite"),
    )
    for out_name, expected in chain:
        craft = by_out.get(out_name)
        check(craft is not None, "%s 配方存在" % out_name)
        if craft is None:
            continue
        center = craft["cells"].get(4)
        if expected.startswith("advmachines:"):
            ok = center == ("raw", expected)
        else:
            ok = center == ("const", expected)
        check(ok, "%s 中心槽应为上一级 %s，实际 %r" % (out_name, expected, center))

    print("== 升级机器中心槽 ==")
    # 每一档的中心槽必须是"上一级机器"：进阶用前置基础机器，其余用上一档。
    # 这是这轮迁移的核心设计，防止有人改回"另起一台机器"。
    base = ("macerator", "alloy_furnace", "redstone_furnace",
            "magma_furnace", "freezer")
    bad_center = []
    for machine in base:
        for tier, prev in (
            ("advanced", ("raw", "skybluetech:" + machine)),
            ("elite", ("raw", "advmachines:%s_advanced" % machine)),
            ("specialized", ("raw", "advmachines:%s_elite" % machine)),
        ):
            name = "%s_%s" % (machine, tier)
            craft = by_out.get(name)
            center = craft["cells"].get(4) if craft else None
            if center != prev:
                bad_center.append((name, prev, center))
    check(not bad_center, "15 台机器中心槽都是上一级%s"
          % ("" if not bad_center else "：%r" % bad_center[:3]))

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
