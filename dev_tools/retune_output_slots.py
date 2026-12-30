# coding=utf-8
"""把 18 台升级机器的方块容器与界面改成"扩容后的输出槽"版本。

改两处：
    1. `netease:block_container.container_size`：槽位变多，容器必须跟着变大，
       否则放不进新槽（引擎按容器大小裁剪）。
    2. `container.screen_name`：三档现在输出格数不同，各用各的界面。

槽位表的唯一真源是 `common/machine_slots.py`，这里用 ast 读它的常量，
不 import（那个文件在脚本环境里会牵进游戏模块）。
"""
import ast
import io
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

SLOTS_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "machine_slots.py",
)
BLOCK_DIR = os.path.join(ROOT, "behavior_pack", "netease_blocks", "machinery")


def load_spec():
    tree = ast.parse(io.open(SLOTS_FILE, encoding="utf-8").read())
    got = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", "")
            if name in ("BASE_SLOTS", "OUTPUT_EXTRA", "UPGRADE_SLOTS", "SINGLE_TIER"):
                got[name] = ast.literal_eval(node.value)
    return (got["BASE_SLOTS"], got["OUTPUT_EXTRA"], got["UPGRADE_SLOTS"],
            got["SINGLE_TIER"])


def slots_for(base_slots, output_extra, upgrade_slots, machine, tier):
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
        "outputs": outputs,
        "upgrade_start": upgrade_start,
        "container_size": upgrade_start + upgrade_slots,
    }


def main():
    base_slots, output_extra, upgrade_slots, single_tier = load_spec()
    machines = sorted(base_slots)
    tiers = ("advanced", "elite", "specialized")

    changed = 0
    problems = []
    for machine in machines:
        for tier in (("advanced",) if machine in single_tier else tiers):
            path = os.path.join(BLOCK_DIR, "advmachines_%s_%s.json" % (machine, tier))
            if not os.path.isfile(path):
                problems.append("缺文件: " + os.path.basename(path))
                continue
            slots = slots_for(
                base_slots, output_extra, upgrade_slots, machine, tier
            )
            screen = "AdvMachines%sUI_%s.main" % (
                "".join(part.capitalize() for part in machine.split("_")), tier
            )

            data = json.load(io.open(path, encoding="utf-8"))
            block = data["minecraft:block"]
            comps = block["components"]
            container = comps.get("netease:block_container")
            if container is None:
                problems.append("没有 block_container: " + os.path.basename(path))
                continue

            before = (container.get("container_size"), container.get("screen_name"))
            container["container_size"] = slots["container_size"]
            container["screen_name"] = screen

            if (container.get("container_size"), container.get("screen_name")) != before:
                with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                    f.write(json.dumps(data, ensure_ascii=False, indent=4) + "\n")
                changed += 1
            print(
                "%-46s outputs=%-14s upgrade_start=%-2d size=%-2d -> %s"
                % (block["description"]["identifier"], list(slots["outputs"]),
                   slots["upgrade_start"], slots["container_size"], screen)
            )

    print()
    print("updated %d blocks" % changed)
    if problems:
        print("problems:")
        for p in problems:
            print("  " + p)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
