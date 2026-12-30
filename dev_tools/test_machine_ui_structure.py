# coding=utf-8
"""升级机器界面的结构性检查（不启动游戏）。

历次事故都出在"界面 JSON 与前置不一致"：

1. `ring_*` 控件丢掉 `@SkybluePanelLib.status_ring` 继承 → 前置面板框架对它
   调 `asImage()` 反复失败，界面一打开就卡死；
2. 生成时改了 namespace，但没改文件内部的自引用（`$cell_overlay_ref|default:
   "AlloyFurnaceUI.slot_ingot_img"`）→ 引擎报
   `Type not specified (or @-base not found)`，槽位遮罩整个丢失；
3. 输出格用 26x26 而输入格是 18x18 → 看起来"格子过大"，排布还挤在一起。

本脚本把这三类问题都钉成断言，并且校验排版不重叠、不越界。

检查项：
    1. namespace 与文件名一致、`$machine_content` 指向自身；
    2. 文件内所有 `Xxx.yyy` 自引用必须指向本 namespace 且目标确实有定义；
    3. 控件键里的 `@模板` 必须来自已知库；
    4. `ring_*` 必须继承 `status_ring`；
    5. `output_slot*` 必须是容器格子，尺寸等于输入格（18x18）；
    6. 输出格矩形互不重叠、完全落在 panel 内；
    7. `collection_index` 唯一且在容器大小内，且与槽位表一致；
    8. `$upgrade_slot0..3` 与 `common/machine_slots.py` 的槽位表一致；
    9. 界面文件数、`_ui_defs.json` 条目一一对应。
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

UI_DIR = os.path.join(ROOT, "resource_pack", "ui")
SLOTS_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "machine_slots.py",
)

KNOWN_LIBS = ("SkybluePanelLib.", "common_toggles.", "netease_container.",
              "common.", "minecraft.")
TIERS = ("advanced", "elite", "specialized")
MACHINES = (
    ("macerator", "Macerator"),
    ("alloy_furnace", "AlloyFurnace"),
    ("redstone_furnace", "RedstoneFurnace"),
    ("magma_furnace", "MagmaFurnace"),
    ("freezer", "Freezer"),
    ("fluid_condenser", "FluidCondenser"),
    ("compressor", "Compressor"),
    ("magma_centrifuge", "MagmaCentrifuge"),
)


def tiers_for(machine, single_tier):
    return ("advanced",) if machine in single_tier else TIERS
CELL = 18

FAILS = []


def check(ok, message):
    if ok:
        print("  OK   " + message)
    else:
        print("  FAIL " + message)
        FAILS.append(message)


def split_key(key):
    if "@" in key:
        name, template = key.split("@", 1)
        return name, template
    return key, None


def walk_strings(node, out):
    if isinstance(node, dict):
        for v in node.values():
            walk_strings(v, out)
    elif isinstance(node, list):
        for v in node:
            walk_strings(v, out)
    elif isinstance(node, str):
        out.append(node)


REF_RE = re.compile(r"^([A-Za-z_][A-Za-z0-9_]*)\.[A-Za-z0-9_.]+$")


def load_slots():
    tree = ast.parse(io.open(SLOTS_FILE, encoding="utf-8").read())
    got = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", "")
            if name in ("BASE_SLOTS", "OUTPUT_EXTRA", "UPGRADE_SLOTS", "SINGLE_TIER"):
                got[name] = ast.literal_eval(node.value)
    return (got["BASE_SLOTS"], got["OUTPUT_EXTRA"], got["UPGRADE_SLOTS"],
            got["SINGLE_TIER"])


def slots_for(base, extra, upgrade_slots, machine, tier):
    _inputs, outputs, base_upgrade = base[machine]
    if outputs:
        n = extra[tier]
        first = outputs[-1] + 1
        outs = tuple(outputs) + tuple(range(first, first + n))
        upgrade_start = outs[-1] + 1
    else:
        outs = ()
        upgrade_start = base_upgrade
    return {
        "outputs": outs,
        "upgrade_start": upgrade_start,
        "container_size": upgrade_start + upgrade_slots,
    }


def rect(node):
    off = node.get("offset") or [0, 0]
    size = node.get("size") or [0, 0]
    return (float(off[0]), float(off[1]), float(size[0]), float(size[1]))


def overlap(a, b):
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return not (ax + aw <= bx or bx + bw <= ax or ay + ah <= by or by + bh <= ay)


def main():
    base, extra, upgrade_slots, single_tier = load_slots()
    defined = set()

    for machine, camel in MACHINES:
        for tier in tiers_for(machine, single_tier):
            name = "AdvMachines%sUI_%s" % (camel, tier)
            path = os.path.join(UI_DIR, name + ".json")
            print("== %s" % name)
            if not os.path.isfile(path):
                check(False, "界面文件存在")
                continue
            defined.add(name + ".json")

            data = json.load(io.open(path, encoding="utf-8"))
            main_part = data["main@common.inventory_screen_common"]
            expected = slots_for(base, extra, upgrade_slots, machine, tier)

            check(data.get("namespace") == name, "namespace 与文件名一致")
            check(main_part.get("$machine_content") == name + ".content",
                  "$machine_content 指向自身")

            # ---- 自引用
            local_names = set(data.keys()) - {"namespace"}
            strings = []
            walk_strings(data, strings)
            bad_refs = []
            for value in strings:
                m = REF_RE.match(value)
                if not m:
                    continue
                head, rest = m.group(1), value.split(".", 1)[1]
                if any(value.startswith(lib) for lib in KNOWN_LIBS):
                    continue
                if head != name:
                    bad_refs.append(value)
                    continue
                target = rest.split(".")[0]
                if target not in local_names:
                    bad_refs.append(value)
            check(not bad_refs, "自引用都指向本文件已定义的控件%s"
                  % ("" if not bad_refs else "：%r" % bad_refs[:4]))

            # ---- 控件结构
            controls = data["content"]["controls"]
            names, indices, ranges = [], [], []
            bad_lib, bad_ring, bad_output, bad_cell = [], [], [], []
            input_sizes = []

            for item in controls:
                (key,) = item.keys()
                cname, template = split_key(key)
                node = item[key]
                if template is not None and not template.startswith(KNOWN_LIBS):
                    bad_lib.append(key)
                names.append(cname)

                if cname.startswith("ring_"):
                    if template != "SkybluePanelLib.status_ring":
                        bad_ring.append(key)
                    continue

                if cname.startswith("input_slot"):
                    input_sizes.append(node.get("size"))

                if cname.startswith("output_slot"):
                    if node.get("type") != "stack_panel":
                        bad_output.append(key + "(type)")
                        continue
                    if node.get("collection_name") != "netease_container":
                        bad_output.append(key + "(collection)")
                        continue
                    if node.get("size") != [CELL, CELL]:
                        bad_cell.append(key + "(size=%r)" % (node.get("size"),))
                    ranges.append((cname, rect(node)))
                    for child in node.get("controls") or []:
                        (ckey,) = child.keys()
                        _, ctemplate = split_key(ckey)
                        if ctemplate != "netease_container.custom_grid_item":
                            bad_output.append(key + "(slot)")
                        else:
                            indices.append(child[ckey].get("collection_index"))

            check(not bad_lib, "所有 @模板来自已知库%s"
                  % ("" if not bad_lib else "：%r" % bad_lib))
            check(not bad_ring, "ring 控件都继承 status_ring%s"
                  % ("" if not bad_ring else "：%r" % bad_ring))
            check(not bad_output, "output_slot 都是容器格子%s"
                  % ("" if not bad_output else "：%r" % bad_output))
            check(not bad_cell, "输出格统一 %dpx%s"
                  % (CELL, "" if not bad_cell else "：%r" % bad_cell))
            check(all(s == [CELL, CELL] for s in input_sizes),
                  "输入格也是 %dpx" % CELL)

            # ---- 不重叠、不越界
            pairs = []
            for i in range(len(ranges)):
                for j in range(i + 1, len(ranges)):
                    if overlap(ranges[i][1], ranges[j][1]):
                        pairs.append((ranges[i][0], ranges[j][0]))
            check(not pairs, "输出格互不重叠%s"
                  % ("" if not pairs else "：%r" % pairs[:3]))

            panel_w, panel_h = main_part.get("$panel_size", [0, 0])
            out_of_panel = [
                n for n, (x, y, w, h) in ranges
                if x < 0 or y < 0 or x + w > panel_w or y + h > panel_h
            ]
            check(not out_of_panel, "输出格都在面板内（%sx%s）%s"
                  % (panel_w, panel_h,
                     "" if not out_of_panel else "：%r" % out_of_panel))

            # ---- 索引
            dup_names = sorted(n for n in set(names) if names.count(n) > 1)
            check(not dup_names, "控件名唯一%s"
                  % ("" if not dup_names else "：%r" % dup_names))
            dup_idx = sorted(i for i in set(indices) if indices.count(i) > 1)
            check(not dup_idx, "collection_index 不重复%s"
                  % ("" if not dup_idx else "：%r" % dup_idx))
            over = [i for i in indices
                    if not isinstance(i, int) or i < 0 or i >= expected["container_size"]]
            check(not over, "collection_index 都在容器内（%d）%s"
                  % (expected["container_size"], "" if not over else "：%r" % over))
            check(sorted(indices) == list(expected["outputs"]),
                  "输出格索引与槽位表一致 %r" % (expected["outputs"],))

            # ---- 升级槽
            got_upgrade = [main_part.get("$upgrade_slot%d" % i) for i in range(4)]
            want_upgrade = [expected["upgrade_start"] + i
                            for i in range(upgrade_slots)]
            check(got_upgrade == want_upgrade,
                  "$upgrade_slot 与槽位表一致 %r" % (want_upgrade,))

    # ---- 文件与登记表
    print("== 资源包界面清单")
    defs_path = os.path.join(UI_DIR, "_ui_defs.json")
    defs = json.load(io.open(defs_path, encoding="utf-8"))["ui_defs"]
    entries = [os.path.basename(d)[:-5] for d in defs]
    check(len(entries) == len(set(entries)), "_ui_defs 无重复条目")
    missing = [d for d in defs
               if not os.path.isfile(os.path.join(ROOT, "resource_pack", d))]
    check(not missing, "_ui_defs 条目都有对应文件%s"
          % ("" if not missing else "：%r" % missing))
    unregistered = []
    for fname in sorted(os.listdir(UI_DIR)):
        if not fname.endswith(".json") or fname == "_ui_defs.json":
            continue
        if fname[:-5] not in entries:
            unregistered.append(fname)
    check(not unregistered, "资源包里没有未登记的界面%s"
          % ("" if not unregistered else "：%r" % unregistered))
    expected_count = sum(
        len(tiers_for(machine, single_tier)) for machine, _camel in MACHINES
    )
    check(len(defined) == expected_count,
          "%d 份机器界面齐全（实际 %d）" % (expected_count, len(defined)))

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
