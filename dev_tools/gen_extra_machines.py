# coding=utf-8
"""生成三台补充升级机器（三档：进阶 / 高级 / 专精）的方块 / 贴图 / 语言 / 图集。

三台机器（前置基础机器）：
    fluid_condenser   流体冷却机    （前置：skybluetech:fluid_condenser）
    compressor        压缩机        （前置：skybluetech:compressor）
    magma_centrifuge  高热流体离心机（前置：skybluetech:magma_centrifuge）

档位倍率与现有机器一致：进阶 2x / 高级 3x / 专精 4x。
贴图：侧面 / 顶面 / 底面直接复用同档位通用机体贴图；正面由前置对应机器正面
按档位配色重绘（进阶冰蓝 / 高级青绿+角栓 / 专精紫+金角），保持与现有三档一致。
只生成静态资源；服务端类注册 / 配方集合 / 界面 JSON 由各自脚本与代码负责。
可重复执行（幂等）。
"""
import ast
import io
import json
import os
import shutil

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

BP = os.path.join(ROOT, "behavior_pack")
RP = os.path.join(ROOT, "resource_pack")
ST_ROOT = os.path.join(
    os.path.dirname(ROOT), "内容参考", "SkyblueTech-Mod-dev"
)
ST_BLOCKS = os.path.join(ST_ROOT, "behavior_pack", "netease_blocks", "machinery")
ST_TEX = os.path.join(ST_ROOT, "resource_pack", "textures", "blocks", "machinery")
BLOCK_DIR = os.path.join(BP, "netease_blocks", "machinery")
TEX_DIR = os.path.join(RP, "textures", "blocks", "machinery_tiered")
SLOTS_FILE = os.path.join(
    BP, "advmachines_scripts", "advmachines", "common", "machine_slots.py"
)

# (机器键, 中文基名, 英文基名, 前置方块文件名)
MACHINES = (
    ("fluid_condenser", "流体冷却机", "Fluid Condenser",
     "skybluetech_fluid_condenser"),
    ("compressor", "压缩机", "Compressor",
     "skybluetech_compressor"),
    ("magma_centrifuge", "高热流体离心机", "Magma Centrifuge",
     "skybluetech_magma_centrifuge"),
)

# (档位, 倍率, 中文前缀, 英文前缀, (暗/中/亮强调色), 角栓颜色)
TIERS = (
    ("advanced", 2, "进阶", "Advanced",
     ((60, 80, 100), (110, 140, 168), (168, 196, 220)), None),
    ("elite", 3, "高级", "Elite",
     ((21, 94, 84), (47, 181, 160), (127, 232, 212)), (127, 232, 212)),
    ("specialized", 4, "专精", "Specialized",
     ((62, 31, 118), (155, 92, 240), (226, 184, 255)), (255, 210, 59)),
)
TIER_NAMES = dict((t[0], t) for t in TIERS)


def _camel(key):
    return "".join(part.capitalize() for part in key.split("_"))


def load_slots():
    tree = ast.parse(io.open(SLOTS_FILE, encoding="utf-8").read())
    got = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            name = getattr(node.targets[0], "id", "")
            if name in ("BASE_SLOTS", "OUTPUT_EXTRA", "UPGRADE_SLOTS"):
                got[name] = ast.literal_eval(node.value)
    return got["BASE_SLOTS"], got["OUTPUT_EXTRA"], got["UPGRADE_SLOTS"]


def container_size(machine, tier):
    base_slots, output_extra, upgrade_slots = load_slots()
    _inputs, outputs, base_upgrade = base_slots[machine]
    if outputs:
        extra = output_extra[tier]
        first = outputs[-1] + 1
        outputs = tuple(outputs) + tuple(range(first, first + extra))
        upgrade_start = outputs[-1] + 1
    else:
        upgrade_start = base_upgrade
    return upgrade_start + upgrade_slots


# ------------------------------------------------------------------ 贴图
def _clamp(v, lo, hi):
    return lo if v < lo else (hi if v > hi else v)


def _lerp(a, b, t):
    return tuple(int(round(a[i] + (b[i] - a[i]) * t)) for i in range(3))


WARM_DARK = (158, 46, 8)
WARM_BRIGHT = (255, 178, 58)


def _cool_color(t, palette):
    dark, mid, bright = palette
    if t < 0.5:
        return _lerp(dark, mid, t * 2.0)
    return _lerp(mid, bright, (t - 0.5) * 2.0)


