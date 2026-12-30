# coding=utf-8
"""升级机器槽位一致性检查：槽位表 <-> 方块 JSON <-> 界面 JSON <-> 服务端类。

四者必须对得上，否则表现是"格子在但放不进/取不出"：
    1. 方块 `container_size` 必须 >= 最大槽位 + 1；
    2. 方块 `screen_name` 必须指向该档位的界面；
    3. 界面里列出的输出格必须正好覆盖该档位的输出槽，不多不少；
    4. 界面 `$upgrade_slot0..3` 必须等于槽位表的升级槽；
    5. 服务端 `machines.py` 注入的槽位来自同一张表（这里只校验表本身与 UI/方块）。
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

SLOTS_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "machine_slots.py",
)
BLOCK_DIR = os.path.join(ROOT, "behavior_pack", "netease_blocks", "machinery")
ST_BLOCK_DIR = os.path.join(
    os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev",
    "behavior_pack", "netease_blocks", "machinery",
)
UI_DIR = os.path.join(ROOT, "resource_pack", "ui")
TIERS = ("advanced", "elite", "specialized")
def tiers_for(machine, single_tier):
    return ("advanced",) if machine in single_tier else TIERS

FAILS = []


def check(ok, message):
    if ok:
        print("  OK   " + message)
    else:
        print("  FAIL " + message)
        FAILS.append(message)


def load_constant(name):
    tree = ast.parse(io.open(SLOTS_FILE, encoding="utf-8").read())
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            if getattr(node.targets[0], "id", "") == name:
                return ast.literal_eval(node.value)
    raise RuntimeError("machine_slots.py 里没有 " + name)


def slots_for(machine, tier, base_slots, output_extra, upgrade_slots):
    base_inputs, base_outputs, base_upgrade = base_slots[machine]
    if base_outputs:
        extra = output_extra[tier]
        first = base_outputs[-1] + 1
        outputs = tuple(base_outputs) + tuple(range(first, first + extra))
        upgrade_start = outputs[-1] + 1
    else:
        outputs = ()
        upgrade_start = base_upgrade
    return {
        "inputs": tuple(base_inputs),
        "outputs": outputs,
        "upgrade_start": upgrade_start,
        "container_size": upgrade_start + upgrade_slots,
    }


def ui_name(machine, tier):
    camel = "".join(part.capitalize() for part in machine.split("_"))
    return "AdvMachines%sUI_%s" % (camel, tier)


def main():
    base_slots = load_constant("BASE_SLOTS")
    output_extra = load_constant("OUTPUT_EXTRA")
    upgrade_slots = load_constant("UPGRADE_SLOTS")
    single_tier = load_constant("SINGLE_TIER")

    print("== 方块 ==")
    for machine in sorted(base_slots):
        for tier in tiers_for(machine, single_tier):
            slots = slots_for(machine, tier, base_slots, output_extra, upgrade_slots)
            block_id = "advmachines:%s_%s" % (machine, tier)
            path = os.path.join(BLOCK_DIR, "advmachines_%s_%s.json" % (machine, tier))
            if not os.path.isfile(path):
                check(False, "%s 方块文件缺失" % block_id)
                continue
            block = json.load(io.open(path, encoding="utf-8"))["minecraft:block"]
            container = block["components"].get("netease:block_container") or {}
            check(
                container.get("container_size") == slots["container_size"],
                "%s container_size=%s 应为 %d"
                % (block_id, container.get("container_size"), slots["container_size"]),
            )
            expect_screen = ui_name(machine, tier) + ".main"
            check(
                container.get("screen_name") == expect_screen,
                "%s screen_name=%s 应为 %s"
                % (block_id, container.get("screen_name"), expect_screen),
            )

    print("== 方块标签（管道接入依赖 tag，尤其 fluid_container） ==")
    for machine in sorted(base_slots):
        st_path = os.path.join(ST_BLOCK_DIR, "skybluetech_%s.json" % machine)
        if not os.path.isfile(st_path):
            continue
        st_comp = json.load(io.open(st_path, encoding="utf-8"))[
            "minecraft:block"
        ]["components"]
        st_tags = set(k for k in st_comp if k.startswith("tag:"))
        for tier in tiers_for(machine, single_tier):
            block_id = "advmachines:%s_%s" % (machine, tier)
            path = os.path.join(BLOCK_DIR, "advmachines_%s_%s.json" % (machine, tier))
            comp = json.load(io.open(path, encoding="utf-8"))[
                "minecraft:block"
            ]["components"]
            tags = set(k for k in comp if k.startswith("tag:"))
            check(
                tags == st_tags | {"tag:advmachines_machine"},
                "%s 标签应与前置一致并带 advmachines_machine（缺 %s / 多 %s）"
                % (block_id, sorted((st_tags | {"tag:advmachines_machine"}) - tags),
                   sorted(tags - (st_tags | {"tag:advmachines_machine"}))),
            )

    print("== 界面 ==")
    for machine in sorted(base_slots):
        for tier in tiers_for(machine, single_tier):
            slots = slots_for(machine, tier, base_slots, output_extra, upgrade_slots)
            name = ui_name(machine, tier)
            path = os.path.join(UI_DIR, name + ".json")
            if not os.path.isfile(path):
                check(False, "%s 界面文件缺失" % name)
                continue
            data = json.load(io.open(path, encoding="utf-8"))
            main_part = data["main@common.inventory_screen_common"]

            check(data.get("namespace") == name, "%s namespace 与文件名一致" % name)
            check(
                main_part.get("$machine_content") == name + ".content",
                "%s $machine_content 指向自身" % name,
            )

            # 收集界面里声明的输出槽索引
            found = []
            for item in data["content"]["controls"]:
                (cname,) = item.keys()
                if cname.startswith("output_slot_"):
                    idx = item[cname]["controls"][0][
                        "slot@netease_container.custom_grid_item"
                    ]["collection_index"]
                    found.append(idx)
            check(
                tuple(sorted(found)) == slots["outputs"],
                "%s 输出格 %s 应为 %s"
                % (name, tuple(sorted(found)), slots["outputs"]),
            )

            upgrade = tuple(
                main_part.get("$upgrade_slot%d" % i) for i in range(upgrade_slots)
            )
            expect = tuple(slots["upgrade_start"] + i for i in range(upgrade_slots))
            check(upgrade == expect, "%s 升级槽 %s 应为 %s" % (name, upgrade, expect))

            # 界面上不能出现落在容器之外的槽位
            all_indices = set(found)
            all_indices.update(i for i in upgrade if isinstance(i, int))
            check(
                max(all_indices) < slots["container_size"],
                "%s 槽位都在容器范围内（%d）" % (name, slots["container_size"]),
            )

    print("== 服务端槽位来源 ==")
    src = io.open(
        os.path.join(ROOT, "behavior_pack", "advmachines_scripts", "advmachines",
                     "server", "machines.py"),
        encoding="utf-8",
    ).read()
    check("machine_slots.SlotsFor" in src, "machines.py 应使用 machine_slots.SlotsFor")
    check(
        "cls.item_output_slots = slots[\"outputs\"]" in src,
        "machines.py 应注入 item_output_slots",
    )
    check(
        "cls.upgrade_slot_start = slots[\"upgrade_start\"]" in src,
        "machines.py 应注入 upgrade_slot_start",
    )

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
