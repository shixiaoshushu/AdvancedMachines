# coding=utf-8
"""三档能量立方的数据定义（两端共用）。

容量口径：
    前置标准能量立方（crafted by 前置）为 400,000 RF。
    用户要求"每隔一个等级储能增加三倍"，所以：
        进阶 = 3 倍 = 1,200,000
        高级 = 9 倍 = 3,600,000
        专精 = 27 倍 = 10,800,000

输入/输出功率同步按 3 倍递增（1,200 / 3,600 / 10,800 RF/t）。
不这么做的话，27 倍容量配 400 RF/t 的充放速度要 7.5 小时才能充满，
机器等于废的。

注意：容量不能写进前置的 STORE_RF_MAX 模块常量，前置界面用它当分母，
改了对所有能量立方生效（包括基础款）。所以本附属每个等级都自带一份
数值，服务端读 store_rf_max 类属性，界面按方块 id 反查本表。
"""

NAMESPACE = "advmachines"

# 界面 key：直接用蔚蓝科技的 EnergyCubeUI，不做自己的界面定义。
# 前置界面里的控件 id 引用（#EnergyCubeUI.input_switch）与其 Binder 绑定
# 都写死在这个名字上，换名字就绑不上了。
UI_KEY = "EnergyCubeUI"

# (等级键, 中文, 储电上限 RF, 输入/输出上限 RF/t)
TIERS = (
    ("advanced", "进阶", 1200000, 1200),
    ("elite", "高级", 3600000, 3600),
    ("specialized", "专精", 10800000, 10800),
)

TIER_KEYS = tuple(t[0] for t in TIERS)

CAPACITY = dict((t[0], t[2]) for t in TIERS)
MAX_POWER = dict((t[0], t[3]) for t in TIERS)
TIER_CN = dict((t[0], t[1]) for t in TIERS)


def BlockId(tier):
    # type: (str) -> str
    """方块 identifier，必须与 netease_blocks 里的 identifier 完全一致。"""
    return "%s:energy_cube_%s" % (NAMESPACE, tier)


# 中间产物（工作台合成）
INTERMEDIATES = (
    ("energy_conduit", "能量导管"),
    ("capacitor_cell", "电容单元"),
    ("resonance_core", "谐振核心"),
    ("flux_stabilizer", "通量稳定器"),
)

INTERMEDIATE_IDS = tuple("%s:%s" % (NAMESPACE, k) for k, _cn in INTERMEDIATES)


def TierOf(block_id):
    # type: (str) -> str
    """方块 id -> 等级键；不是能量立方则返回空串。"""
    prefix = "%s:energy_cube_" % NAMESPACE
    if not block_id.startswith(prefix):
        return ""
    tier = block_id[len(prefix):]
    return tier if tier in CAPACITY else ""


def CapacityOf(block_id):
    # type: (str) -> int
    return CAPACITY.get(TierOf(block_id), 0)
