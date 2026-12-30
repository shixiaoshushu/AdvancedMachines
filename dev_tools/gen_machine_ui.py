# coding=utf-8
"""生成 15 份升级机器界面（5 种机器 x 3 档），每档输出格数不同。

设计原则：**外观必须与前置机器一致**。

模板是前置界面的完整副本（`dev_tools/ui_templates/`），生成时只做四件事：

    1. 改 namespace，并把所有 `旧namespace.` 自引用一起改掉；
       （漏掉这一步会让 `slot_ingot_img` 之类的遮罩定义解析不到，
        引擎报 "Type not specified (or @-base not found)"，界面控件缺失）
    2. 删掉原有输出槽与它的提示圈，按档位追加 N 个；
    3. 把 `$upgrade_slot0..3` 挪到扩容后的升级槽位置；
    4. 按需微调 content / panel 尺寸。

格子尺寸统一 **18x18**（= 前置的输入槽、物品栏格），与"正常机器"一致；
原先用 26 的结果是输出格比输入格大一圈，看起来就是"格子过大"。

排版按 3 列网格，两行足够放下专精档的 6 个输出格。
"""
import ast
import copy
import io
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

UI_DIR = os.path.join(ROOT, "resource_pack", "ui")
TEMPLATE_DIR = os.path.join(HERE, "ui_templates")
SLOTS_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "common",
    "machine_slots.py",
)

TIERS = ("advanced", "elite", "specialized")

# 输出格：18x18，步进 18（格子紧贴，与前置输入槽的排布一致）。
# 步进 20 会在格子间留 2px 缝，整体看着松散 —— 前置的槽位就是 18 步进。
CELL = 18
GRID_X = (106, 124, 142)
GRID_Y = (29, 47)

# 机器 -> (模板界面名, content 宽, content 高, panel 宽, panel 高, 列起点)
# 熔岩炉的流体罐占 108..144，输出格只能排在它右侧，所以列起点后移、面板加宽。
LAYOUT = {
    "macerator": ("AdvMachinesMaceratorUI", 164, 72, 178, 184, GRID_X),
    "redstone_furnace": ("AdvMachinesRedstoneFurnaceUI", 164, 72, 178, 184, GRID_X),
    "freezer": ("AdvMachinesFreezerUI", 164, 72, 178, 184, GRID_X),
    "alloy_furnace": ("AdvMachinesAlloyFurnaceUI", 164, 72, 178, 184, GRID_X),
    "magma_furnace": ("AdvMachinesMagmaFurnaceUI", 190, 72, 204, 184,
                      (148, 166)),
    # 补充机器（单档进阶）：流体冷却机（流体罐在左、输出格 2 个）、
    # 压缩机（3 个竖排输入 + 2 个输出）、高热流体离心机（纯流体界面，槽位不变）
    "fluid_condenser": ("AdvMachinesFluidCondenserUI", 164, 72, 178, 184, GRID_X),
    "compressor": ("AdvMachinesCompressorUI", 164, 72, 178, 184, GRID_X),
    "magma_centrifuge": ("AdvMachinesMagmaCentrifugeUI", 162, 72, 176, 184, GRID_X),
}


def load_spec():
    tree = ast.parse(io.open(SLOTS_FILE, encoding="utf-8").read())
    got = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", "")
            if name in ("BASE_SLOTS", "OUTPUT_EXTRA", "UPGRADE_SLOTS",
                        "SINGLE_TIER"):
                got[name] = ast.literal_eval(node.value)
    return (got["BASE_SLOTS"], got["OUTPUT_EXTRA"], got["UPGRADE_SLOTS"],
            got["SINGLE_TIER"])


def tiers_for(machine, single_tier):
    return ("advanced",) if machine in single_tier else TIERS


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


def _output_control(index, x, y):
    return {
        "type": "stack_panel",
        "offset": [x, y],
        "size": [CELL, CELL],
        "collection_name": "netease_container",
        "controls": [
            {
                "slot@netease_container.custom_grid_item": {
                    "collection_index": index,
                    "size": [CELL, CELL],
                    "$cell_image_size": [CELL, CELL],
                }
            }
        ],
        "anchor_from": "top_left",
        "anchor_to": "top_left",
        "layer": 1,
    }


RING_TEMPLATE = "SkybluePanelLib.status_ring"


def _ring_control(x, y):
    # 必须保留 @SkybluePanelLib.status_ring 继承：前置面板框架会把所有 ring_ 开头的
    # 子控件当 image 用（asImage / SetSpriteColor / PlayLoop）。
    return {
        "anchor_from": "top_left",
        "anchor_to": "top_left",
        "offset": [x, y],
        "size": [CELL, CELL],
    }


