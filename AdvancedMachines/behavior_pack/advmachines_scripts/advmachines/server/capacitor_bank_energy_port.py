# coding=utf-8
"""把电容库输入/输出口注册成前置的「外部能量端点」。

问题背景（2026-12 实测：输出口只能给极少数方块供电）
------------------------------------------------------
前置在发现 radium 传输组件后，会遍历自己的机器注册表，把同时满足
「不是非能源机器」+「方块带 redstoneflux_provider / redstoneflux_accepter 标签」
的机器登记成 radium 能量端口（见前置 transferlib.discover / energy_port）。
radium 端口内部是拿**机器自己的 `store_rf` 单元格**做结算的：

    machine._radium_rf = api.create_cell(0, read=lambda: int(machine.store_rf), ...)

电容库的电量存在框架方块实体里，接口自身 `store_rf_max = 1`、`store_rf` 恒为 0。
于是 radium 侧的端口：

    输出口   可用余额 = 0  ->  api.distribute_energy 抽取恒为 0
    输入口   单元格容量 = 1 ->  一次事务最多只能进 1 RF

而少数还能工作的消费者（部分多方块端口、虚空放电器）走的是
`energy.GetEnergyHandler` 的原生 `_MachineHandler` 分支 —— 它会调用我们重写过的
`TakeoutPower` / `GivebackPower`，所以看起来"只有它们能拿到电"。

修法
----
改用前置 `server/export/energy.py` 提供的**外部端点**扩展口（这套接口本来就是
给"不注册成前置机器"的方块用的）：

1. 两个接口类标记 `is_non_energy_machine = True` —— 前置不再给它们登记 radium 端口；
2. 这里用 `RegisterEnergyProvider(owner, block_ids, resolver)` 注册自己的端点；
3. 端点的 canExtract / insert 直接转发控制器，真正的电量仍只存在框架里；
4. 端点被 `_ExternalHandler` 包着（它要求 canReceive / canExtract / insert /
   prepareExtract / storageIdentity），所以这里每个方法都做防御式 try，
   任何异常都退化成"这次不搬"，不能被前置判成 provider 失效而整体禁用。

无论 radium 在不在，电线都会走 `distribute_legacy` + 我们的端点，
两个方向的行为因此是一致的。
"""
from advmachines_scripts.advmachines.common.capacitor_bank_def import (
    IO_INPUT,
    IO_OUTPUT,
)
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.advmachines.common.modules import RequireModule

ST_SERVER_EXPORT_ENERGY = "skybluetech_scripts.skybluetech.server.export.energy"
ST_SERVER_POOL = "skybluetech_scripts.skybluetech.server.machinery.core.pool"

OWNER = "advmachines:capacitor_bank"
STORAGE_KIND = "advmachines:capacitor_bank"

_energy = None
_pool = None
_token = None


def _safe_int(value, default=0):
    # type: (object, int) -> int
    try:
        return int(value)
    except Exception:
        return default


class _Extraction(object):
    """一次抽取的票据：finish(实际成交) 时把差额退回框架。

    与前置 `energy._Extraction` 同协议：prepareExtract 已经真的把电从框架里抽走，
    结算时只退没送出去的部分。放在这里而不是复用前置类，是因为前置那个是私有的
    （下划线开头），跨包引用会在主包重构时直接崩。
    """

    __slots__ = ("amount", "_controller", "_closed", "_epoch")

    def __init__(self, controller, amount):
        self.amount = amount
        self._controller = controller
        self._closed = False
        # 记住开票时的结构代次：结构截断时控制器会把在途电量统一退回框架，
        # 这张票之后再 finish 就不能重复退（SettleExtract 会按 epoch 拒绝）。
        self._epoch = getattr(controller, "_epoch", 0)

    def finish(self, accepted):
        # type: (int) -> bool
        if self._closed:
            return True
        self._closed = True
        controller = self._controller
        self._controller = None
        accepted = _safe_int(accepted, 0)
        if accepted < 0:
            accepted = 0
        elif accepted > self.amount:
            accepted = self.amount
        if controller is not None:
            try:
                # 结算整笔票据：accepted 送出，其余退回并释放全部预留额度。
                # 不能只退"没送出去的那部分"，否则送出去的量会永久占住预留空间。
                controller.SettleExtract(self.amount, accepted, self._epoch)
            except Exception as error:
                log_error("capacitor bank: settle failed: %r", error)
        return True


class _PortBase(object):
    """两个接口共用：定位控制器、判断开关与结构状态。"""

    __slots__ = ("_machine",)

    def __init__(self, machine):
        self._machine = machine

    def _controller(self):
        try:
            return self._machine.getMachineRef()
        except Exception:
            return None

    def _ready(self):
        # type: () -> object
        machine = self._machine
        try:
            if not machine.io_enabled:
                return None
        except Exception:
            return None
        controller = self._controller()
        if controller is None:
            return None
        return controller

    def storageIdentity(self):
        controller = self._controller()
        if controller is None:
            return None
        # 输入口与输出口指向同一个控制器 -> 前置据此禁止"自己给自己充电"
        return (STORAGE_KIND, id(controller))

    def acceptsActivePush(self):
        return False


