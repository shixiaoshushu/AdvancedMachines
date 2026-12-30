# coding=utf-8
"""电容库（Capacitor Bank）的数据定义（两端共用）。

结构口径（用户需求）：
    * 至少 2 个框架 + 恰好 1 个控制器，彼此六面连通即成型，不要求固定摆位；
    * 电力输入/输出接口数量不限，接入结构后负责收电/放电；
    * 储电逻辑全部在框架里：每框架 12,000,000 RF，控制器只聚合显示，
      自身不储电（store_rf_max = 1，is_non_energy_machine = True）。

储电与吞吐口径（用户需求）：
    * 每框架 12,000,000 RF；
    * 接口不设输入/输出上限：输入口把收到的电全部转交控制器，输出口要多少给多少，
      实际吞吐只受"框架剩余空间 / 框架现有电量"和电线自身承载能力约束。
    * 多放接口 = 多几路吞吐，总功率随接口数线性叠加。

电量守恒：
    电量只存在各框架自己的方块实体数据（st:store_rf）里。
    拆框架 -> 该框架电量随方块消失；拆控制器 -> 框架电量保留，
    重新成型后自动找回。聚合值只是缓存，永远以框架为准。
"""

NAMESPACE = "advmachines"

# ---------------------------------------------------------------- 方块清单
FRAME = "%s:capacitor_bank_frame" % NAMESPACE
CONTROLLER = "%s:capacitor_bank_controller" % NAMESPACE
IO_INPUT = "%s:capacitor_bank_io_input" % NAMESPACE
IO_OUTPUT = "%s:capacitor_bank_io_output" % NAMESPACE

# 同一连接组：四种方块彼此无缝连接（外壳连接脚本与结构 BFS 共用这一份）
SHELL_BLOCKS = frozenset((FRAME, CONTROLLER, IO_INPUT, IO_OUTPUT))

BLOCK_IDS = (CONTROLLER, FRAME, IO_INPUT, IO_OUTPUT)

BLOCK_CN = {
    FRAME: "电容库框架",
    CONTROLLER: "电容库控制器",
    IO_INPUT: "电容库电力输入口",
    IO_OUTPUT: "电容库电力输出口",
}

# ---------------------------------------------------------------- 数值
FRAME_CAPACITY = 12000000   # 每框架储电上限 RF
MIN_FRAMES = 2              # 成型最少框架数
MAX_CONTROLLERS = 1         # 一个结构只允许一个控制器

# BFS 安全上限：防止异常情况下无限扩展（正常结构远小于此）
MAX_STRUCTURE_BLOCKS = 4096
MAX_BFS_STEPS = 16384

# ---------------------------------------------------------------- 界面
# 控制器只看电量；输入/输出接口各有自己的界面，各自配置开关。
UI_NAME = "AdvMachinesCapacitorBankUI"
UI_KEY = UI_NAME + ".main"                       # 控制器
UI_NAME_INPUT = "AdvMachinesCapacitorBankInputUI"
UI_KEY_INPUT = UI_NAME_INPUT + ".main"           # 电力输入口
UI_NAME_OUTPUT = "AdvMachinesCapacitorBankOutputUI"
UI_KEY_OUTPUT = UI_NAME_OUTPUT + ".main"         # 电力输出口

# ---------------------------------------------------------------- 数据键
# 控制器方块实体（聚合缓存，UI 每 tick 读这里，结构变化即时刷新）
K_TOTAL_STORE = "am:cb_total_rf"      # float，结构当前总电量
K_TOTAL_MAX = "am:cb_total_max"       # float，结构总上限 = 框架数 x FRAME_CAPACITY
K_FRAME_COUNT = "am:cb_frames"        # int，已接入框架数
K_IO_IN_COUNT = "am:cb_io_in"         # int，已接入输入口数
K_IO_OUT_COUNT = "am:cb_io_out"       # int，已接入输出口数
K_BANK_STATE = "am:cb_state"          # int，见 STATE_*
K_INPUT_POWER = "am:cb_in_power"      # float，近 1 秒平均输入 RF/t（调试/扩展用）
K_OUTPUT_POWER = "am:cb_out_power"    # float，近 1 秒平均输出 RF/t

# 接口方块实体（每个接口独立）
K_IO_ENABLE = "am:cb_io_enable"       # bool，该接口是否允许通流（默认 True）
K_IO_LINKED = "am:cb_io_linked"       # bool，是否已接入成型结构
# 控制器把聚合值同步一份到接口，接口界面直接读自己就行
K_IO_TOTAL_STORE = "am:cb_io_total_rf"
K_IO_TOTAL_MAX = "am:cb_io_total_max"
K_IO_STATE = "am:cb_io_state"

# 框架方块实体：直接读写由前置约定的 "store_rf" 键
# （K_STORE_RF = "store_rf"，不是 st:store_rf；控制器按坐标读写，不依赖框架实例）
FRAME_RF_KEY = "store_rf"

# 结构状态（写进控制器 bdata，UI 据此显示未成型原因）
STATE_OK = 0
STATE_NO_FRAME = 1        # 框架不足 2 个
STATE_MULTI_CONTROLLER = 2  # 连通域里出现第二个控制器
STATE_UNLOADED = 3        # 连通域边缘碰到未加载区块，无法确认完整
STATE_OVERFLOW = 4        # 结构超出安全上限

STATE_TEXT = {
    STATE_OK: "",
    STATE_NO_FRAME: "电容库未成型：至少需要 2 个电容库框架与控制器相连。",
    STATE_MULTI_CONTROLLER: "电容库未成型：一个结构只允许 1 个控制器，请拆除多余的控制器。",
    STATE_UNLOADED: "电容库未成型：结构延伸到未加载区块，请靠近或等待区块加载。",
    STATE_OVERFLOW: "电容库未成型：结构方块数量超出安全上限。",
}

# 连接状态键：沿用前置命名（电线逻辑也写这一组键，同键才能互认）
CONNECTION_STATE_PREFIX = "skybluetech:connection_"
# 运行态键：本族方块自己声明（前置 WorkRenderer 写的是 skybluetech:active，
# 本族 JSON 不声明那个键，控制器在结构判定时补写自己的键）
ACTIVE_STATE = "advmachines:active"

# 六向（与前置 multiblock_shell_connections 完全一致的顺序与坐标）
NEIGHBOR_STATES = (
    ((0, 1, 0), "up"),
    ((0, -1, 0), "down"),
    ((0, 0, -1), "north"),
    ((0, 0, 1), "south"),
    ((-1, 0, 0), "west"),
    ((1, 0, 0), "east"),
)


def IsShellBlock(block_name):
    # type: (str) -> bool
    return block_name in SHELL_BLOCKS


def FormatRF(rf):
    # type: (float) -> str
    """电量格式化（与前置 FormatRF 同口径：k/M/G/T...）。"""
    suffixes = ("", "k", "M", "G", "T", "P", "E", "Z", "Y")
    d = 0
    rf = float(rf)
    while d < len(suffixes) - 1 and rf >= 1000:
        d += 1
        rf /= 1000.0
    return "%.2f %sRF" % (rf, suffixes[d])