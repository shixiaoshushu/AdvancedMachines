# coding=utf-8
"""电容库三个界面的静态检查（不启动游戏）。

这几天实测反馈集中在三处：
    1. "结构未成型"提示面板位置不对（原来压在标题栏上），现在压在内容区左上角；
    2. 控制器没有结构信息 —— 现在要求显示框架数、总输入、总输出、净流量；
    3. **整个内容往下偏了 45~55px、信息面板被背包格挡住** —— 根因是三份界面把
       内容区写成 100%x100%（= 整块面板），子控件却按"整块面板中心"定位。
       现在统一改成前置机器的做法：内容区铺满面板，子控件用 top_left 绝对坐标，
       并按"标题栏 6~16 / 内容区 17 起 / 背包顶 = 面板高 - 93"这套几何验收。

本脚本把界面定义与客户端读的控件名对齐，避免"JSON 里没这个控件、
客户端 GetElement 拿不到 → 每 tick 抛异常"。
"""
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
CLIENT_FILE = os.path.join(
    ROOT, "behavior_pack", "advmachines_scripts", "advmachines", "client",
    "capacitor_bank_ui.py",
)

TIP_KEY = "structure_not_finished_tip@SkybluePanelLib.structure_not_finished_tip"
TIP_OFFSET = [7, 17]

# 面板底部的背包区固定 93 高（前置 machine_screen 里的
# inventory_panel_bottom_half_with_label 尺寸），内容区不能伸进去。
INVENTORY_H = 93
TITLE_BAR_BOTTOM = 17

CONTROLLER = "AdvMachinesCapacitorBankUI"
INPUT = "AdvMachinesCapacitorBankInputUI"
OUTPUT = "AdvMachinesCapacitorBankOutputUI"

# 控制器独有的统计控件（顺序 = 界面从上到下的显示顺序：框架 / 总输出 / 总输入 / 账目）
STATS = ("frames_label", "output_label", "input_label", "net_label")

FAILS = []


def check(ok, message):
    if ok:
        print("  OK   " + message)
    else:
        print("  FAIL " + message)
        FAILS.append(message)


def load(name):
    return json.load(io.open(os.path.join(UI_DIR, name + ".json"), encoding="utf-8"))


def controls_of(data):
    got = {}
    for item in data["content"]["controls"]:
        for key, node in item.items():
            got[key] = node
    return got


def _num(value):
    return isinstance(value, (int, float))


def box(node, panel_w, panel_h):
    # type: (dict, float, float) -> object
    """把控件换算成面板内的 (left, top, right, bottom)；尺寸非数值时返回 None。"""
    size = node.get("size") or [0, 0]
    if not (_num(size[0]) and _num(size[1])):
        return None
    off = node.get("offset") or [0, 0]
    anchor = node.get("anchor_from") or "top_left"
    if anchor not in ("top_left", "top_right", "top_middle"):
        return None
    cx, cy = panel_w / 2.0, panel_h / 2.0
    if anchor == "top_left":
        left, top = off[0], off[1]
    elif anchor == "top_right":
        left, top = panel_w + off[0] - size[0], off[1]
    else:
        left, top = cx + off[0] - size[0] / 2.0, off[1]
    return (left, top, left + size[0], top + size[1])