def _rewrite_namespace(node, old, new):
    """把 JSON 里所有 "旧namespace.xxx" 的引用改成 "新namespace.xxx"。

    前置界面会用 `$cell_overlay_ref|default: "AlloyFurnaceUI.slot_ingot_img"`
    这种自引用指向同文件里定义的小控件。复制界面时 namespace 改了，这些引用
    不改就会失效——引擎报 `Type not specified (or @-base not found)`，
    并且对应的槽位遮罩整个丢失。
    """
    if isinstance(node, dict):
        return {k: _rewrite_namespace(v, old, new) for k, v in node.items()}
    if isinstance(node, list):
        return [_rewrite_namespace(v, old, new) for v in node]
    if isinstance(node, str):
        return node.replace(old + ".", new + ".")
    return node


def build(machine, tier, spec):
    base_slots, output_extra, upgrade_slots, _single_tier = spec
    template_name, content_w, content_h, panel_w, panel_h, columns = LAYOUT[machine]
    slots = slots_for(base_slots, output_extra, upgrade_slots, machine, tier)

    template = json.load(
        io.open(os.path.join(TEMPLATE_DIR, template_name + ".json"), encoding="utf-8")
    )
    data = copy.deepcopy(template)

    ui_name = "%s_%s" % (template_name, tier)
    data["namespace"] = ui_name
    # 先把模板里对自身 namespace 的引用整体改到新名字
    data = _rewrite_namespace(data, template_name, ui_name)

    main = data["main@common.inventory_screen_common"]
    main["$machine_content"] = ui_name + ".content"
    main["$content_size"] = [content_w, content_h]
    main["$panel_size"] = [panel_w, panel_h]
    for i in range(upgrade_slots):
        main["$upgrade_slot%d" % i] = slots["upgrade_start"] + i

    controls = data["content"]["controls"]
    kept = []
    for item in controls:
        (name,) = item.keys()
        if name.startswith("output_slot") or name.startswith("ring_out_output_slot"):
            continue
        kept.append(item)

    insert_at = len(kept)
    for i, item in enumerate(kept):
        if "machine_label" in item:
            insert_at = i
            break

    new_controls = []
    for slot_index, (x, y) in zip(slots["outputs"], _positions(columns, len(slots["outputs"]))):
        new_controls.append(
            {"output_slot_%d" % slot_index: _output_control(slot_index, x, y)}
        )
        new_controls.append(
            {"ring_out_output_slot_%d@%s" % (slot_index, RING_TEMPLATE):
             _ring_control(x, y)}
        )

    data["content"]["controls"] = kept[:insert_at] + new_controls + kept[insert_at:]
    return ui_name, data


def _positions(columns, count):
    """按列铺格：2~3 个排一行，4 个排 2x2，5 个以上按 3 列。

    这样专精档的 4 个输出格是整齐的 2x2，而不是 3+1 的残缺形状。
    """
    if count <= 3:
        per_row = max(1, count)
    elif count == 4:
        per_row = 2
    else:
        per_row = len(columns)
    per_row = min(per_row, len(columns))
    out = []
    for i in range(count):
        row = i // per_row
        col = i % per_row
        out.append((columns[col], GRID_Y[min(row, len(GRID_Y) - 1)]))
    return out


def main():
    spec = load_spec()
    single_tier = spec[3]
    written = []
    for machine in sorted(LAYOUT):
        for tier in tiers_for(machine, single_tier):
            ui_name, data = build(machine, tier, spec)
            path = os.path.join(UI_DIR, ui_name + ".json")
            with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(data, ensure_ascii=False, indent=4) + "\n")
            written.append(ui_name + ".json")

    # 产线机器用的基础（无档位）合金炉界面：不属于任何档位，原样复制模板。
    # 方块 screen_name 写的是 `AdvMachinesAlloyFurnaceUI.main`，之前只生成了
    # 带 `_<tier>` 后缀的界面，这个名字在资源包里不存在（悬空引用）。
    base_name = "AdvMachinesAlloyFurnaceUI"
    base_tpl = json.load(
        io.open(os.path.join(TEMPLATE_DIR, base_name + ".json"), encoding="utf-8")
    )
    if base_tpl.get("namespace") != base_name:
        base_tpl["namespace"] = base_name
    with io.open(os.path.join(UI_DIR, base_name + ".json"), "w",
                 encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(base_tpl, ensure_ascii=False, indent=4) + "\n")
    written.append(base_name + ".json")

    defs_path = os.path.join(UI_DIR, "_ui_defs.json")
    defs = json.load(io.open(defs_path, encoding="utf-8"))
    new_entries = ["ui/" + name for name in written]
    extras = [
        "ui/AdvMachinesCapacitorBankUI.json",
        "ui/AdvMachinesCapacitorBankInputUI.json",
        "ui/AdvMachinesCapacitorBankOutputUI.json",
    ]
    entries = new_entries
    for extra in extras:
        if extra not in entries and os.path.isfile(
            os.path.join(UI_DIR, os.path.basename(extra))
        ):
            entries.append(extra)
    defs["ui_defs"] = entries
    with io.open(defs_path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(defs, ensure_ascii=False, indent=4) + "\n")

    print("generated %d ui files" % len(written))
    print("ui_defs: %d entries" % len(entries))


if __name__ == "__main__":
    main()