def _tint_gray(gv, tier):
    if tier == "elite" and gv >= 140:
        return (_clamp(gv - 10, 0, 255), _clamp(gv + 2, 0, 255), gv)
    if tier == "specialized" and gv >= 140:
        return (
            _clamp(int(gv * 0.60), 0, 255),
            _clamp(int(gv * 0.57), 0, 255),
            _clamp(int(gv * 0.66), 0, 255),
        )
    return (gv, gv, gv)


def build_front(src_path, machine, tier):
    _name, _mult, _cn, _en, palette, corner = TIER_NAMES[tier]
    src = Image.open(src_path).convert("RGBA")
    out = Image.new("RGBA", (16, 16), (0, 0, 0, 0))
    for y in range(16):
        for x in range(16):
            r, g, b, a = src.getpixel((x, y))
            if a == 0:
                out.putpixel((x, y), (0, 0, 0, 0))
                continue
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            sat = max(r, g, b) - min(r, g, b)
            if sat > 18:
                if r >= b:
                    t = _clamp((lum - 50.0) / 160.0, 0.0, 1.0)
                    cr, cg, cb = _lerp(WARM_DARK, WARM_BRIGHT, t)
                else:
                    t = _clamp((lum - 15.0) / 100.0, 0.0, 1.0)
                    cr, cg, cb = _cool_color(t, palette)
                out.putpixel((x, y), (cr, cg, cb, a))
                continue
            gv = _clamp(int(round(lum * 0.82)), 18, 242)
            if machine == "compressor" and 4 <= x <= 11 and 4 <= y <= 7:
                t = _clamp(0.2 + (lum / 130.0) * 0.7, 0.0, 1.0)
                cr, cg, cb = _cool_color(t, palette)
                out.putpixel((x, y), (cr, cg, cb, a))
                continue
            # 高热流体离心机：热流体带下方的散热槽（第 9~10 行）带档位强调色
            if machine == "magma_centrifuge" and y in (9, 10) and 4 <= x <= 11:
                t = _clamp(0.2 + (lum / 130.0) * 0.7, 0.0, 1.0)
                cr, cg, cb = _cool_color(t, palette)
                out.putpixel((x, y), (cr, cg, cb, a))
                continue
            out.putpixel((x, y), _tint_gray(gv, tier) + (a,))

    # 档位角栓：高级青绿（每角 3 像素），专精金色（每角 2x2）
    if corner is not None:
        mid = palette[1]
        if tier == "elite":
            marks = [
                ((2, 2), corner), ((3, 2), mid), ((2, 3), mid),
                ((13, 2), corner), ((12, 2), mid), ((13, 3), mid),
                ((2, 13), corner), ((3, 13), mid), ((2, 12), mid),
                ((13, 13), corner), ((12, 13), mid), ((13, 12), mid),
            ]
        else:
            marks = []
            for cx, cy in ((2, 2), (12, 2), (2, 12), (12, 12)):
                for dx in (0, 1):
                    for dy in (0, 1):
                        marks.append(((cx + dx, cy + dy), corner))
        for (mx, my), color in marks:
            out.putpixel((mx, my), (color[0], color[1], color[2], 255))
    return out


def generate_textures():
    for machine, _cn, _en, _st in MACHINES:
        for tier in TIERS:
            tier_key = tier[0]
            for face in ("side", "top", "bottom"):
                shutil.copyfile(
                    os.path.join(
                        TEX_DIR,
                        "advmachines_macerator_%s_%s.png" % (tier_key, face),
                    ),
                    os.path.join(
                        TEX_DIR,
                        "advmachines_%s_%s_%s.png" % (machine, tier_key, face),
                    ),
                )
            st_front = os.path.join(ST_TEX, "%s_front.png" % machine)
            img = build_front(st_front, machine, tier_key)
            img.save(
                os.path.join(
                    TEX_DIR,
                    "advmachines_%s_%s_front.png" % (machine, tier_key),
                )
            )


