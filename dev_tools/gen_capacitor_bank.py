# -*- coding: utf-8 -*-
"""电容库（Capacitor Bank）资源生成器。

做的事：
    1. 7 张 16x16 贴图（PIL 逐像素）：
       框架带框 / 框架无缝 / 控制器侧 / 控制器正面 / 控制器正面运行态 /
       电力输入口 / 电力输出口。
       美术风格照前置电池仓与基岩熔岩钻：深藏青斜纹底 + 钢蓝渐变边框 +
       四角螺丝；整体压深一档（用户要求深蓝色）。
    2. 连接纹理模型 + 面剔除规则：移植前置
       tools/lib/generate_multiblock_connections.cjs 的"普通外壳"分支
       （中心 x2 / 棱 x12 / 角 x48 共 62 骨组，两张变体切换）。
    3. 4 个方块定义 JSON（连接状态 + bone_visibility + material_instances）。
    4. terrain_texture 贴图键、创造栏分组、双语 lang、4 条工作台有序配方。

用法：
    python dev_tools/gen_capacitor_bank.py
"""
from __future__ import print_function

import importlib.util
import io
import json
import os

from PIL import Image, ImageDraw

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新，
# 工程内容放在 AdvancedMachines/ 下）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
BP = os.path.join(ROOT, "behavior_pack")
RP = os.path.join(ROOT, "resource_pack")

# 数值口径只认 capacitor_bank_def，避免改了容量忘记改方块提示文本。
_DEF_PATH = os.path.join(
    BP, "advmachines_scripts", "advmachines", "common", "capacitor_bank_def.py"
)
_spec = importlib.util.spec_from_file_location("capacitor_bank_def", _DEF_PATH)
_def = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_def)
FRAME_CAPACITY = _def.FRAME_CAPACITY
MIN_FRAMES = _def.MIN_FRAMES
MAX_CONTROLLERS = _def.MAX_CONTROLLERS
UI_KEY_CONTROLLER = _def.UI_KEY
UI_KEY_INPUT = _def.UI_KEY_INPUT
UI_KEY_OUTPUT = _def.UI_KEY_OUTPUT

NS = "advmachines"
FAMILY = "capacitor_bank"
TEX_DIR_REL = "textures/blocks/multiblock/%s" % FAMILY
TEX_DIR = os.path.join(RP, "textures", "blocks", "multiblock", FAMILY)

GEO_ID = "geometry.advmachines.capacitor_bank_connected"
CULLING_ID = "advmachines:culling.capacitor_bank"
CULLING_LAYER = "advmachines:culling_layer.capacitor_bank"

BORDER = 2
END = 16 - BORDER
INNER = 16 - 2 * BORDER

HORIZONTAL = ("north", "east", "south", "west")
VECTORS = {
    "north": (0, 0, -1), "south": (0, 0, 1),
    "east": (1, 0, 0), "west": (-1, 0, 0),
    "up": (0, 1, 0), "down": (0, -1, 0),
}
OPPOSITE = {"north": "south", "south": "north", "east": "west",
            "west": "east", "up": "down", "down": "up"}
FACE_AXES = {
    "north": ("west", "down"), "south": ("east", "down"),
    "east": ("north", "down"), "west": ("south", "down"),
    "up": ("west", "north"), "down": ("west", "south"),
}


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


def tex_id(name):
    return "%s:%s_%s" % (NS, FAMILY, name)


# ================================================================ 1. 贴图
# 深蓝机壳配色（参考基岩熔岩钻 frame，整体压深）
BODY = (34, 44, 68)          # 深藏青底
BODY_DARK = (26, 34, 54)     # 斜纹暗部
BORDER_IN = (84, 106, 146)   # 边框内缘（钢蓝）
BORDER_OUT = (46, 62, 96)    # 边框外缘
SCREW = (14, 18, 28)         # 近黑螺丝
SCREW_HI = (96, 116, 152)    # 螺丝高光

