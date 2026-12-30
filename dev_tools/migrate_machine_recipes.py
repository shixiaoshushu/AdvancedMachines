# coding=utf-8
"""把 15 台升级机器的工作台配方迁移到"机件加工台"。

迁移规则（不做设计变更，只换合成载体）：
    * 材料原样搬过去（同样的 9 项，不再加价也不再减价）；
    * 中心槽 4 放**上一级机器**（进阶用前置基础机器），其余 8 项按原顺序
      填 0,1,2,3,5,6,7,8 —— 视觉上就是"旧机器在中间、材料围一圈"；
    * 工具等级/加工次数按档位：进阶 IRON/8、高级 INVAR/16、专精 INVAR/24。

脚本只做两件事：把 CRAFTS 条目写进 workstation_recipes.py，删掉旧的工作台配方。
可重复执行（幂等）：已有的 out 会跳过。
"""
import io
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

RECIPE_DIR = os.path.join(ROOT, "behavior_pack", "netease_recipes", "advmachines")
WS_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "workstation_recipes.py",
)

MACHINES = ("macerator", "alloy_furnace", "redstone_furnace", "magma_furnace", "freezer")
TIERS = (
    ("advanced", "IRON", 8),
    ("elite", "INVAR", 16),
    ("specialized", "INVAR", 24),
)

SLOT_ORDER = (0, 1, 2, 3, 5, 6, 7, 8)  # 围绕中心槽 4

HEADER = """\
    # ================================================================
    # 15 台升级机器的机件加工台配方
    # ================================================================
    # 中心槽（4）放上一级机器，其余 8 项材料围一圈。
    # 材料与原先的工作台配方完全一致，只是换了合成载体 ——
    # 蔚蓝科技所有机器都走机件加工台，附属机器也该在同一套体系里。
"""


def load_workbench(machine, tier):
    path = os.path.join(RECIPE_DIR, "advmachines_%s_%s_craft.json" % (machine, tier))
    if not os.path.isfile(path):
        return None
    data = json.load(io.open(path, encoding="utf-8"))
    for key, value in data.items():
        if key.endswith("recipe_shapeless"):
            return [i["item"] for i in value["ingredients"]]
    return None


def craft_entry(machine, tier, tool, times, items):
    out = "%s_%s" % (machine, tier)
    cells = {4: ("raw", items[0])}
    for slot, item in zip(SLOT_ORDER, items[1:]):
        cells[slot] = ("raw", item)
    lines = [
        "    {",
        '        "out": "%s",' % out,
        '        "wrench": "%s",' % tool,
        '        "pincer": "%s",' % tool,
        '        "times": %d,' % times,
        "        \"cells\": {",
    ]
    for slot in range(9):
        kind, value = cells[slot]
        lines.append(
            '            %d: ("%s", "%s"),' % (slot, kind, value)
        )
    lines += ["        },", "    },"]
    return "\n".join(lines)


def main():
    entries = []
    missing = []
    for machine in MACHINES:
        for tier, tool, times in TIERS:
            items = load_workbench(machine, tier)
            if items is None:
                missing.append("%s_%s" % (machine, tier))
                continue
            if len(items) != 9:
                raise SystemExit("%s_%s 材料数 %d，加工台需要 9 项"
                                 % (machine, tier, len(items)))
            entries.append(craft_entry(machine, tier, tool, times, items))

    src = io.open(WS_FILE, encoding="utf-8").read()
    if '"out": "macerator_advanced"' in src:
        print("workstation_recipes.py 已含机器配方，跳过插入")
    else:
        block = HEADER + "\n".join(entries) + "\n"
        # 插在 CRAFTS 列表的收尾 `]` 之前（它是文件里第一个顶格 `]`）
        idx = src.index("\n]\n")
        src = src[:idx + 1] + block + src[idx + 1:]
        io.open(WS_FILE, "w", encoding="utf-8", newline="\n").write(src)
        print("已插入 %d 条加工台配方" % len(entries))

    removed = 0
    for machine in MACHINES:
        for tier, _tool, _times in TIERS:
            path = os.path.join(
                RECIPE_DIR, "advmachines_%s_%s_craft.json" % (machine, tier)
            )
            if os.path.isfile(path):
                os.remove(path)
                removed += 1
    print("已删除 %d 条工作台配方" % removed)
    if missing:
        print("缺少源配方（未迁移）: %s" % ", ".join(missing))


if __name__ == "__main__":
    main()
