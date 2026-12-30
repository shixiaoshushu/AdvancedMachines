# coding=utf-8
"""等级与机器清单。

贴图生成器、方块定义生成器、服务端注册三处共用同一份定义，
任何一处改机器清单都必须同步改这里，避免 id 对不上。

倍率语义（与用户确认过的口径）：
    前置基础机器 1 粗铁 -> 2 铁粉（1 份）
    进阶 = 一次吃 2 份、出 2 份（2x）
    高级 = 一次吃 3 份、出 3 份（3x）
    专精 = 一次吃 4 份、出 4 份（4x）
处理耗时不变，所以吞吐随等级线性上升。
"""

# 等级顺序（与贴图生成器 TIERS 一致）
TIER_ORDER = ("advanced", "elite", "specialized")

# 等级 -> 倍率
TIER_MULTIPLIER = {
    "advanced": 2,
    "elite": 3,
    "specialized": 4,
}

# 机器清单
# (机器键, 前置服务端模块, 前置机器类名, 配方处理方式, 前置配方定义模块)
#   配方处理方式:
#     "recipes"  —— 类属性 recipes 直接放大即可
#     "redstone" —— 不走配方表（直读原版熔炉配方），需覆写结算
#     "upgrader" —— UpdateUpgraders 会切换配方集，切换后需重放大
#     "mode"     —— set_mode 会切换配方集，切换后需重放大
MACHINES = (
    (
        "macerator",
        "skybluetech_scripts.skybluetech.server.machinery.macerator",
        "Macerator",
        "recipes",
    ),
    (
        "alloy_furnace",
        "skybluetech_scripts.skybluetech.server.machinery.alloy_furnace",
        "AlloyFurnace",
        "recipes",
    ),
    (
        "redstone_furnace",
        "skybluetech_scripts.skybluetech.server.machinery.redstone_furnace",
        "RedstoneFurnace",
        "redstone",
    ),
    (
        "magma_furnace",
        "skybluetech_scripts.skybluetech.server.machinery.magma_furnace",
        "MagmaFurnace",
        "upgrader",
    ),
    (
        "freezer",
        "skybluetech_scripts.skybluetech.server.machinery.freezer",
        "Freezer",
        "mode",
    ),
    # 补充机器：只有「进阶」一档（见 machine_slots.SINGLE_TIER）。
    # 前三台走现有「复制配方表 + 按倍率放大」流水线；高热流体离心机额外扩大流体槽容量。
    (
        "fluid_condenser",
        "skybluetech_scripts.skybluetech.server.machinery.fluid_condenser",
        "FluidCondenser",
        "recipes",
    ),
    (
        "compressor",
        "skybluetech_scripts.skybluetech.server.machinery.compressor",
        "Compressor",
        "recipes",
    ),
    (
        "magma_centrifuge",
        "skybluetech_scripts.skybluetech.server.machinery.magma_centrifuge",
        "MagmaCentrifuge",
        "recipes",
    ),
)

MACHINE_KEYS = tuple(m[0] for m in MACHINES)


def block_name(machine, tier):
    # type: (str, str) -> str
    """方块 identifier，必须与 netease_blocks 里的 identifier 完全一致。"""
    return "advmachines:%s_%s" % (machine, tier)