PANEL = (16, 22, 36)         # 控制器屏幕底
PANEL_FRAME = (58, 76, 110)  # 屏幕框
CYAN = (86, 214, 255)        # 电量格主色
CYAN_DARK = (30, 96, 150)    # 电量格暗部
CYAN_HI = (200, 245, 255)    # 电量格高光
RED = (214, 58, 48)
RED_HI = (255, 120, 96)
YELLOW = (255, 196, 64)
YELLOW_HI = (255, 236, 160)
GREEN = (96, 224, 128)
GREEN_DARK = (34, 120, 64)
ORANGE = (255, 150, 50)
PORT_BLUE = (48, 86, 176)    # 输入口环
PORT_BLUE_HI = (96, 140, 224)
PORT_RED = (176, 52, 44)     # 输出口环
PORT_RED_HI = (224, 96, 80)


def _shell_base(with_border):
    """斜纹底 +（可选）渐变边框 + 四角螺丝。"""
    img = Image.new("RGBA", (16, 16), (0, 0, 0, 255))
    d = ImageDraw.Draw(img)
    for y in range(16):
        for x in range(16):
            # 斜向光泽：与前置一致的 (x+y) 周期斜纹
            stripe = ((x + y) % 8) < 2
            c = BODY_DARK if stripe else BODY
            d.point((x, y), fill=c + (255,))
    if with_border:
        for y in range(16):
            for x in range(16):
                ring = min(x, y, 15 - x, 15 - y)
                if ring == 0:
                    d.point((x, y), fill=BORDER_OUT + (255,))
                elif ring == 1:
                    d.point((x, y), fill=BORDER_IN + (255,))
        for (sx, sy) in ((2, 2), (13, 2), (2, 13), (13, 13)):
            d.point((sx, sy), fill=SCREW + (255,))
            d.point((sx, sy - 1), fill=SCREW_HI + (255,))
    return img


def tex_frame():
    return _shell_base(True)


def tex_frame_edgeless():
    return _shell_base(False)


def _controller_front(active):
    img = _shell_base(True)
    d = ImageDraw.Draw(img)
    # 屏幕框 + 屏幕底（x3..12, y3..10）
    for y in range(3, 11):
        for x in range(3, 13):
            edge = x in (3, 12) or y in (3, 10)
            d.point((x, y), fill=(PANEL_FRAME if edge else PANEL) + (255,))
    if active:
        # 运行态：三格青色电量格 + 右侧红黄指示灯
        for i, x0 in enumerate((4, 7, 10)):
            for y in range(5, 9):
                for x in range(x0, x0 + 2):
                    if x0 == 10:
                        c = CYAN_DARK  # 最后一格暗一点，表示未满
                    else:
                        c = CYAN
                    d.point((x, y), fill=c + (255,))
            d.point((x0, 5), fill=CYAN_HI + (255,))
        # 指示灯叠在屏幕右下角外侧
        d.point((11, 9), fill=RED + (255,))
        d.point((12, 9), fill=YELLOW + (255,))
    else:
        # 待机：屏幕暗，只留一格弱电
        for y in range(5, 9):
            for x in range(4, 6):
                d.point((x, y), fill=CYAN_DARK + (255,))
    # 底部两个状态灯（照电池仓控制器：左红右黄）
    for y in range(12, 14):
        for x in range(4, 6):
            d.point((x, y), fill=(RED_HI if (x, y) == (4, 12) else RED) + (255,))
        for x in range(10, 12):
            d.point((x, y), fill=(YELLOW_HI if (x, y) == (10, 12) else YELLOW) + (255,))
    return img


def _port(ring, ring_hi, core, core_hi):
    img = _shell_base(True)
    d = ImageDraw.Draw(img)
    # 中央 6x6 端口：外环 + 内芯（x5..10, y5..10）
    for y in range(5, 11):
        for x in range(5, 11):
            edge = x in (5, 10) or y in (5, 10)
            if edge:
                c = ring_hi if (x + y) % 2 == 0 else ring
            else:
                c = core
            d.point((x, y), fill=c + (255,))
    # 内芯高光
    d.point((6, 6), fill=core_hi + (255,))
    d.point((7, 6), fill=core_hi + (255,))
    return img


def tex_io_input():
    # 输入口：蓝环绿芯（收电）
    return _port(PORT_BLUE, PORT_BLUE_HI, GREEN_DARK, GREEN)


def tex_io_output():
    # 输出口：红环橙芯（放电）
    return _port(PORT_RED, PORT_RED_HI, ORANGE, YELLOW_HI)