def main():
    sizes = {}
    for name in (CONTROLLER, INPUT, OUTPUT):
        data = load(name)
        sizes[name] = data["main@common.inventory_screen_common"]["$panel_size"]

    print("== 提示面板位置 ==")
    for name in (CONTROLLER, INPUT, OUTPUT):
        data = load(name)
        node = controls_of(data).get(TIP_KEY)
        check(node is not None, "%s 有 structure_not_finished_tip" % name)
        if node is not None:
            check(node.get("offset") == TIP_OFFSET,
                  "%s 提示贴内容区左上角 %r（实际 %r）"
                  % (name, TIP_OFFSET, node.get("offset")))
            panel_w, panel_h = sizes[name]
            got = box(node, panel_w, panel_h)
            check(got is not None and got[1] >= TITLE_BAR_BOTTOM,
                  "%s 提示不压标题栏（top=%.0f）" % (name, got[1] if got else -1))
            check(got is not None and got[3] <= panel_h - INVENTORY_H,
                  "%s 提示不压背包（bottom=%.0f / 上限 %.0f）"
                  % (name, got[3] if got else -1, panel_h - INVENTORY_H))

    print("== 内容区不越界、不压背包 ==")
    for name in (CONTROLLER, INPUT, OUTPUT):
        panel_w, panel_h = sizes[name]
        limit = panel_h - INVENTORY_H
        for key, node in controls_of(load(name)).items():
            if node.get("visible") is False:
                continue
            got = box(node, panel_w, panel_h)
            if got is None or (got[2] - got[0] <= 0 and got[3] - got[1] <= 0):
                continue
            left, top, right, bottom = got
            check(left >= 0 and right <= panel_w,
                  "%s/%s 水平不出面板（%.0f..%.0f / %.0f）"
                  % (name, key, left, right, panel_w))
            check(top >= TITLE_BAR_BOTTOM,
                  "%s/%s 不压标题栏（top=%.0f）" % (name, key, top))
            check(bottom <= limit,
                  "%s/%s 不压背包（bottom=%.0f / 上限 %.0f）"
                  % (name, key, bottom, limit))

    print("== 控制器统计控件 ==")
    ctrl = controls_of(load(CONTROLLER))
    for key in STATS:
        node = ctrl.get(key)
        check(node is not None and node.get("type") == "label",
              "控制器有 %s 标签" % key)

    print("== 四行统计按顺序纵向排列 ==")
    panel_w, panel_h = sizes[CONTROLLER]
    bounds = []
    for key in STATS:
        got = box(ctrl.get(key) or {}, panel_w, panel_h)
        check(got is not None, "%s 尺寸可换算" % key)
        if got is not None:
            bounds.append((key, got))
    for (k1, b1), (k2, b2) in zip(bounds, bounds[1:]):
        check(b2[1] > b1[1], "%s 在 %s 下方" % (k2, k1))
        check(1 < b2[1] - b1[1] <= 14,
              "%s 与 %s 行距合理（%.0f）" % (k2, k1, b2[1] - b1[1]))
    info = box(ctrl.get("info_bg@SkybluePanelLib.info_panel") or {}, panel_w, panel_h)
    if info is not None and bounds:
        check(bounds[0][1][1] >= info[1] and bounds[-1][1][3] <= info[3],
              "四行统计落在信息框内（%.0f..%.0f / 框 %.0f..%.0f）"
              % (bounds[0][1][1], bounds[-1][1][3], info[1], info[3]))
        check(info[3] <= panel_h - INVENTORY_H,
              "信息框不压背包（bottom=%.0f）" % info[3])

    print("== 统计文字不会被信息框背景盖住 ==")
    for key in STATS:
        node = ctrl.get(key) or {}
        check(node.get("layer", 0) >= 2,
              "%s 的 layer 要高于 info_panel（实际 %r）"
              % (key, node.get("layer")))

    print("== 控制器只留电量，不保留开关 ==")
    for key in ("input_switch", "output_switch"):
        check(key not in ctrl, "控制器没有 %s" % key)

    print("== 接口界面各自有开关 ==")
    for name, switch in ((INPUT, "input_switch"), (OUTPUT, "output_switch")):
        data = controls_of(load(name))
        found = [k for k in data if k.startswith(switch)]
        check(bool(found), "%s 有 %s" % (name, switch))
        for key in STATS:
            check(key not in data, "%s 不显示统计控件 %s" % (name, key))

    print("== 客户端引用的控件路径都存在 ==")
    src = io.open(CLIENT_FILE, encoding="utf-8").read()
    wanted = set(re.findall(r'MAIN_PATH / "([A-Za-z0-9_]+)"', src))
    wanted |= set(re.findall(r'MAIN_PATH / "battery_icon" / "([A-Za-z0-9_]+)"', src))

    # 三份界面的控件名并集（key 可能是 "name@template"，取 @ 前那段；
    # battery_icon 的子控件 energy_label 在 controls 里）
    available = set()
    for name in (CONTROLLER, INPUT, OUTPUT):
        data = controls_of(load(name))
        for key, node in data.items():
            available.add(key.split("@", 1)[0])
            for child in (node.get("controls") or []):
                available |= set(k.split("@", 1)[0] for k in child.keys())

    missing = sorted(wanted - available)
    check(not missing, "客户端引用的控件都存在%s"
          % ("" if not missing else "：%r" % missing))

    # 反过来：统计控件只能出现在控制器，开关只能出现在接口
    ctrl_names = set(k.split("@", 1)[0] for k in controls_of(load(CONTROLLER)))
    for key in STATS:
        check(key in ctrl_names, "统计控件 %s 在控制器界面" % key)

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
