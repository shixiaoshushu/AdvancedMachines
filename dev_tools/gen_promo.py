# -*- coding: utf-8 -*-
"""生成宣传图（1000x1000 方形 / 900x580 横版）。

全部素材来自 resource_pack/textures/blocks/machinery_tiered 的真实方块贴图，
等距投影拼成立方体，保证宣传图和游戏内观感一致。

用法：
    python dev_tools/gen_promo.py
输出：
    promo/advmachines_promo_1000.png
    promo/advmachines_promo_900x580.png
"""
from __future__ import print_function

import io
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新，
# 工程内容放在 AdvancedMachines/ 下）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
TEX = os.path.join(ROOT, "resource_pack", "textures", "blocks", "machinery_tiered")
OUT = os.path.join(ROOT, "promo")

SS = 2  # 超采样倍率，最后缩回目标尺寸

FONT_BD = "C:/Windows/Fonts/msyhbd.ttc"
FONT_RG = "C:/Windows/Fonts/msyh.ttc"
FONT_MONO = "C:/Windows/Fonts/consolab.ttf"

# ---------------------------------------------------------------- 配色
BG_TOP = (7, 12, 21)
BG_BOT = (17, 31, 52)
CYAN = (58, 198, 232)
CYAN_DIM = (30, 110, 140)
WHITE = (238, 245, 252)
GREY = (140, 158, 180)

TIERS = [
    ("进阶", "advanced", (133, 147, 168), 2),
    ("高级", "elite", (63, 208, 176), 3),
    ("专精", "specialized", (166, 107, 255), 4),
]

MACHINES = [
    ("macerator", "磨粉机", "Macerator"),
    ("alloy_furnace", "合金炉", "Alloy Furnace"),
    ("redstone_furnace", "红石炉", "Redstone Furnace"),
    ("magma_furnace", "熔岩炉", "Magma Furnace"),
    ("freezer", "冷冻机", "Freezer"),
]


# ---------------------------------------------------------------- 工具
def font(path, size):
    return ImageFont.truetype(path, int(size))


def tex(name):
    path = os.path.join(TEX, name + ".png")
    return Image.open(path).convert("RGBA")


def shaded(img, factor):
    """整体明暗系数，模拟 MC 的六面光照。"""
    if factor >= 0.999:
        return img
    arr = np.asarray(img).astype(np.float32)
    arr[:, :, :3] *= factor
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")


def _blend_tri(canvas, src_arr, tri_dst, tri_src, shade):
    """把一个纹理三角形贴到目标三角形（最近邻 + 重心坐标）。"""
    sh, sw = src_arr.shape[:2]
    h, w = canvas.shape[:2]
    (x0, y0), (x1, y1), (x2, y2) = tri_dst
    minx = max(int(np.floor(min(x0, x1, x2))), 0)
    maxx = min(int(np.ceil(max(x0, x1, x2))), w - 1)
    miny = max(int(np.floor(min(y0, y1, y2))), 0)
    maxy = min(int(np.ceil(max(y0, y1, y2))), h - 1)
    if minx > maxx or miny > maxy:
        return

    ys, xs = np.mgrid[miny:maxy + 1, minx:maxx + 1]
    px = xs + 0.5
    py = ys + 0.5

    d = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(d) < 1e-9:
        return
    a = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / d
    b = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / d
    c = 1.0 - a - b

    eps = -1e-4
    mask = (a >= eps) & (b >= eps) & (c >= eps)
    if not mask.any():
        return

    (u0, v0), (u1, v1), (u2, v2) = tri_src
    u = a * u0 + b * u1 + c * u2
    v = a * v0 + b * v1 + c * v2

    iu = np.clip((u * sw).astype(np.int32), 0, sw - 1)
    iv = np.clip((v * sh).astype(np.int32), 0, sh - 1)

    sel = src_arr[iv, iu].astype(np.float32)  # RGB 0-255, A 0-255
    rgb = sel[:, :, :3] * shade

    sub = canvas[miny:maxy + 1, minx:maxx + 1]
    alpha = (sel[:, :, 3:4] / 255.0) * mask[:, :, None]
    sub[:, :, :3] = sub[:, :, :3] * (1 - alpha) + rgb * alpha
    sub[:, :, 3:4] = np.maximum(sub[:, :, 3:4], sel[:, :, 3:4] * mask[:, :, None])
    canvas[miny:maxy + 1, minx:maxx + 1] = sub