TEXTURES = {
    "frame": tex_frame,
    "frame_edgeless": tex_frame_edgeless,
    "controller_side": tex_frame,  # 侧面与框架同图（连接时换无缝）
    "controller_front": lambda: _controller_front(False),
    "controller_front_active": lambda: _controller_front(True),
    "energy_input_interface": tex_io_input,
    "energy_output_interface": tex_io_output,
}


def build_textures():
    if not os.path.isdir(TEX_DIR):
        os.makedirs(TEX_DIR)
    for name, fn in TEXTURES.items():
        img = fn()
        path = os.path.join(TEX_DIR, "%s_%s.png" % (FAMILY, name))
        img.save(path)
        print("texture", os.path.basename(path))


# ================================================================ 2. 连接模型
# 移植 generate_multiblock_connections.cjs 的普通外壳分支（borderWidth=2,
# centerScrews=True）。骨组 <= 64；UV 原位置采样不缩放。
def _patch_cube(face, u, v, width, height, source_u, source_v, region):
    u_dir, v_dir = FACE_AXES[face]
    normal = VECTORS[face]
    u_vec = VECTORS[u_dir]
    v_vec = VECTORS[v_dir]
    points = []
    for (s, t) in ((u, v), (u + width, v + height)):
        pt = []
        for axis in range(3):
            val = (0, 8, 0)[axis] + normal[axis] * 8 \
                + u_vec[axis] * (s - 8) + v_vec[axis] * (t - 8)
            pt.append(-val if axis == 0 else val)
        points.append(pt)
    origin = [min(points[0][a], points[1][a]) for a in range(3)]
    size = [abs(points[0][a] - points[1][a]) for a in range(3)]
    face_material = "front" if face == "north" else "side"
    if region == "edgeless":
        material = "edgeless"
    elif region == "center":
        material = face_material + "_center"
    else:
        material = face_material
    return {
        "origin": origin, "size": size,
        "uv": {face: {"uv": [source_u, source_v],
                      "uv_size": [width, height],
                      "material_instance": material}},
    }


def _matching(requirements):
    def predicate(connected):
        return " && ".join(
            connected(direction) if value else "!" + connected(direction)
            for direction, value in sorted(requirements.items())
        )
    return predicate


def build_connection_groups():
    groups = []  # [(name, predicate, [cubes])]
    index = {}

    def add(name, predicate, face, u, v, w, h, su, sv, region):
        if name not in index:
            index[name] = len(groups)
            groups.append([name, predicate, []])
        groups[index[name]][2].append(
            _patch_cube(face, u, v, w, h, su, sv, region)
        )

    for face in FACE_AXES:
        right, bottom = FACE_AXES[face]
        left = OPPOSITE[right]
        top = OPPOSITE[bottom]
        # 中心：六面共享显隐（joined 用无缝贴图）
        for joined in (False, True):
            def center_pred(connected, joined=joined):
                expr = " || ".join(
                    connected(d)
                    for d in ("north", "east", "south", "west", "up", "down")
                )
                return ("!(" + expr + ")") if not joined else "(" + expr + ")"
            center_patches = (
                (BORDER + 1, BORDER, INNER - 2, INNER),
                (BORDER, BORDER + 1, 1, INNER - 2),
                (END - 1, BORDER + 1, 1, INNER - 2),
            )
            for (u, v, w, h) in center_patches:
                add("center_%s" % ("joined" if joined else "isolated"),
                    center_pred, face, u, v, w, h, u, v,
                    "center" if joined else "bordered")
        # 棱：四条边各 isolated/joined
        for (direction, u, v, w, h) in (
            (left, 0, BORDER, BORDER, INNER),
            (right, END, BORDER, BORDER, INNER),
            (top, BORDER, 0, INNER, BORDER),
            (bottom, BORDER, END, INNER, BORDER),
        ):
            for joined in (False, True):
                add("edge_%s_%s" % (direction, "joined" if joined else "isolated"),
                    _matching({direction: joined}),
                    face, u, v, w, h, u, v,
                    "edgeless" if joined else "bordered")
        # 角：四角 x 两邻接状态组合
        for (u, h_dir) in ((0, left), (END, right)):
            for (v, v_dir) in ((0, top), (END, bottom)):
                for h_joined in (False, True):
                    for v_joined in (False, True):
                        req = {h_dir: h_joined, v_dir: v_joined}
                        name = "corner_" + "_".join(
                            "%s_%s" % (d, "joined" if req[d] else "isolated")
                            for d in sorted(req)
                        )
                        both = h_joined and v_joined
                        su = (BORDER if u == 0 else END - BORDER) \
                            if (h_joined and not v_joined) else u
                        sv = (BORDER if v == 0 else END - BORDER) \
                            if (v_joined and not h_joined) else v
                        add(name, _matching(req), face, u, v, BORDER, BORDER,
                            su, sv, "edgeless" if both else "bordered")
                        # 螺丝：仅当两邻都断开时保留
                        screw_u = BORDER if u == 0 else END - 1
                        screw_v = BORDER if v == 0 else END - 1
                        add(name, _matching(req), face, screw_u, screw_v, 1, 1,
                            screw_u, screw_v,
                            "edgeless" if (h_joined or v_joined) else "bordered")
    if len(groups) > 64:
        raise RuntimeError("bone groups > 64: %d" % len(groups))
    return groups


