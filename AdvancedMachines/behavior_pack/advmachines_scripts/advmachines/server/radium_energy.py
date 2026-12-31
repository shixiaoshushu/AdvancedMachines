# coding=utf-8
"""把电容库的电力接口接入 Radium 兼容层（`radium:energy`）。

背景
----
Radium（`radium_scripts`，关卡组件 `radium:transfer`）是可选的能量 / 流体 /
物品能力库：每个方块按 identifier 注册 provider，其它模组的 Radium 兼容传输
（例如前置电线的 radium 事务路径）通过
`api.query("radium:energy", dim, pos, face)` 拿到带事务语义的能量端点。

本附属的 29 台加工机器 + 3 台能量立方继承前置机器、登记在前置机器注册表里，
前置 `transferlib.discover` 会自动给它们登记 radium 端口。**只有电容库的
输入 / 输出口是例外**：它们被标成 `is_non_energy_machine = True`，走前置
`export.energy` 的旧外部端点（`capacitor_bank_energy_port.py`），Radium 查询
看不到它们。本模块补上这一层，两个接口口各注册一个 provider：

  * 电量镜像仍以控制器为准（框架方块实体是持久化真源）。每个控制器只建一个
    Radium Cell：`read` 读镜像总量，`apply` 把差值填 / 抽进框架镜像，
    `persist` 调 `FlushFrames()` 落盘；
  * 输入口只允许 insert，输出口只允许 extract；接口开关关闭、结构拆散或
    未绑定控制器时 provider 返回 None（等价于"这里不是能量端点"）；
  * 输入上限扣除控制器在途预留（`GetEnergyTransferLimits(5)[0]`），不会挤占
    旧端点票据退回需要的框架空间；输出上限是当前镜像存量；与接口"不设单口
    速率上限、只受框架容量 / 存量约束"的口径一致；
  * 搬运成功后通过 `on_insert` / `on_extract` 回写控制器的输入 / 输出统计，
    界面里的功率与累计量与原路径一致。

Radium 不存在、版本过低或组件不可用时什么都不做，本模块只看得到自己的依赖。
"""
from advmachines_scripts.advmachines.common.capacitor_bank_def import (
    IO_INPUT,
    IO_OUTPUT,
)
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.advmachines.common.modules import RequireModule
from advmachines_scripts.advmachines.server import engine_api as _engine
from advmachines_scripts.tooldelta.events.server.world import OnSimTickServerEvent

RADIUM_NAMESPACE = "radium"
RADIUM_COMPONENT = "transfer"
RADIUM_ENERGY = "radium:energy"
RADIUM_MIN_VERSION = (1, 1)
PROBE_PERIOD = 20
ST_SERVER_POOL = "skybluetech_scripts.skybluetech.server.machinery.core.pool"

_api = None
_pool = None
_probe_ticks = 0
_resolve_warned = False
_pool_warned = False
_inited = False


# ---------------------------------------------------------------- 查询工具
def _loaded_port(machine):
    # type: (object) -> bool
    if _pool is None:
        return False
    try:
        return (
            _pool.GetLoadedMachine(
                machine.dim, machine.x, machine.y, machine.z
            )
            is machine
        )
    except Exception:
        return False


def _io_enabled(machine):
    # type: (object) -> bool
    try:
        return bool(machine.io_enabled)
    except Exception:
        return False


def _bound_controller(machine):
    # type: (object) -> object
    """接口当前绑定的控制器；未绑定 / 已不是登记的当前实例时返回 None。"""
    try:
        controller = machine.getMachineRef()
    except Exception:
        return None
    if controller is None:
        return None
    try:
        if not controller._is_current():
            return None
    except Exception:
        return None
    return controller


def _port_valid(machine, controller, kind):
    # type: (object, object, str) -> bool
    if getattr(machine, "block_name", None) != kind:
        return False
    if not _loaded_port(machine) or not _io_enabled(machine):
        return False
    try:
        if machine.getMachineRef() is not controller:
            return False
    except Exception:
        return False
    try:
        return bool(controller._is_current())
    except Exception:
        return False


# ---------------------------------------------------------------- 控制器 Cell
def _controller_cell(api, controller):
    # type: (object, object) -> object
    """每个控制器一个 Radium Cell，映射到它的框架电量镜像。"""
    cached = getattr(controller, "_am_radium_cell", None)
    if cached is not None and cached[0] is api:
        return cached[1]

    def read():
        return int(controller._total_cache)

    def apply(state):
        state = int(state)
        current = int(controller._total_cache)
        if state == current:
            return
        if state > current:
            filled = controller._fill_frames(
                state - current, controller._frame_positions, controller._rf_cache
            )
            controller._total_cache += filled
        else:
            drained = controller._drain_frames(
                current - state, controller._frame_positions, controller._rf_cache
            )
            controller._total_cache -= drained
        if controller._total_cache != current:
            controller._dirty = True

    def persist():
        controller.FlushFrames()

    def valid():
        try:
            return bool(controller._is_current())
        except Exception:
            return False

    cell = api.create_cell(
        0, read=read, apply=apply, persist=persist, valid=valid, owner=controller
    )
    controller._am_radium_cell = (api, cell)
    return cell


def _note_input(controller):
    # type: (object) -> object
    def on_insert(amount):
        try:
            controller._input_sum += int(amount)
            controller._dirty = True
        except Exception:
            pass

    return on_insert