def _quad(canvas, src, quad, shade=1.0):
    """quad 顺序：左上(顶面左点)、右上、右下、左下 —— 对应纹理四角。"""
    src_arr = np.asarray(src).astype(np.float32)
    p0, p1, p2, p3 = quad
    tri_src = [(0.0, 0.0), (1.0, 0.0), (1.0, 1.0)]
    _blend_tri(canvas, src_arr, (p0, p1, p2), tri_src, shade)
    tri_src2 = [(0.0, 0.0), (1.0, 1.0), (0.0, 1.0)]
    _blend_tri(canvas, src_arr, (p0, p2, p3), tri_src2, shade)


def iso_block(machine_key, tier_key, size):
    """返回等距立方体 RGBA 图，画布 size×size；本体的底边中心在 (size/2, size)。"""
    S = float(size)
    front = tex("advmachines_%s_%s_front" % (machine_key, tier_key))
    side = tex("advmachines_%s_%s_side" % (machine_key, tier_key))
    top = tex("advmachines_%s_%s_top" % (machine_key, tier_key))

    canvas = np.zeros((int(S), int(S), 4), dtype=np.float32)

    # 顶点：顶面菱形 (0,S/4) (S/2,0) (S,S/4) (S/2,S/2)；侧面高 S/2
    lx, tx, rx, bx = 0.0, S / 2.0, S, S / 2.0
    y0, y1, y2 = S / 4.0, 0.0, S / 2.0
    H = S / 2.0

    # 顶面（最亮）
    _quad(canvas, top, [(lx, y0), (tx, y1), (rx, y0), (bx, y2)], 1.0)
    # 左面 = front（中等偏暗）
    _quad(canvas, front,
          [(lx, y0), (bx, y2), (bx, y2 + H), (lx, y0 + H)], 0.80)
    # 右面 = side（中等）
    _quad(canvas, side,
          [(bx, y2), (rx, y0), (rx, y0 + H), (bx, y2 + H)], 0.62)

    return Image.fromarray(np.clip(canvas, 0, 255).astype(np.uint8), "RGBA")


def vgrad(size, top, bottom):
    w, h = size
    y = np.linspace(0.0, 1.0, h, dtype=np.float32)[:, None]
    arr = np.zeros((h, w, 3), dtype=np.float32)
    for i in range(3):
        arr[:, :, i] = top[i] + (bottom[i] - top[i]) * y
    return arr


def radial_glow(size, center, radius, color, strength=1.0):
    w, h = size
    yy, xx = np.mgrid[0:h, 0:w]
    d = np.sqrt((xx - center[0]) ** 2 + (yy - center[1]) ** 2) / float(radius)
    falloff = np.clip(1.0 - d, 0.0, 1.0) ** 2.2
    layer = np.zeros((h, w, 3), dtype=np.float32)
    for i in range(3):
        layer[:, :, i] = color[i]
    return layer, (falloff * strength)


def add_glow(base, center, radius, color, strength):
    layer, mask = radial_glow((base.shape[1], base.shape[0]), center, radius,
                              color, strength)
    mask3 = mask[:, :, None]
    return base * (1 - mask3) + layer * mask3


def grid(size, step, color, alpha):
    w, h = size
    arr = np.zeros((h, w, 3), dtype=np.float32)
    mask = np.zeros((h, w), dtype=np.float32)
    arr[:, :] = color
    for x in range(0, w, step):
        mask[:, x] = alpha
    for y in range(0, h, step):
        mask[y, :] = alpha
    return arr, mask[:, :, None]


def paste(canvas, img, xy, anchor="center"):
    """把 RGBA 图贴到 RGBA 画布上。"""
    w, h = img.size
    x, y = xy
    if anchor == "center":
        x -= w // 2
        y -= h // 2
    elif anchor == "bottom_center":
        x -= w // 2
        y -= h
    elif anchor == "left_center":
        y -= h // 2
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    layer.paste(img, (int(x), int(y)), img)
    return Image.alpha_composite(canvas, layer)