def _world_connection(direction):
    return "q.block_state('skybluetech:connection_%s')" % direction


def _visibility(groups, controller):
    def connected(direction):
        if not controller or direction in ("up", "down"):
            return _world_connection(direction)
        local = HORIZONTAL.index(direction)
        return "(" + " || ".join(
            "((q.block_state('minecraft:cardinal_direction') == '%s') && %s)"
            % (facing, _world_connection(HORIZONTAL[(local + i) % 4]))
            for i, facing in enumerate(HORIZONTAL)
        ) + ")"
    return dict((name, pred(connected)) for name, pred, _cubes in groups)


def build_geometry_and_culling(groups):
    bones = []
    for name, _pred, cubes in groups:
        bones.append({"name": name, "pivot": [0, 8, 0], "cubes": cubes})
    geo = {
        "format_version": "1.12.0",
        "minecraft:geometry": [{
            "description": {
                "identifier": GEO_ID,
                "texture_width": 16, "texture_height": 16,
                "visible_bounds_width": 2, "visible_bounds_height": 2,
                "visible_bounds_offset": [0, 0.5, 0],
            },
            "bones": bones,
        }],
    }
    jdump(os.path.join(RP, "models", "blocks",
                       "advmachines_capacitor_bank_connected.geo.json"), geo)

    rules = []
    for name, _pred, cubes in groups:
        for i, cube in enumerate(cubes):
            face = list(cube["uv"].keys())[0]
            rules.append({
                "direction": face, "condition": "same_culling_layer",
                "geometry_part": {"bone": name, "cube": i, "face": face},
            })
    culling = {
        "format_version": "1.21.80",
        "minecraft:block_culling_rules": {
            "description": {"identifier": CULLING_ID},
            "rules": rules,
        },
    }
    jdump(os.path.join(RP, "block_culling", "advmachines_capacitor_bank.json"),
          culling)
    print("geometry: %d bone groups, %d culling rules" % (len(groups), len(rules)))


# ================================================================ 3. 方块定义
def _materials(side, front=None):
    front = front or side

    def inst(name):
        return {"texture": tex_id(name), "render_method": "opaque"}

    def center(name):
        return "frame_edgeless" if name in ("frame", "controller_side") else name

    return {
        "*": inst(side), "side": inst(side), "front": inst(front),
        "edgeless": inst("frame_edgeless"),
        "side_center": inst(center(side)),
        "front_center": inst(center(front)),
    }


def _connection_states():
    return dict(
        ("skybluetech:connection_" + d, [False, True])
        for d in ("up", "down", "north", "east", "south", "west")
    )


def _base_components():
    return {
        "minecraft:destructible_by_mining": {"seconds_to_destroy": 3},
        "tag:minecraft:is_pickaxe_item_destructible": {},
        "tag:minecraft:iron_tier_destructible": {},
        "tag:piston_denier": {},
        "netease:block_entity": {},
        "netease:listen_block_remove": {"value": True},
        "netease:neighborchanged_sendto_script": {"value": True},
    }


def _geometry_component(groups, controller):
    return {
        "identifier": GEO_ID,
        "culling": CULLING_ID,
        "culling_layer": CULLING_LAYER,
        "bone_visibility": _visibility(groups, controller),
    }