class _InputPort(_PortBase):
    """电力输入口：外界只能往里塞电。"""

    __slots__ = ()

    def canReceive(self):
        controller = self._ready()
        return bool(controller is not None and controller.CanAccept())

    def canExtract(self):
        return False

    def acceptsActivePush(self):
        return True

    def insert(self, amount):
        # type: (int) -> int
        amount = _safe_int(amount, 0)
        if amount <= 0:
            return 0
        controller = self._ready()
        if controller is None:
            return 0
        try:
            _ok, leftover = controller.AddPower(amount)
        except Exception as error:
            log_error("capacitor bank: input insert failed: %r", error)
            return 0
        accepted = amount - _safe_int(leftover, amount)
        if accepted < 0:
            accepted = 0
        elif accepted > amount:
            accepted = amount
        return accepted

    def prepareExtract(self, amount):
        return None


class _OutputPort(_PortBase):
    """电力输出口：外界只能从里抽电。"""

    __slots__ = ()

    def canReceive(self):
        return False

    def canExtract(self):
        controller = self._ready()
        return bool(controller is not None and controller.CanSupply())

    def insert(self, amount):
        return 0

    def prepareExtract(self, amount):
        # type: (int) -> object
        amount = _safe_int(amount, 0)
        if amount <= 0:
            return None
        controller = self._ready()
        if controller is None:
            return None
        try:
            taken = _safe_int(controller.TakeoutPower(amount), 0)
        except Exception as error:
            log_error("capacitor bank: output extract failed: %r", error)
            return None
        if taken <= 0:
            # 与前置同款收尾：0 也要结算一次，清掉记账里的"上次取电量"
            try:
                controller.GivebackPower(0)
            except Exception:
                pass
            return None
        if taken > amount:
            taken = amount
        return _Extraction(controller, taken)


def _loaded_machine(dimension, x, y, z):
    if _pool is None:
        return None
    try:
        return _pool.GetLoadedMachine(dimension, x, y, z)
    except Exception:
        return None


def _resolve(position, dimension, face):
    """给前置的 resolver：按坐标取机器实例，再按方块名给对应端点。"""
    try:
        x, y, z = position
    except Exception:
        return None
    machine = _loaded_machine(dimension, x, y, z)
    if machine is None:
        return None
    name = getattr(machine, "block_name", "")
    if name == IO_INPUT:
        port = getattr(machine, "_am_input_port", None)
        if port is None:
            port = machine._am_input_port = _InputPort(machine)
        return port
    if name == IO_OUTPUT:
        port = getattr(machine, "_am_output_port", None)
        if port is None:
            port = machine._am_output_port = _OutputPort(machine)
        return port
    return None


def Register():
    # type: () -> bool
    """注册外部能量端点；主包没有这套导出时返回 False（调用方不切非能源标记）。"""
    global _energy, _pool, _token, _inited
    if _token is not None:
        return True

    try:
        _energy = RequireModule(ST_SERVER_EXPORT_ENERGY)
    except Exception as error:
        log_error("capacitor bank: energy export unavailable: %r", error)
        _energy = None
    if _energy is None or not hasattr(_energy, "RegisterEnergyProvider"):
        log_error(
            "capacitor bank: 前置没有 export.energy.RegisterEnergyProvider，"
            "接口继续走机器端点（老版本行为）"
        )
        return False

    try:
        _pool = RequireModule(ST_SERVER_POOL)
    except Exception as error:
        log_error("capacitor bank: machinery pool unavailable: %r", error)
        return False

    try:
        _token = _energy.RegisterEnergyProvider(
            OWNER, (IO_INPUT, IO_OUTPUT), _resolve
        )
    except Exception as error:
        # 热重载时前置的登记表还在（同一进程），它会对同一个 owner 抛
        # "already registered"。旧 resolver 只调实例方法，和我们的新类兼容，
        # 所以这里按成功处理，否则热重载会让接口又退回漏电的机器端点。
        if "already registered" in str(error):
            log_info(
                "capacitor bank: 外部能量端点已登记（热重载沿用旧 resolver）"
            )
            _token = "existing"
            return True
        log_error("capacitor bank: RegisterEnergyProvider failed: %r", error)
        _token = None
        return False

    log_info("capacitor bank: external energy provider registered")
    return True


def RefreshAt(dimension, x, y, z):
    """结构成型/开关变化后让电线重新判定这个接口是供端还是受端。

    前置的接入点是在"连接建立"时分类的：结构没成型时 canExtract 为 False，
    线不会把它当输出口；成型后必须主动刷一次，否则要等玩家重接电线。
    """
    if _energy is None:
        return
    refresh = getattr(_energy, "RefreshEnergyConnections", None)
    if refresh is None:
        return
    try:
        refresh((x, y, z), dimension)
    except Exception as error:
        log_error("capacitor bank: refresh connections failed: %r", error)