def text(draw, xy, s, f, fill, anchor="la", spacing=0):
    if spacing:
        # 逐字排版，支持字距
        widths = [draw.textlength(ch, font=f) for ch in s]
        total = sum(widths) + spacing * (len(s) - 1)
        x, y = xy
        if anchor[0] == "m":
            x -= total / 2.0
        elif anchor[0] == "r":
            x -= total
        for ch, cw in zip(s, widths):
            draw.text((x, y), ch, font=f, fill=fill, anchor="l" + anchor[1])
            x += cw + spacing
        return
    draw.text(xy, s, font=f, fill=fill, anchor=anchor)


def hline(draw, x0, x1, y, color, width=1):
    draw.line([(x0, y), (x1, y)], fill=color, width=int(width))


def rrect(draw, box, radius, fill=None, outline=None, width=1):
    draw.rounded_rectangle(box, radius=radius, fill=fill, outline=outline,
                           width=int(width))


def shadow_text(img, xy, s, f, fill, anchor="mm", blur=8, shadow=(0, 0, 0, 170),
                offset=(0, 2)):
    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    d.text((xy[0] + offset[0], xy[1] + offset[1]), s, font=f, fill=shadow,
           anchor=anchor)
    layer = layer.filter(ImageFilter.GaussianBlur(blur))
    img = Image.alpha_composite(img, layer)
    ImageDraw.Draw(img).text(xy, s, font=f, fill=fill, anchor=anchor)
    return img