def build_blocks(groups):
    out_dir = os.path.join(BP, "netease_blocks", "multiblock")

    # ---- 框架 ----
    comp = _base_components()
    comp["minecraft:geometry"] = _geometry_component(groups, False)
    comp["minecraft:material_instances"] = _materials("frame")
    comp["minecraft:item_visual"] = {
        "geometry": "minecraft:geometry.full_block",
        "material_instances": {"*": {"texture": tex_id("frame")}},
    }
    comp["netease:custom_tips"] = {
        "value": "\n§7电容库的储电单元，每块贮存 §f%s RF§7。\n§7与控制器相连后计入结构总容量。"
        % format(FRAME_CAPACITY, ",")
    }
    jdump(os.path.join(out_dir, "%s_capacitor_bank_frame.json" % NS), {
        "format_version": "1.21.90",
        "minecraft:block": {
            "components": comp,
            "description": {
                "category": NS,
                "identifier": "%s:capacitor_bank_frame" % NS,
                "states": _connection_states(),
            },
        },
    })

    # ---- 控制器 ----
    comp = _base_components()
    comp["netease:block_entity"] = {"tick": True}
    comp["minecraft:light_dampening"] = 0
    comp["minecraft:geometry"] = _geometry_component(groups, True)
    comp["minecraft:material_instances"] = _materials(
        "controller_side", "controller_front")
    comp["minecraft:item_visual"] = {
        "geometry": "minecraft:geometry.full_block",
        "material_instances": {
            "*": {"texture": tex_id("controller_side")},
            "south": {"texture": tex_id("controller_front")},
        },
    }
    comp["netease:block_container"] = {
        "container_size": 1,
        "custom_description": "电容库",
        "screen_name": "AdvMachinesCapacitorBankUI.main",
    }
    comp["netease:custom_tips"] = {
        "value": "\n§7电容库多方块结构的控制器。\n§7至少连接 §f%d 个框架§7，只允许 §f%d 个§7控制器。"
        % (MIN_FRAMES, MAX_CONTROLLERS)
    }
    comp["tag:skybluetech_machine"] = {}
    states = _connection_states()
    states["advmachines:active"] = [False, True]
    permutations = [
        {"condition": "q.block_state('advmachines:active')",
         "components": {"minecraft:material_instances": _materials(
             "controller_side", "controller_front_active")}},
        {"condition": "!q.block_state('advmachines:active')",
         "components": {"minecraft:material_instances": _materials(
             "controller_side", "controller_front")}},
    ]
    for facing, rot in (("south", 180), ("north", 0), ("east", -90), ("west", 90)):
        permutations.append({
            "condition": "q.block_state('minecraft:cardinal_direction') == '%s'" % facing,
            "components": {"minecraft:transformation": {"rotation": [0, rot, 0]}},
        })
    jdump(os.path.join(out_dir, "%s_capacitor_bank_controller.json" % NS), {
        "format_version": "1.21.90",
        "minecraft:block": {
            "components": comp,
            "description": {
                "base_block": "netease_container",
                "category": NS,
                "identifier": "%s:capacitor_bank_controller" % NS,
                "traits": {
                    "minecraft:placement_direction": {
                        "enabled_states": ["minecraft:cardinal_direction"],
                        "y_rotation_offset": 180,
                    },
                },
                "states": states,
            },
            "permutations": permutations,
        },
    })

    # ---- 输入 / 输出口 ----
    for suffix, tex, tag, tip in (
        ("io_input", "energy_input_interface", "redstoneflux_accepter",
         "\n§7电容库的§f电力输入口§7，接入电线后向结构充电。\n§7不设单口上限，多放可叠加吞吐。"),
        ("io_output", "energy_output_interface", "redstoneflux_provider",
         "\n§7电容库的§f电力输出口§7，接入电线后向电网放电。\n§7不设单口上限，多放可叠加吞吐。"),
    ):
        comp = _base_components()
        comp["minecraft:light_dampening"] = 0
        comp["minecraft:geometry"] = _geometry_component(groups, False)
        comp["minecraft:material_instances"] = _materials(tex)
        comp["minecraft:item_visual"] = {
            "geometry": "minecraft:geometry.full_block",
            "material_instances": {"*": {"texture": tex_id(tex)}},
        }
        comp["netease:custom_tips"] = {"value": tip}
        comp["tag:%s" % tag] = {}
        comp["tag:redstoneflux_connectable"] = {}
        # 接口各有独立界面（导入/导出开关只影响自己这一路）
        comp["netease:block_container"] = {
            "container_size": 1,
            "custom_description": (
                "电容库电力输入口" if suffix == "io_input" else "电容库电力输出口"
            ),
            "screen_name": (
                UI_KEY_INPUT if suffix == "io_input" else UI_KEY_OUTPUT
            ),
        }
        jdump(os.path.join(out_dir, "%s_capacitor_bank_%s.json" % (NS, suffix)), {
            "format_version": "1.21.90",
            "minecraft:block": {
                "components": comp,
                "description": {
                    "base_block": "netease_container",
                    "category": NS,
                    "identifier": "%s:capacitor_bank_%s" % (NS, suffix),
                    "states": _connection_states(),
                },
            },
        })
    print("blocks: 4 definitions")