def _note_output(controller):
    # type: (object) -> object
    def on_extract(amount):
        try:
            controller._output_sum += int(amount)
            controller._dirty = True
        except Exception:
            pass

    return on_extract


# ---------------------------------------------------------------- 端口 Handler
def _port_handler(api, machine, controller, kind):
    # type: (object, object, object, str) -> object
    cell = _controller_cell(api, controller)
    cached = getattr(machine, "_am_radium_handler", None)
    if (
        cached is not None
        and cached[0] is api
        and cached[1] is controller
        and cached[2] is cell
        and cached[3] == kind
    ):
        return cached[4]

    def capacity(_cell):
        return controller._total_max()

    def valid():
        return _port_valid(machine, controller, kind)

    def limits():
        return controller.GetEnergyTransferLimits(5)

    if kind == IO_INPUT:
        def can_insert():
            return (
                _port_valid(machine, controller, kind)
                and controller.CanAccept()
                and controller.GetEnergyTransferLimits(5)[0] > 0
            )

        handler = api.create_energy_handler(
            (cell,),
            capacity,
            can_insert=can_insert,
            can_extract=False,
            max_insert=lambda: limits()[0],
            on_insert=_note_input(controller),
            valid=valid,
            owner=controller,
        )
    else:
        def can_extract():
            return (
                _port_valid(machine, controller, kind)
                and controller.CanSupply()
                and controller.GetEnergyTransferLimits(5)[1] > 0
            )

        handler = api.create_energy_handler(
            (cell,),
            capacity,
            can_insert=False,
            can_extract=can_extract,
            max_extract=lambda: limits()[1],
            on_extract=_note_output(controller),
            valid=valid,
            owner=controller,
        )
    machine._am_radium_handler = (api, controller, cell, kind, handler)
    return handler


def _resolve(dimension, pos, face, kind):
    # type: (int, object, object, str) -> object
    global _resolve_warned
    api = _api
    if api is None or _pool is None:
        return None
    try:
        x, y, z = pos
        machine = _pool.GetLoadedMachine(dimension, x, y, z)
    except Exception:
        return None
    if machine is None or getattr(machine, "block_name", None) != kind:
        return None
    if not _io_enabled(machine):
        return None
    controller = _bound_controller(machine)
    if controller is None:
        return None
    try:
        return _port_handler(api, machine, controller, kind)
    except Exception as error:
        if not _resolve_warned:
            _resolve_warned = True
            log_error("radium bridge: build handler failed: %r", error)
        return None


def _provide_input(dimension, pos, face=None):
    return _resolve(dimension, pos, face, IO_INPUT)


def _provide_output(dimension, pos, face=None):
    return _resolve(dimension, pos, face, IO_OUTPUT)


# ---------------------------------------------------------------- 探测与注册
def _valid_version(component):
    version = getattr(component, "API_VERSION", ())
    try:
        if not version or version[0] != 1 or tuple(version[:2]) < RADIUM_MIN_VERSION:
            return False
    except Exception:
        return False
    try:
        # 和前置一样先确认事务管理器可用（组件被销毁/未初始化时会抛错）。
        with component.open_transaction():
            pass
    except Exception:
        return False
    return True


def TryAttach():
    # type: () -> bool
    """探测 Radium 组件并注册两个接口的 provider；成功返回 True。"""
    global _api, _pool, _pool_warned
    if _api is not None:
        return True
    candidate = _engine.LevelComponent(RADIUM_NAMESPACE, RADIUM_COMPONENT)
    if candidate is None or not _valid_version(candidate):
        return False
    if _pool is None:
        try:
            _pool = RequireModule(ST_SERVER_POOL)
        except Exception as error:
            if not _pool_warned:
                _pool_warned = True
                log_error("radium bridge: machinery pool unavailable: %r", error)
            return False
    capability = getattr(candidate, "ENERGY", RADIUM_ENERGY)
    providers = ((IO_INPUT, _provide_input), (IO_OUTPUT, _provide_output))
    registered = 0
    for block_name, provider in providers:
        try:
            candidate.register_provider(capability, block_name, provider)
            registered += 1
        except ValueError as error:
            # 同一 block 已登记了别的 provider（脚本热重载 / 其它集成）。
            # Radium 的登记表是进程级的，这里沿用已有登记，不影响运行。
            registered += 1
            log_info(
                "radium bridge: %s kept existing provider (%s)", block_name, error
            )
        except Exception as error:
            log_error("radium bridge: register %s failed: %r", block_name, error)
    if registered == 0:
        return False
    _api = candidate
    log_info(
        "radium bridge attached: API %s, blocks=%s",
        ".".join(str(v) for v in getattr(candidate, "API_VERSION", ())),
        ", ".join(name for name, _ in providers),
    )
    return True


def _on_tick(_event=None):
    # type: (object) -> None
    global _probe_ticks
    if _api is not None:
        return
    _probe_ticks += 1
    if _probe_ticks % PROBE_PERIOD != 1:
        return
    try:
        TryAttach()
    except Exception as error:
        log_error("radium bridge: probe failed: %r", error)


def Init():
    # type: () -> None
    global _inited
    if _inited:
        return
    _inited = True
    try:
        OnSimTickServerEvent.Listen()(_on_tick)
    except Exception as error:
        log_error("radium bridge: cannot listen tick: %r", error)