# ---------------------------------------------------------------- 方形 1000
def build_square():
    S = 1000 * SS
    k = SS

    arr = vgrad((S, S), BG_TOP, BG_BOT)
    arr = add_glow(arr, (S * 0.50, S * 0.42), S * 0.62, (22, 78, 110), 0.55)
    arr = add_glow(arr, (S * 0.50, S * 0.30), S * 0.30, (30, 120, 160), 0.30)

    gcol, gmask = grid((S, S), 50 * k, (120, 190, 230), 0.05)
    arr = arr * (1 - gmask) + gcol * gmask

    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    draw = ImageDraw.Draw(img)

    # 暗角
    vig = Image.new("L", (S, S), 0)
    dv = ImageDraw.Draw(vig)
    dv.ellipse([-S * 0.25, -S * 0.3, S * 1.25, S * 1.3], fill=255)
    vig = vig.filter(ImageFilter.GaussianBlur(S * 0.12))
    dark = Image.new("RGBA", (S, S), (2, 4, 8, 235))
    dark.putalpha(Image.eval(vig, lambda v: int((255 - v) * 0.92)))
    img = Image.alpha_composite(img, dark)
    draw = ImageDraw.Draw(img)

    # ---- 顶栏
    draw.rectangle([0, 0, S, 4 * k], fill=CYAN + (255,))

    # ---- 标题
    text(draw, (S / 2, 92 * k), "SKYBLUETECH  ·  ADDON", font(FONT_MONO, 15 * k),
         CYAN, anchor="mm", spacing=5 * k)

    img = shadow_text(img, (S / 2, 150 * k), "高级机器", font(FONT_BD, 86 * k),
                      WHITE, blur=10 * k, shadow=(0, 60, 110, 200))
    draw = ImageDraw.Draw(img)

    text(draw, (S / 2, 212 * k), "ADVANCED  MACHINES", font(FONT_MONO, 17 * k),
         (150, 190, 215), anchor="mm", spacing=6 * k)

    # ---- 副标题条
    tag_y = 238 * k
    hline(draw, 300 * k, 430 * k, tag_y, CYAN_DIM + (255,), 1 * k)
    hline(draw, 570 * k, 700 * k, tag_y, CYAN_DIM + (255,), 1 * k)
    text(draw, (S / 2, tag_y), "五台主力机器  ·  三阶升级", font(FONT_RG, 15 * k),
         GREY, anchor="mm")

    # ---- 机器主视觉：同一台磨粉机三档，逐级变大
    base_y = 628 * k  # 三台机器共同的地面线
    layout = [(232 * k, 168 * k, 0), (500 * k, 210 * k, 1), (776 * k, 262 * k, 2)]
    for (cx, size, idx) in layout:
        label, key, color, mult = TIERS[idx]
        # 地面光斑
        glow = Image.new("RGBA", (int(size * 1.5), int(size * 0.9)), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse([size * 0.06, size * 0.20, size * 1.44, size * 0.86],
                   fill=color + (52,))
        glow = glow.filter(ImageFilter.GaussianBlur(size * 0.08))
        img = paste(img, glow, (cx, base_y + size * 0.13))
        draw = ImageDraw.Draw(img)

        block = iso_block("macerator", key, int(size))
        # 阴影
        sh = Image.new("RGBA", block.size, (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", block.size, (0, 0, 0, 110)), (0, 0), block)
        sh = sh.filter(ImageFilter.GaussianBlur(size * 0.035))
        img = paste(img, sh, (cx + size * 0.03, base_y - size * 0.42))
        img = paste(img, block, (cx, base_y), anchor="bottom_center")
        draw = ImageDraw.Draw(img)

    # 倍率标签（画在机器下方会被裁，放在上方地面线附近）
    for (cx, size, idx) in layout:
        label, key, color, mult = TIERS[idx]
        ly = base_y + 34 * k
        rrect(draw, [cx - 46 * k, ly - 15 * k, cx + 46 * k, ly + 15 * k], 15 * k,
              fill=(10, 18, 30, 210), outline=color + (200,), width=1 * k)
        text(draw, (cx, ly), "%s  %d×" % (label, mult), font(FONT_BD, 15 * k),
             color, anchor="mm")

    # ---- 说明
    text(draw, (S / 2, 736 * k), "输入输出与处理速度逐级翻倍", font(FONT_RG, 17 * k),
         (176, 196, 216), anchor="mm")
    text(draw, (S / 2, 766 * k), "储能容量同步放大，避免进电跟不上", font(FONT_RG, 14 * k),
         (118, 140, 164), anchor="mm")

    hline(draw, 120 * k, 880 * k, 794 * k, (44, 72, 102, 130), 1 * k)

    # ---- 机器清单
    icon = 58 * k
    xs = np.linspace(140 * k, 860 * k, 5)
    for x, (key, cn, en) in zip(xs, MACHINES):
        front = tex("advmachines_%s_specialized_front" % key)
        front = front.resize((int(icon), int(icon)), Image.NEAREST)
        frame = Image.new("RGBA", (int(icon + 12 * k), int(icon + 12 * k)),
                          (0, 0, 0, 0))
        fd = ImageDraw.Draw(frame)
        rrect(fd, [0, 0, icon + 12 * k - 1, icon + 12 * k - 1], 6 * k,
              fill=(18, 28, 44, 220), outline=(60, 92, 128, 190), width=1 * k)
        frame.paste(front, (int(6 * k), int(6 * k)), front)
        img = paste(img, frame, (x, 842 * k))
        draw = ImageDraw.Draw(img)
        text(draw, (x, 886 * k), cn, font(FONT_BD, 15 * k), WHITE, anchor="mm")
        text(draw, (x, 904 * k), en, font(FONT_MONO, 8 * k), (108, 130, 154),
             anchor="mm")

    # ---- 底部条
    draw.rectangle([0, 946 * k, S, 950 * k], fill=(38, 66, 96, 200))
    text(draw, (S / 2, 968 * k),
         "20 台机器  ·  5 条产线  ·  独立配方与储电", font(FONT_RG, 14 * k),
         (120, 152, 180), anchor="mm")

    return img.resize((1000, 1000), Image.LANCZOS).convert("RGB")


# ---------------------------------------------------------------- 横版 900x580
def build_wide():
    W, H = 900 * SS, 580 * SS
    k = SS

    arr = vgrad((W, H), (6, 11, 19), (16, 30, 50))
    arr = add_glow(arr, (W * 0.26, H * 0.54), W * 0.42, (24, 86, 120), 0.60)
    gcol, gmask = grid((W, H), 46 * k, (120, 190, 230), 0.045)
    arr = arr * (1 - gmask) + gcol * gmask

    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGB").convert("RGBA")
    draw = ImageDraw.Draw(img)

    # 顶部细带
    draw.rectangle([0, 0, W, 3 * k], fill=CYAN + (255,))

    # ---- 左侧：机器叠层（后方两台 + 前方一台大的，形成纵深）
    back = [
        (152 * k, 340 * k, 120 * k, "advanced"),
        (336 * k, 364 * k, 128 * k, "elite"),
    ]
    for cx, by, size, key in back:
        col = [c for _, kk, c, _ in TIERS if kk == key][0]
        glow = Image.new("RGBA", (int(size * 1.7), int(size * 0.95)), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        gd.ellipse([size * 0.08, size * 0.18, size * 1.62, size * 0.9],
                   fill=col + (46,))
        glow = glow.filter(ImageFilter.GaussianBlur(size * 0.1))
        img = paste(img, glow, (cx, by + size * 0.08))
        block = iso_block("macerator", key, int(size))
        sh = Image.new("RGBA", block.size, (0, 0, 0, 0))
        sh.paste(Image.new("RGBA", block.size, (0, 0, 0, 105)), (0, 0), block)
        sh = sh.filter(ImageFilter.GaussianBlur(size * 0.04))
        img = paste(img, sh, (cx + size * 0.03, by - size * 0.44))
        img = paste(img, block, (cx, by), anchor="bottom_center")
        draw = ImageDraw.Draw(img)

    # 前排专精磨粉机
    size = 212 * k
    cx, by = 248 * k, 538 * k
    glow = Image.new("RGBA", (int(size * 1.8), int(size * 1.0)), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    gd.ellipse([size * 0.06, size * 0.16, size * 1.68, size * 0.92],
               fill=(120, 70, 210, 84))
    glow = glow.filter(ImageFilter.GaussianBlur(size * 0.09))
    img = paste(img, glow, (cx, by + size * 0.08))
    block = iso_block("macerator", "specialized", int(size))
    sh = Image.new("RGBA", block.size, (0, 0, 0, 0))
    sh.paste(Image.new("RGBA", block.size, (0, 0, 0, 135)), (0, 0), block)
    sh = sh.filter(ImageFilter.GaussianBlur(size * 0.045))
    img = paste(img, sh, (cx + size * 0.04, by - size * 0.44))
    img = paste(img, block, (cx, by), anchor="bottom_center")
    draw = ImageDraw.Draw(img)

    # ---- 右侧文字区
    tx = 492 * k
    text(draw, (tx, 108 * k), "SKYBLUETECH 附属", font(FONT_RG, 14 * k),
         CYAN, anchor="lm")
    img = shadow_text(img, (tx, 162 * k), "高级机器", font(FONT_BD, 62 * k),
                      WHITE, anchor="lm", blur=8 * k, shadow=(0, 50, 100, 200))
    draw = ImageDraw.Draw(img)
    text(draw, (tx, 212 * k), "ADVANCED  MACHINES", font(FONT_MONO, 13 * k),
         (150, 190, 215), anchor="lm", spacing=4 * k)

    hline(draw, tx, tx + 330 * k, 240 * k, (44, 76, 108, 170), 1 * k)

    rows = [
        ("×2 / ×3 / ×4", "产能随升级逐级翻倍", CYAN),
        ("5 台 × 3 档", "磨粉·合金·红石·熔岩·冷冻", (63, 208, 176)),
        ("独立注册", "自成一栏的配方表与储能", (166, 107, 255)),
    ]
    ry = 278 * k
    for big, small, color in rows:
        text(draw, (tx, ry), big, font(FONT_BD, 25 * k), color, anchor="lm")
        text(draw, (tx, ry + 27 * k), small, font(FONT_RG, 13 * k),
             (150, 170, 194), anchor="lm")
        ry += 70 * k

    hline(draw, tx, tx + 330 * k, 478 * k, (40, 68, 98, 140), 1 * k)
    text(draw, (tx, 505 * k), "5 条专属产线  ·  机件加工台组装", font(FONT_RG, 13 * k),
         (112, 136, 162), anchor="lm")

    draw = ImageDraw.Draw(img)
    draw.rectangle([0, H - 2 * k, W, H], fill=(16, 30, 46, 255))

    return img.resize((900, 580), Image.LANCZOS).convert("RGB")


def main():
    if not os.path.isdir(OUT):
        os.makedirs(OUT)
    a = build_square()
    pa = os.path.join(OUT, "advmachines_promo_1000.png")
    a.save(pa, "PNG")
    print("saved", pa, a.size)

    b = build_wide()
    pb = os.path.join(OUT, "advmachines_promo_900x580.png")
    b.save(pb, "PNG")
    print("saved", pb, b.size)


if __name__ == "__main__":
    main()