# ================================================================ 4. 贴图集 / 分组 / 语言 / 配方
def build_texture_map():
    path = os.path.join(RP, "textures", "terrain_texture.json")
    data = jload(path)
    td = data["texture_data"]
    for name in TEXTURES:
        td[tex_id(name)] = {"textures": "%s/%s_%s" % (TEX_DIR_REL, FAMILY, name)}
    jdump(path, data)
    print("terrain_texture updated")


# ================================================================ 4b. blocks.json
# 前置的 resource_pack/blocks.json 给每个自定义方块都写了条目（声音 + 贴图）。
# 网易引擎部分渲染路径仍会读它，缺条目可能表现为方块贴图"链接不上"。
def build_blocks_json():
    path = os.path.join(RP, "blocks.json")
    data = jload(path) if os.path.isfile(path) else {}
    side = tex_id("controller_side")
    data["%s:capacitor_bank_frame" % NS] = {
        "sound": "stone",
        "textures": tex_id("frame"),
    }
    data["%s:capacitor_bank_io_input" % NS] = {
        "sound": "stone",
        "textures": tex_id("energy_input_interface"),
    }
    data["%s:capacitor_bank_io_output" % NS] = {
        "sound": "stone",
        "textures": tex_id("energy_output_interface"),
    }
    data["%s:capacitor_bank_controller" % NS] = {
        "sound": "stone",
        "textures": {
            "down": side,
            "up": side,
            "north": side,
            "south": tex_id("controller_front"),
            "west": side,
            "east": side,
        },
    }
    jdump(path, data)
    print("blocks.json: 4 entries")


def build_group_and_lang():
    group_path = os.path.join(BP, "netease_group", "advmachines_machinery.json")
    groups = jload(group_path)
    wanted = "itemGroup.advmachines.capacitor_bank"
    groups["groups"] = [g for g in groups["groups"] if g["group_name"] != wanted]
    groups["groups"].insert(0, {
        "group_name": wanted,
        "icon": "%s:capacitor_bank_controller" % NS,
        "list": [
            "%s:capacitor_bank_controller" % NS,
            "%s:capacitor_bank_frame" % NS,
            "%s:capacitor_bank_io_input" % NS,
            "%s:capacitor_bank_io_output" % NS,
        ],
    })
    jdump(group_path, groups)

    zh = {
        "itemGroup.advmachines.capacitor_bank": "电容库",
        "tile.advmachines:capacitor_bank_frame.name": "电容库框架",
        "tile.advmachines:capacitor_bank_controller.name": "电容库控制器",
        "tile.advmachines:capacitor_bank_io_input.name": "电容库电力输入口",
        "tile.advmachines:capacitor_bank_io_output.name": "电容库电力输出口",
    }
    en = {
        "itemGroup.advmachines.capacitor_bank": "Capacitor Bank",
        "tile.advmachines:capacitor_bank_frame.name": "Capacitor Bank Frame",
        "tile.advmachines:capacitor_bank_controller.name": "Capacitor Bank Controller",
        "tile.advmachines:capacitor_bank_io_input.name": "Capacitor Bank Energy Input",
        "tile.advmachines:capacitor_bank_io_output.name": "Capacitor Bank Energy Output",
    }
    for lang, entries in (("zh_CN.lang", zh), ("en_US.lang", en)):
        path = os.path.join(RP, "texts", lang)
        with io.open(path, encoding="utf-8") as f:
            existing = [ln for ln in f.read().splitlines() if ln.strip()]
        keys = set(ln.split("=", 1)[0] for ln in existing)
        for k, v in entries.items():
            if k not in keys:
                existing.append("%s=%s" % (k, v))
        head = [ln for ln in existing if ln.startswith(("pack.", "itemCategory."))]
        rest = sorted(ln for ln in existing if ln not in head)
        with io.open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(head + rest) + "\n")
    print("group & lang updated")


