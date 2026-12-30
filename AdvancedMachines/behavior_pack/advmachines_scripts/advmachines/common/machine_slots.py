# coding=utf-8
"""升级机器的槽位布局（两端共用，唯一真源）。

升级机器在原版机器基础上**增加输出槽位**：

    进阶 +1、高级 +2、专精 +3

槽位编号约定（与前置一致：输入在前、输出居中、升级卡在后）：

    输入槽 0..k-1  ->  输出槽 k..k+n-1  ->  升级槽接着排 4 个

前置的熔岩炉把 `upgrade_slot_start` 写成 1、输出槽也是 1（两处重叠，
输出物品实际显示在"升级格"里）。升级版输出变多，升级槽必须后移，
这里顺带把它修正成不重叠的布局。

容器大小必须 >= 最大槽位 + 1，否则方块实体装不下这些槽。
"""
NAMESPACE = "advmachines"

TIERS = ("advanced", "elite", "specialized")

# 只有单档「进阶」的补充机器列表（当前为空：流体冷却机 / 压缩机 / 高热流体离心机
# 已补齐高级、专精，全部走三档矩阵）。保留这个开关，后续若再加单档机器只改这里。
SINGLE_TIER = ()


def TiersFor(machine):
    # type: (str) -> tuple[str, ...]
    """这台机器实际存在的档位。"""
    if machine in SINGLE_TIER:
        return ("advanced",)
    return TIERS


# 档位 -> 相对基础机器多出来的输出槽数
OUTPUT_EXTRA = {
    "advanced": 1,
    "elite": 2,
    "specialized": 3,
}

UPGRADE_SLOTS = 4

# 基础机器（前置）的槽位：机器名 -> (输入槽, 输出槽, 升级槽起点)
BASE_SLOTS = {
    "macerator": ((0,), (1,), 2),
    "alloy_furnace": ((0, 1, 2, 3), (4, 5), 6),
    "redstone_furnace": ((0,), (1,), 2),
    "magma_furnace": ((0,), (1,), 1),
    "freezer": ((), (0,), 1),
    # 补充机器（三档）。magma_centrifuge 没有物品槽：只扩大流体槽容量，
    # 槽位与前置保持一致（升级槽 0..3，容器 4）。
    "fluid_condenser": ((), (0,), 1),
    "compressor": ((0, 1, 2), (3,), 4),
    "magma_centrifuge": ((), (), 0),
}

# 机器名 -> (方块 id 片段, 界面名, 中文名)
MACHINE_UI = {
    "macerator": ("AdvMachinesMaceratorUI", "磨粉机"),
    "alloy_furnace": ("AdvMachinesAlloyFurnaceUI", "合金炉"),
    "redstone_furnace": ("AdvMachinesRedstoneFurnaceUI", "红石炉"),
    "magma_furnace": ("AdvMachinesMagmaFurnaceUI", "熔岩炉"),
    "freezer": ("AdvMachinesFreezerUI", "冷冻机"),
    "fluid_condenser": ("AdvMachinesFluidCondenserUI", "流体冷却机"),
    "compressor": ("AdvMachinesCompressorUI", "压缩机"),
    "magma_centrifuge": ("AdvMachinesMagmaCentrifugeUI", "高热流体离心机"),
}


def SlotsFor(machine, tier):
    # type: (str, str) -> dict
    """返回该机器该档位的完整槽位布局。

    Returns:
        dict: inputs / outputs / upgrade_start / upgrade_slots /
              container_size / output_count
    """
    base_inputs, base_outputs, base_upgrade = BASE_SLOTS[machine]
    if base_outputs:
        extra = OUTPUT_EXTRA[tier]
        first_output = base_outputs[-1] + 1
        outputs = tuple(base_outputs) + tuple(
            range(first_output, first_output + extra)
        )
        upgrade_start = outputs[-1] + 1
    else:
        # 纯流体机器（如高热流体离心机）：不新增物品输出槽，也不改升级槽位置
        outputs = ()
        upgrade_start = base_upgrade
    container_size = upgrade_start + UPGRADE_SLOTS
    return {
        "inputs": tuple(base_inputs),
        "outputs": outputs,
        "output_count": len(outputs),
        "upgrade_start": upgrade_start,
        "upgrade_slots": UPGRADE_SLOTS,
        "container_size": container_size,
    }


def UIKey(machine, tier):
    # type: (str, str) -> str
    """该档位的界面 key（也是方块 screen_name 与资源包 namespace）。"""
    name = MACHINE_UI[machine][0]
    return "%s_%s.main" % (name, tier)


def UIName(machine, tier):
    # type: (str, str) -> str
    return "%s_%s" % (MACHINE_UI[machine][0], tier)


def BlockId(machine, tier):
    # type: (str, str) -> str
    return "%s:%s_%s" % (NAMESPACE, machine, tier)