# ------------------------------------------------------------------ 方块
def generate_blocks():
    template = json.load(
        io.open(
            os.path.join(BLOCK_DIR, "advmachines_freezer_advanced.json"),
            encoding="utf-8",
        )
    )
    for machine, cn_base, _en, st_file in MACHINES:
        for tier_key, mult, cn_prefix, _en_prefix, _pal, _corner in TIERS:
            data = json.loads(json.dumps(template))
            block = data["minecraft:block"]
            comp = block["components"]
            desc = block["description"]
            ident = "advmachines:%s_%s" % (machine, tier_key)
            cn_name = cn_prefix + cn_base
            desc["identifier"] = ident
            comp["netease:block_container"]["container_size"] = container_size(
                machine, tier_key
            )
            comp["netease:block_container"]["custom_description"] = cn_name
            comp["netease:block_container"]["screen_name"] = (
                "AdvMachines%sUI_%s.main" % (_camel(machine), tier_key)
            )
            st = json.load(
                io.open(
                    os.path.join(ST_BLOCKS, st_file + ".json"), encoding="utf-8"
                )
            )["minecraft:block"]["components"]
            st_tip = (st.get("netease:custom_tips") or {}).get("value", "")
            comp["netease:custom_tips"]["value"] = (
                st_tip + "\n§7一次处理 §e%d§7 份输入，产出同倍率放大。" % mult
            )
            mi = comp["minecraft:material_instances"]
            for face in ("front", "side", "top", "bottom"):
                key = "north" if face == "front" else {
                    "side": "south", "top": "up", "bottom": "down"
                }[face]
                mi[key] = {
                    "texture": "advmachines:%s_%s_%s" % (machine, tier_key, face)
                }
            mi["east"] = {
                "texture": "advmachines:%s_%s_side" % (machine, tier_key)
            }
            mi["west"] = {
                "texture": "advmachines:%s_%s_side" % (machine, tier_key)
            }
            for key in [k for k in comp if k.startswith("tag:")]:
                del comp[key]
            for key in sorted([k for k in st if k.startswith("tag:")] +
                              ["tag:advmachines_machine"]):
                comp[key] = {}

            path = os.path.join(
                BLOCK_DIR, "advmachines_%s_%s.json" % (machine, tier_key)
            )
            with io.open(path, "w", encoding="utf-8", newline="\n") as f:
                f.write(json.dumps(data, ensure_ascii=False, indent=4) + "\n")


# ------------------------------------------------------------------ 图集
def patch_terrain_texture():
    path = os.path.join(RP, "textures", "terrain_texture.json")
    data = json.load(io.open(path, encoding="utf-8"))
    td = data["texture_data"]
    for machine, _cn, _en, _st in MACHINES:
        for tier in TIERS:
            tier_key = tier[0]
            for face in ("front", "side", "top", "bottom"):
                key = "advmachines:%s_%s_%s" % (machine, tier_key, face)
                td[key] = {
                    "textures": "textures/blocks/machinery_tiered/"
                    "advmachines_%s_%s_%s" % (machine, tier_key, face)
                }
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=4) + "\n")


# ------------------------------------------------------------------ 语言 / 分组
def patch_lang():
    for fname, idx in (("zh_CN.lang", 1), ("en_US.lang", 2)):
        path = os.path.join(RP, "texts", fname)
        lines = [l for l in io.open(path, encoding="utf-8").read().split("\n") if l]
        new = {}
        for machine, cn_base, en_base, _st in MACHINES:
            for tier in TIERS:
                tier_key, _mult, cn_prefix, en_prefix, _pal, _c = tier
                new["tile.advmachines:%s_%s.name" % (machine, tier_key)] = (
                    (cn_prefix + cn_base) if idx == 1
                    else (en_prefix + " " + en_base)
                )
        lines = [l for l in lines if l.split("=", 1)[0] not in new]
        lines.extend("%s=%s" % (k, v) for k, v in sorted(new.items()))
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")


def patch_group():
    path = os.path.join(BP, "netease_group", "advmachines_machinery.json")
    data = json.load(io.open(path, encoding="utf-8"))
    for tier in TIERS:
        tier_key = tier[0]
        group_name = "itemGroup.advmachines.%s" % tier_key
        ids = ["advmachines:%s_%s" % (m[0], tier_key) for m in MACHINES]
        for group in data["groups"]:
            if group.get("group_name") == group_name:
                lst = group["list"]
                for ident in ids:
                    if ident not in lst:
                        lst.append(ident)
                break
    with io.open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(json.dumps(data, ensure_ascii=False, indent=4) + "\n")


def main():
    generate_textures()
    generate_blocks()
    patch_terrain_texture()
    patch_lang()
    patch_group()
    print("extra machines assets generated (3 machines x 3 tiers)")


if __name__ == "__main__":
    main()