# 工作台有序配方（9 格上限；材料走前置锭/板 + 本模组中间产物）
# 造价基准（对照前置满级电池仓）
# 电池仓核心 27 槽 x 10 万 RF = 270 万，单块电池只要「2 锡板 + 1 铜板 +
# 1 绝缘锡线 + 1 失活红石」。电容库单框架就有 1200 万 RF —— 所以造价必须
# 明显高于电池仓，且每一版都在往上加，不允许回退：
#   1. 框架四角用钛板（不是钢锭），中心从"空"改成**一台进阶能量立方**，
#      一次出 2 块：折合每块框架 = 2 钛板 + 2 电容单元 + 半台进阶能量立方
#      （进阶能量立方本身要机体框架级材料：4 钢板 + 2 电容单元 + 2 导管 +
#        初级能量立方 + 基础电路）。
#   2. 控制器 / 两个接口的配方各强制含 2 个电容库框架，
#      让"最少一套可用结构"的成本被 6 个框架托底。
#   3. 控制器再压 2 个蔚蓝核心 + 2 个专业电路；输入口 1 个高级电路 +
#      1 个红石通量核心；输出口 1 个专业电路 + 1 个共振核心
#      （输出端承受全部放电电流，比输入端贵一档）。
RECIPES = (
    ("frame", {
        "T": {"item": "skybluetech:titanium_plate"},
        "C": {"item": "advmachines:capacitor_cell"},
        "E": {"item": "advmachines:energy_cube_advanced"},
    }, ["TCT", "CEC", "TCT"], 2),
    ("controller", {
        "F": {"item": "advmachines:capacitor_bank_frame"},
        "D": {"item": "skybluetech:skyblue_core"},
        "P": {"item": "skybluetech:control_circuit_professional"},
        "R": {"item": "advmachines:resonance_core"},
        "E": {"item": "advmachines:energy_conduit"},
    }, ["FDF", "PRP", "EFE"], 1),
    ("io_input", {
        "F": {"item": "advmachines:capacitor_bank_frame"},
        "S": {"item": "skybluetech:steel_plate"},
        "C": {"item": "advmachines:capacitor_cell"},
        "A": {"item": "skybluetech:control_circuit_advanced"},
        "E": {"item": "advmachines:energy_conduit"},
        "R": {"item": "skybluetech:redstoneflux_core"},
    }, ["FSF", "CAC", "ERE"], 1),
    ("io_output", {
        "F": {"item": "advmachines:capacitor_bank_frame"},
        "S": {"item": "skybluetech:steel_plate"},
        "C": {"item": "advmachines:capacitor_cell"},
        "P": {"item": "skybluetech:control_circuit_professional"},
        "E": {"item": "advmachines:energy_conduit"},
        "R": {"item": "advmachines:resonance_core"},
    }, ["FSF", "CPC", "ERE"], 1),
)


def build_recipes():
    out_dir = os.path.join(BP, "netease_recipes", NS)
    for suffix, key, pattern, count in RECIPES:
        jdump(os.path.join(out_dir, "%s_capacitor_bank_%s_craft.json" % (NS, suffix)), {
            "format_version": "1.20.10",
            "minecraft:recipe_shaped": {
                "description": {
                    "identifier": "%s:capacitor_bank_%s_craft" % (NS, suffix),
                },
                "key": key,
                "pattern": pattern,
                "result": {
                    "item": "%s:capacitor_bank_%s" % (NS, suffix),
                    "count": count,
                },
                "tags": ["crafting_table"],
                "unlock": {"context": "AlwaysUnlocked"},
            },
        })
    print("recipes: %d" % len(RECIPES))


def main():
    build_textures()
    groups = build_connection_groups()
    build_geometry_and_culling(groups)
    build_blocks(groups)
    build_texture_map()
    build_blocks_json()
    build_group_and_lang()
    build_recipes()
    print("done")


if __name__ == "__main__":
    main()