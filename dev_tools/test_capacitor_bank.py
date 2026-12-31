# -*- coding: utf-8 -*-
"""电容库的离线自检（不需要启动游戏）。

用假前置验证：
    1. 4 个类注册成功，block_name / 容量 / 面模式 / bound_ui 正确；
    2. 结构判定：2 框架 + 1 控制器成型；1 框架不成型；双控制器不成型；
       接口数量不限；未加载区块边缘判未成型；
       **框架没有机器实例也能成型**（控制器按坐标认框架，不依赖实例）；
    3. 电量守恒：AddPower 顺序充入、TakeoutPower 顺序抽出、GivebackPower 退回，
       总电量 = 各框架方块实体电量之和，聚合值即时刷新；
    4. 接口转发：未绑定拒收/拒供，绑定后原样转发控制器（不设单口上限）；
    5. 接口独立开关：关掉输入口后拒收、关掉输出口后拒供，互不影响；
    6. 拆框架后上限即时缩小（UI 热更新的数据源）。

用法：
    python dev_tools/test_capacitor_bank.py
"""
from __future__ import print_function

import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
# 兼容两种工程布局：脚本在 <工程>/dev_tools（旧）或 <工作目录>/dev_tools（新，
# 工程内容放在 AdvancedMachines/ 下）
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt
SCRIPTS = os.path.join(ROOT, "behavior_pack", "advmachines_scripts")
sys.path.insert(0, os.path.dirname(SCRIPTS))

FAILS = []


def check(cond, msg):
    if cond:
        return True
    FAILS.append(msg)
    print("  FAIL", msg)
    return False


class FakeBData(object):
    """真实引擎的方块实体数据 BlockEntityData。

    两个关键特征必须照抄，否则自检会掩盖真实缺陷：
      1. 只支持下标读写，**没有 .get()**（写成 .get() 应当直接 AttributeError）；
      2. 不存在的键返回 None，不是 KeyError。
    """

    def __init__(self, initial=None):
        self._values = dict(initial or {})

    def __getitem__(self, key):
        return self._values.get(key)

    def __setitem__(self, key, value):
        self._values[key] = value

    def __contains__(self, key):
        return key in self._values

    def __repr__(self):
        return "FakeBData(%r)" % (self._values,)


# ------------------------------------------------------------ 假世界
WORLD = {}  # (dim,x,y,z) -> block name
BLOCK_ENTITY_DATA = {}  # (dim,x,y,z) -> FakeBData
UNLOADED_CHUNKS = set()  # (dim, chunkx, chunkz) 显式标记未加载
BLOCK_STATES = {}  # (dim,x,y,z) -> dict
MACHINES = {}  # (dim,x,y,z) -> machine instance


# 引擎调用计数：性能回归用。电容库的结算路径必须是 O(1)，
# 一旦有人把"遍历全部框架读电量"写回来，下面的断言会直接失败。
CALLS = {
    "GetBlockNew": 0, "GetBlockEntityData": 0, "SetBlockStates": 0,
    "CreateBlockInfo": 0, "CreateBlockState": 0, "CreateChunkSource": 0,
    "CreateBlockEntityData": 0,
}


def reset_calls():
    for key in CALLS:
        CALLS[key] = 0


class FakeBlockInfo(object):
    def GetBlockNew(self, pos, dim):
        CALLS["GetBlockNew"] += 1
        x, _y, z = pos
        # 真实引擎：已加载区块里读不到方块时返回的是 air，不是 None；
        # None 只代表"这个位置读不了"（区块未加载/正在退出）。
        # 这个区别很重要 —— 边界缓存只缓存"确实读到且不是外壳"的位置。
        if (dim, x // 16, z // 16) in UNLOADED_CHUNKS:
            return None
        name = WORLD.get((dim,) + tuple(pos))
        return {"name": name if name else "minecraft:air"}


class FakeBlockState(object):
    def GetBlockStates(self, pos, dim):
        return BLOCK_STATES.setdefault((dim,) + tuple(pos), {})

    def SetBlockStates(self, pos, states, dim):
        CALLS["SetBlockStates"] += 1
        BLOCK_STATES[(dim,) + tuple(pos)] = states


class FakeChunkSource(object):
    def CheckChunkState(self, dim, pos):
        x, _y, z = pos
        return (dim, x // 16, z // 16) not in UNLOADED_CHUNKS


class FakeBlockEntityData(object):
    """同一个位置始终返回同一个对象，模拟"读到的就是存档里那份"。"""

    def GetBlockEntityData(self, dim, pos):
        CALLS["GetBlockEntityData"] += 1
        key = (dim,) + tuple(pos)
        if key not in BLOCK_ENTITY_DATA:
            BLOCK_ENTITY_DATA[key] = FakeBData()
        return BLOCK_ENTITY_DATA[key]


class FakeDimension(object):
    def GetEntityDimensionId(self):
        return 0


class FakeCF(object):
    def CreateBlockInfo(self, level):
        CALLS["CreateBlockInfo"] += 1
        return FakeBlockInfo()

    def CreateBlockState(self, level):
        CALLS["CreateBlockState"] += 1
        return FakeBlockState()

    def CreateChunkSource(self, level):
        CALLS["CreateChunkSource"] += 1
        return FakeChunkSource()

    def CreateBlockEntityData(self, level):
        CALLS["CreateBlockEntityData"] += 1
        return FakeBlockEntityData()

    def CreateDimension(self, player_id):
        return FakeDimension()


# ------------------------------------------------------------ 假前置基类
class FakeBaseMachine(object):
    block_name = ""
    store_rf_max = 10000
    energy_io_mode = (0, 0, 0, 0, 0, 0)
    is_non_energy_machine = False
    _extra_block_names = {}
    bound_ui = None

    def __init__(self, dim, x, y, z, bdata):
        self.dim, self.x, self.y, self.z = dim, x, y, z
        self.xyz = (x, y, z)
        self.bdata = bdata
        self.deactive_flags = 0
        self.handler = FakeDispatcher()
        MACHINES[(dim, x, y, z)] = self

    @property
    def store_rf(self):
        # 前置就是这么读的：bdata 只支持下标，没有 .get()
        return self.bdata["store_rf"] or 0

    @store_rf.setter
    def store_rf(self, value):
        self.bdata["store_rf"] = value

    def SetDeactiveFlag(self, flag, flush=True):
        self.deactive_flags |= flag

    def UnsetDeactiveFlag(self, flag, flush=True):
        self.deactive_flags &= ~flag

    def IsActive(self):
        return self.deactive_flags == 0

    def CallSync(self):
        self.handler.CallOnSync()

    @classmethod
    def AddExtraMachineId(cls, id):
        cls._extra_block_names.setdefault(cls, []).append(id)


class FakeDispatcher(object):
    def __init__(self):
        self._click = []
        self._ticking = []
        self._sync = []
        self._unload = []
        self._destroy = []

    def SubscribeOnTicking(self, fn):
        self._ticking.append(fn)

    def SubscribeOnClick(self, fn):
        self._click.append(fn)

    def SubscribeOnSync(self, fn):
        self._sync.append(fn)

    def SubscribeOnUnload(self, fn):
        self._unload.append(fn)

    def SubscribeOnDestroy(self, fn):
        self._destroy.append(fn)

    def SubscribeOnDeactiveFlagsChanged(self, fn):
        pass

    def SubscribeOnInvalidateCaches(self, fn):
        pass

    def CallOnSync(self):
        for fn in self._sync:
            fn()

    def CallOnTicking(self):
        for fn in self._ticking:
            fn()


class FakeGUIControl(FakeBaseMachine):
    ui_sync = None

    def __init__(self, dim, x, y, z, bdata):
        super(FakeGUIControl, self).__init__(dim, x, y, z, bdata)


class FakeBasePowerProvider(FakeBaseMachine):
    def __init__(self, dim, x, y, z, bdata):
        super(FakeBasePowerProvider, self).__init__(dim, x, y, z, bdata)
        self._power_output_faces = tuple(
            i for i, n in enumerate(self.energy_io_mode) if n == 1
        )
        self._output_neighbors_cache = None

    def GeneratePower(self, rf):
        return False, rf

    def TakeoutPower(self, rf):
        return 0


class FakeBaseInterface(FakeBaseMachine):
    def __init__(self, dim, x, y, z, bdata):
        super(FakeBaseInterface, self).__init__(dim, x, y, z, bdata)
        self.machine_ref = None

    def getMachineRef(self):
        return self.machine_ref() if self.machine_ref is not None else None

    def SetMachineRef(self, machine):
        import weakref

        self.machine_ref = weakref.ref(machine)

    def UnsetMachineRef(self):
        self.machine_ref = None


class FakeOperationListener(FakeBaseMachine):
    @classmethod
    def ForOperation(cls, event, priority=0):
        def deco(fn):
            return fn

        return deco


class _FakeEvent(object):
    @classmethod
    def Listen(cls, priority=0):
        def deco(fn):
            return fn

        return deco

    def send(self, *a, **k):
        pass


REGISTERED_BY_NAME = {}  # block_name -> 机器类；main() 里 RegisterAll 之后填充


def _get_machine_without_cls(dim, x, y, z, block_id=None):
    """对齐前置 pool.GetMachineWithoutCls：缓存命中直接返回，否则按需创建。"""
    inst = MACHINES.get((dim, x, y, z))
    if inst is not None:
        return inst
    name = block_id or WORLD.get((dim, x, y, z))
    cls = REGISTERED_BY_NAME.get(name)
    if cls is None:
        return None
    key = (dim, x, y, z)
    if key not in BLOCK_ENTITY_DATA:
        BLOCK_ENTITY_DATA[key] = FakeBData()
    return cls(dim, x, y, z, BLOCK_ENTITY_DATA[key])


def flush_later():
    from advmachines_scripts.tooldelta.utils import timer

    while timer._later:
        fn, args = timer._later.pop(0)
        fn(*args)


def install_fakes():
    mod_log = types.ModuleType("mod_log")

    class _Logger(object):
        def info(self, *a):
            pass

        warning = info
        error = info
        debug = info

    mod_log.logger = _Logger()
    sys.modules["mod_log"] = mod_log

    for name, path in (
        ("advmachines_scripts", SCRIPTS),
        ("advmachines_scripts.advmachines",
         os.path.join(SCRIPTS, "advmachines")),
        ("advmachines_scripts.advmachines.common",
         os.path.join(SCRIPTS, "advmachines", "common")),
    ):
        pkg = types.ModuleType(name)
        pkg.__path__ = [path]
        sys.modules[name] = pkg

    # srv：CF / LEVEL_ID（旧模块仍保留，兼容直接引用它的代码）
    srv = types.ModuleType("advmachines_scripts.tooldelta.srv")
    srv.CF = FakeCF()
    srv.LEVEL_ID = 0
    sys.modules[srv.__name__] = srv

    # 新版 server/engine_api.py 直接走 mod.server.extraServerApi（现取工厂与关卡 id）
    mod = types.ModuleType("mod")
    mod.__path__ = []
    sys.modules["mod"] = mod
    mod_server = types.ModuleType("mod.server")
    mod_server.__path__ = []
    sys.modules["mod.server"] = mod_server
    api = types.ModuleType("mod.server.extraServerApi")
    api.GetEngineCompFactory = lambda: FakeCF()
    api.GetLevelId = lambda: 0
    sys.modules["mod.server.extraServerApi"] = api

    # utils.timer：ExecLater 进队列，由 flush_later 统一跑
    td = types.ModuleType("advmachines_scripts.tooldelta")
    td.__path__ = []
    sys.modules["advmachines_scripts.tooldelta"] = td
    td_internal = types.ModuleType("advmachines_scripts.tooldelta.internal")
    td_internal.InServerEnv = lambda: True
    td_internal.InClientEnv = lambda: False
    sys.modules[td_internal.__name__] = td_internal
    td_utils = types.ModuleType("advmachines_scripts.tooldelta.utils")
    td_utils.__path__ = []
    sys.modules["advmachines_scripts.tooldelta.utils"] = td_utils
    timer = types.ModuleType("advmachines_scripts.tooldelta.utils.timer")
    timer._later = []

    def ExecLater(t, fn, *args):
        timer._later.append((fn, args))

    timer.ExecLater = ExecLater
    sys.modules[timer.__name__] = timer

    # events.server / events.server.world：Listen 只登记不派发
    td_events = types.ModuleType("advmachines_scripts.tooldelta.events")
    td_events.__path__ = []
    sys.modules["advmachines_scripts.tooldelta.events"] = td_events

    td_basic = types.ModuleType("advmachines_scripts.tooldelta.events.basic")

    class CustomS2CEvent(object):
        def __init__(self, *a, **k):
            pass

        def send(self, client_id, *a, **k):
            pass

        def sendMulti(self, client_ids, *a, **k):
            pass

        @classmethod
        def Listen(cls, priority=0):
            def deco(fn):
                return fn

            return deco

    td_basic.CustomS2CEvent = CustomS2CEvent
    sys.modules[td_basic.__name__] = td_basic

    def _event_module(name, event_names):
        m = types.ModuleType(name)
        m.__path__ = []
        for ev in event_names:
            cls = type(str(ev), (_FakeEvent,), {})
            cls.name = ev
            setattr(m, ev, cls)
        sys.modules[name] = m
        return m

    server_events = _event_module(
        "advmachines_scripts.tooldelta.events.server",
        ("EntityPlaceBlockAfterServerEvent", "ServerPlaceBlockEntityEvent",
         "BlockRemoveServerEvent", "ServerBlockUseEvent",
         "BlockNeighborChangedServerEvent"),
    )
    world_events = _event_module(
        "advmachines_scripts.tooldelta.events.server.world",
        ("ChunkLoadedServerEvent", "ChunkAcquireDiscardedServerEvent"),
    )
    for ev in ("ChunkLoadedServerEvent", "ChunkAcquireDiscardedServerEvent"):
        setattr(server_events, ev, getattr(world_events, ev))

    general = types.ModuleType("advmachines_scripts.tooldelta.general")

    def ServerUninitCallback(priority=0):
        def deco(fn):
            return fn

        return deco

    general.ServerUninitCallback = ServerUninitCallback
    sys.modules[general.__name__] = general

    # 前置导出
    export = types.ModuleType(
        "skybluetech_scripts.skybluetech.server.export.machinery"
    )
    export.BaseMachine = FakeBaseMachine
    export.BasePowerProvider = FakeBasePowerProvider
    export.GUIControl = FakeGUIControl
    export.GUIControl = FakeGUIControl
    export.OperationListener = FakeOperationListener
    export.registered = []

    def register(cls):
        export.registered.append(cls)
        return cls

    export.RegisterMachine = register
    sys.modules[export.__name__] = export

    # 前置「外部能量端点」导出（server/export/energy.py）。
    # 这正是电容库接口实际走的通道：radium 端口会拿接口自己的 store_rf（恒 0）结算，
    # 所以必须由我们注册端点、把抽取/接收转发到控制器。
    energy = types.ModuleType(
        "skybluetech_scripts.skybluetech.server.export.energy"
    )
    energy.PROVIDERS = {}
    energy.REFRESHED = []

    def register_energy_provider(owner, block_ids, resolver):
        if owner in energy.PROVIDERS:
            raise ValueError("energy provider already registered")
        blocks = frozenset(block_ids)
        for entry in energy.PROVIDERS.values():
            if blocks & entry[0]:
                raise ValueError("energy blocks already registered")
        token = object()
        energy.PROVIDERS[owner] = (blocks, resolver, token)
        return token

    def refresh_energy_connections(position, dimension):
        energy.REFRESHED.append((dimension,) + tuple(position))
        return True

    energy.RegisterEnergyProvider = register_energy_provider
    energy.RefreshEnergyConnections = refresh_energy_connections
    sys.modules[energy.__name__] = energy

    # 真实前置的 interfaces 是**包**：__init__.py 只导出 8 个具体接口类，
    # BaseInterface 在子模块 interfaces/base_interface.py 里。
    # 这里照此结构搭，避免"从包里取 BaseInterface"这类路径错误被假前置掩盖。
    interfaces = types.ModuleType(
        "skybluetech_scripts.skybluetech.server.machinery.interfaces"
    )
    interfaces.__path__ = []
    interfaces.EnergyInputInterface = FakeBaseInterface
    interfaces.EnergyOutputInterface = FakeBasePowerProvider
    sys.modules[interfaces.__name__] = interfaces
    base_interface = types.ModuleType(
        interfaces.__name__ + ".base_interface"
    )
    base_interface.BaseInterface = FakeBaseInterface
    sys.modules[base_interface.__name__] = base_interface

    pool = types.ModuleType(
        "skybluetech_scripts.skybluetech.server.machinery.core.pool"
    )
    pool.GetLoadedMachine = lambda dim, x, y, z: MACHINES.get((dim, x, y, z))
    pool.GetMachineWithoutCls = _get_machine_without_cls
    sys.modules[pool.__name__] = pool

    flags = types.ModuleType(
        "skybluetech_scripts.skybluetech.common.define.flags"
    )
    flags.DEACTIVE_FLAG_STRUCTURE_BROKEN = 16
    sys.modules[flags.__name__] = flags

    basic_events = types.ModuleType(
        "skybluetech_scripts.skybluetech.common.events.machinery.basic"
    )

    class MachineryOperationC2S(_FakeEvent):
        extra_attrs = ()

        def __init__(self, x, y, z, player_id=""):
            self.x, self.y, self.z = x, y, z
            self.player_id = player_id

    basic_events.MachineryOperationC2S = MachineryOperationC2S
    sys.modules[basic_events.__name__] = basic_events

    import advmachines_scripts.advmachines.common.modules as modules
    modules.RequireModule = lambda path: sys.modules[path]
    modules.ImportModule = lambda path: sys.modules.get(path)

    import advmachines_scripts.advmachines.common.log as log_mod
    log_mod.log_info = lambda *a, **k: None
    log_mod.log_error = lambda fmt, *a: print("  [error]", fmt % a if a else fmt)


# ------------------------------------------------------------ 世界搭建
def _forget_pos(dim, x, y, z):
    """模拟放置/拆除事件对结构缓存的失效：真实路径由 _queue_recheck 做。"""
    try:
        from advmachines_scripts.advmachines.server import capacitor_banks as _cb
    except Exception:
        return
    for key in tuple(getattr(_cb, "_controllers", {})):
        if key[0] != dim:
            continue
        ctrl = _cb._controllers.get(key)
        if ctrl is not None:
            ctrl.ForgetBlock(x, y, z)


def remove(dim, x, y, z):
    """拆掉一个方块（WORLD + 机器实例 + 缓存失效），模拟 BlockRemoveServerEvent。"""
    WORLD.pop((dim, x, y, z), None)
    MACHINES.pop((dim, x, y, z), None)
    _forget_pos(dim, x, y, z)


def put(dim, x, y, z, name, cls=None):
    WORLD[(dim, x, y, z)] = name
    _forget_pos(dim, x, y, z)
    if cls is not None:
        key = (dim, x, y, z)
        if key not in BLOCK_ENTITY_DATA:
            BLOCK_ENTITY_DATA[key] = FakeBData()
        return cls(dim, x, y, z, BLOCK_ENTITY_DATA[key])
    return None


def frame_rf(dim, x, y, z):
    data = BLOCK_ENTITY_DATA.get((dim, x, y, z))
    return int((data["store_rf"] if data is not None else 0) or 0)


def main():
    install_fakes()

    from advmachines_scripts.advmachines.common.capacitor_bank_def import (
        CONTROLLER, FRAME, IO_INPUT, IO_OUTPUT,
        FRAME_CAPACITY, STATE_OK, STATE_NO_FRAME,
        STATE_MULTI_CONTROLLER, STATE_UNLOADED,
        K_TOTAL_STORE, K_TOTAL_MAX, K_FRAME_COUNT,
        K_IO_TOTAL_STORE, K_IO_TOTAL_MAX, K_IO_LINKED, K_IO_ENABLE,
        UI_KEY, UI_KEY_INPUT, UI_KEY_OUTPUT,
    )
    from advmachines_scripts.advmachines.server import capacitor_banks as cb

    print("== 注册 ==")
    cb.RegisterAll()
    for cls in cb._registered:
        REGISTERED_BY_NAME[cls.block_name] = cls
    flush_later()
    check(len(cb._registered) == 4, "应注册 4 个类，实际 %d" % len(cb._registered))
    names = set(c.block_name for c in cb._registered)
    check(names == {FRAME, CONTROLLER, IO_INPUT, IO_OUTPUT}, "方块名不齐: %s" % names)

    Frame = next(c for c in cb._registered if c.block_name == FRAME)
    Controller = next(c for c in cb._registered if c.block_name == CONTROLLER)
    IoIn = next(c for c in cb._registered if c.block_name == IO_INPUT)
    IoOut = next(c for c in cb._registered if c.block_name == IO_OUTPUT)

    print("== 类属性 ==")
    check(Frame.store_rf_max == FRAME_CAPACITY == 12000000, "框架容量应为 1200 万")
    check(Controller.is_non_energy_machine, "控制器不应直接接电网")
    check(IoOut.energy_io_mode == (1,) * 6, "输出口六面应为供电模式")
    check(IoIn.energy_io_mode == (0,) * 6, "输入口六面应为受电模式")
    # 界面走方块自带的 netease:block_container.screen_name（自定义容器），
    # 不再由服务端 PushUIRequest 推送 —— 前置 tooldelta 也监听那个事件，
    # 查不到我们的 key 会抛 ValueError 并打断后续派发。
    check(Controller.bound_ui is None, "控制器不应再走 PushUIRequest 推送")
    check(IoIn.bound_ui is None, "输入口不应再走 PushUIRequest 推送")
    check(IoOut.bound_ui is None, "输出口不应再走 PushUIRequest 推送")
    check(Controller.ui_key == UI_KEY, "控制器界面 key 不对: %s" % Controller.ui_key)
    check(IoIn.ui_key == UI_KEY_INPUT, "输入口界面 key 不对: %s" % IoIn.ui_key)
    check(IoOut.ui_key == UI_KEY_OUTPUT, "输出口界面 key 不对: %s" % IoOut.ui_key)

    print("== 结构判定（框架无实例） ==")
    dim = 0
    # 控制器 (0,0,0)，框架 (1,0,0)/(2,0,0) —— 框架故意不创建实例
    ctrl = put(dim, 0, 0, 0, CONTROLLER, Controller)
    put(dim, 1, 0, 0, FRAME)
    put(dim, 2, 0, 0, FRAME)
    io_in = put(dim, 0, 0, 1, IO_INPUT, IoIn)
    io_out = put(dim, 0, 0, -1, IO_OUTPUT, IoOut)
    flush_later()
    ctrl.RecheckStructure()
    check(ctrl._state == STATE_OK,
          "2 框架 + 1 控制器应成型（框架无实例），state=%d" % ctrl._state)
    check(len(ctrl._frame_positions) == 2, "应接入 2 框架")
    check(io_in.getMachineRef() is ctrl, "输入口应绑定控制器")
    check(io_out.getMachineRef() is ctrl, "输出口应绑定控制器")
    check(ctrl.bdata[K_TOTAL_MAX] == 2 * FRAME_CAPACITY, "总上限应为 2400 万")
    check(io_in.bdata[K_IO_LINKED] is True, "接口应标记已接入")
    check(io_in.bdata[K_IO_TOTAL_MAX] == 2 * FRAME_CAPACITY, "接口应同步总上限")

    print("== 充放电与守恒 ==")
    # 统一按 FRAME_CAPACITY 写，以后调容量不用再改这里
    cap = FRAME_CAPACITY
    ok, overflow = ctrl.AddPower(cap * 2 + cap // 2)
    check(ok and overflow == cap // 2,
          "充满后应溢出半个框架容量，实际 %r" % (overflow,))
    ctrl.FlushFrames()  # 净额结算在 tick 末落盘，测试里手动触发
    check(frame_rf(dim, 1, 0, 0) == FRAME_CAPACITY
          and frame_rf(dim, 2, 0, 0) == FRAME_CAPACITY,
          "两个框架都应充满: f1=%d f2=%d"
          % (frame_rf(dim, 1, 0, 0), frame_rf(dim, 2, 0, 0)))
    ctrl._write_aggregates()  # 聚合值是节流写回的，这里手动等价触发一次
    check(ctrl.bdata[K_TOTAL_STORE] == cap * 2, "聚合电量应为 2 个框架")
    check(io_in.bdata[K_IO_TOTAL_STORE] == cap * 2, "接口应同步聚合电量")

    taken = ctrl.TakeoutPower(cap + cap // 2)
    check(taken == cap + cap // 2, "应取出 1.5 个框架容量，实际 %d" % taken)
    ctrl.FlushFrames()
    check(frame_rf(dim, 1, 0, 0) == 0 and frame_rf(dim, 2, 0, 0) == cap // 2,
          "应按顺序抽出: f1=%d f2=%d"
          % (frame_rf(dim, 1, 0, 0), frame_rf(dim, 2, 0, 0)))
    giveback = cap // 4
    ctrl.GivebackPower(giveback)
    ctrl.FlushFrames()
    total = frame_rf(dim, 1, 0, 0) + frame_rf(dim, 2, 0, 0)
    check(total == cap // 2 + giveback, "退回应守恒，实际 %d" % total)
    ctrl.GivebackPower(0)  # 无退回，不应改变电量
    ctrl.FlushFrames()
    total = frame_rf(dim, 1, 0, 0) + frame_rf(dim, 2, 0, 0)
    check(total == cap // 2 + giveback, "rf=0 结算不应改变电量，实际 %d" % total)

    print("== 接口转发（不设上限） ==")
    lone_in = IoIn(dim, 9, 9, 9, FakeBData())
    ok, ov = lone_in.AddPower(1000)
    check(not ok and ov == 1000, "未绑定输入口应拒收")
    check(lone_in.GetEnergyTransferLimits(5) == (0, 0), "未绑定应返回 0 上限")
    lone_out = IoOut(dim, 8, 9, 9, FakeBData())
    check(lone_out.TakeoutPower(1000) == 0, "未绑定输出口应拒供")

    # 清空后测不截断（直接改方块实体，需要重建电量镜像才可见）
    for pos in ((1, 0, 0), (2, 0, 0)):
        BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = 0
    ctrl.ResyncFrames(flush=False)  # 外部写入：以方块实体为准
    incoming, _o = io_in.GetEnergyTransferLimits(5)
    check(incoming == 2 * FRAME_CAPACITY,
          "输入口上限应等于框架剩余空间，实际 %d" % incoming)
    ok, ov = io_in.AddPower(10 ** 9)
    check(10 ** 9 - ov == 2 * FRAME_CAPACITY,
          "输入口不应截断，应充满两个框架，实际充入 %d" % (10 ** 9 - ov))
    incoming_full, _o2 = io_in.GetEnergyTransferLimits(5)
    check(incoming_full == 0, "充满后输入上限应为 0，实际 %d" % incoming_full)

    for pos in ((1, 0, 0), (2, 0, 0)):
        BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = FRAME_CAPACITY
    ctrl.ResyncFrames(flush=False)
    _i, outgoing = io_out.GetEnergyTransferLimits(5)
    check(outgoing == 2 * FRAME_CAPACITY,
          "输出口上限应等于框架现有电量，实际 %d" % outgoing)
    taken = io_out.TakeoutPower(10 ** 9)
    check(taken == 2 * FRAME_CAPACITY,
          "输出口不应截断，应取走全部电量，实际 %d" % taken)
    _i2, outgoing_empty = io_out.GetEnergyTransferLimits(5)
    check(outgoing_empty == 0, "抽空后输出上限应为 0，实际 %d" % outgoing_empty)

    print("== 接口独立开关 ==")
    for pos in ((1, 0, 0), (2, 0, 0)):
        BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = 0
    ctrl.ResyncFrames(flush=False)
    check(io_in.io_enabled is True, "输入口默认应允许输入")
    io_in.io_enabled = False
    ok, ov = io_in.AddPower(1000)
    check(not ok and ov == 1000, "关闭的输入口应拒收")
    check(io_in.GetEnergyTransferLimits(5)[0] == 2 * FRAME_CAPACITY,
          "关闭只影响通流，不应影响上限显示")
    io_in.io_enabled = True
    ok, _ov = io_in.AddPower(1000)
    check(ok, "重新打开后应恢复收电")

    for pos in ((1, 0, 0), (2, 0, 0)):
        BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = FRAME_CAPACITY
    ctrl.ResyncFrames(flush=False)
    check(io_out.io_enabled is True, "输出口默认应允许输出")
    io_out.io_enabled = False
    check(io_out.TakeoutPower(1000) == 0, "关闭的输出口应拒供")
    io_out.io_enabled = True
    check(io_out.TakeoutPower(1000) == 1000, "重新打开后应恢复供电")
    # 两个接口的开关互不影响
    check(io_in.bdata[K_IO_ENABLE] is True and io_out.bdata[K_IO_ENABLE] is True,
          "两个接口的开关应各自独立")

    print("== 外部能量端点（绕过 radium 的 store_rf） ==")
    # 上一节直接改过框架方块实体，先把电量镜像校正回来再测端点
    ctrl.ResyncFrames()
    energy_mod = sys.modules[
        "skybluetech_scripts.skybluetech.server.export.energy"
    ]
    entry = energy_mod.PROVIDERS.get("advmachines:capacitor_bank")
    check(entry is not None, "应注册外部能量端点 advmachines:capacitor_bank")
    if entry is None:
        print("FAILED: 端点没注册，后面的端点协议测试没有意义")
        return 1
    blocks, resolve, _token = entry
    check(blocks == frozenset((IO_INPUT, IO_OUTPUT)),
          "端点应覆盖输入/输出口两个方块，实际 %r" % (blocks,))
    # 这条是本轮缺陷的核心：注册成功后必须切非能源机器，否则前置会拿
    # store_rf_max=1 / store_rf=0 的接口当 radium 储能端点，输出口抽不出电。
    check(IoIn.is_non_energy_machine and IoOut.is_non_energy_machine,
          "注册成功后接口必须标成非能源机器（否则 radium 端口仍按 0 电结算）")
    check(IoOut.store_rf_max == 1,
          "接口自身仍不储电（store_rf_max=1），电量只在框架里")

    out_pos, in_pos = (0, 0, -1), (0, 0, 1)
    out_port = resolve(out_pos, dim, 1)
    in_port = resolve(in_pos, dim, 1)
    check(out_port is not None and in_port is not None, "两个点位都应解析出端点")
    check(out_port is resolve(out_pos, dim, 4),
          "同一个接口应复用同一个端点对象（每 tick 都会查）")

    check(out_port.canExtract(), "成型且有电时输出端点应可抽取")
    check(not out_port.canReceive(), "输出端点不应收电")
    check(out_port.insert(1000) == 0, "输出端点 insert 应恒为 0")
    check(in_port.canReceive(), "成型时输入端点应可接收")
    check(not in_port.canExtract(), "输入端点不应能抽取")
    check(out_port.storageIdentity() == in_port.storageIdentity(),
          "两个端点必须共享同一储能身份（前置据此禁止自己充自己）")

    # 抽取协议：prepareExtract 立即扣电，finish 只退没送出去的部分
    before_total = ctrl._total_cache
    ticket = out_port.prepareExtract(1000)
    check(ticket is not None and ticket.amount == 1000,
          "prepareExtract(1000) 应真的从框架抽走 1000，实际 %r"
          % (getattr(ticket, "amount", None),))
    check(ctrl._total_cache == before_total - 1000, "抽取后电量镜像应即时扣减")
    ticket.finish(400)
    check(ctrl._total_cache == before_total - 400,
          "只用 400 时应退回 600，实际 %d" % ctrl._total_cache)
    ticket.finish(400)  # 重复结算不能再退一次
    check(ctrl._total_cache == before_total - 400, "重复 finish 不应重复退款")

    accepted = in_port.insert(1000)
    check(accepted == 1000, "输入端点应全额接收，实际 %d" % accepted)

    print("== 端点遵守开关与结构状态 ==")
    io_out.io_enabled = False
    check(not out_port.canExtract() and out_port.prepareExtract(100) is None,
          "关闭的输出端点不应再供电")
    io_out.io_enabled = True
    io_in.io_enabled = False
    check(not in_port.canReceive() and in_port.insert(100) == 0,
          "关闭的输入端点不应再收电")
    io_in.io_enabled = True

    # 先放掉 1000 RF（票据结算为"全部送出"，退回 0），让库里有空间可收，
    # 否则"能否收电"本来就该是 False，测不出结构状态的影响。
    ctrl.TakeoutPower(1000)
    ctrl.GivebackPower(0)
    ctrl._state = STATE_NO_FRAME
    check(not out_port.canExtract() and not in_port.canReceive(),
          "未成型时两个端点都不应通流")
    ctrl._state = STATE_OK
    check(out_port.canExtract() and in_port.canReceive(), "恢复成型后应重新通流")

    print("== 端点不把异常抛给前置 ==")
    # 前置的 _ExternalHandler 一旦捕获到异常会永久禁用该 provider，
    # 所以端点内部必须自己吞掉控制器异常、退化成"这次不搬"。
    def _boom(_rf):
        raise RuntimeError("boom")

    original_add = ctrl.AddPower
    ctrl.AddPower = _boom
    check(in_port.insert(100) == 0, "控制器异常时插入端点应返回 0，不能抛异常")
    ctrl.AddPower = original_add

    original_take = ctrl.TakeoutPower
    ctrl.TakeoutPower = _boom
    check(out_port.prepareExtract(100) is None,
          "控制器异常时抽取端点应返回 None，不能抛异常")
    ctrl.TakeoutPower = original_take

    check(bool(energy_mod.REFRESHED),
          "结构成型/开关变化后应调用 RefreshEnergyConnections（否则电线不会重新分类）")

    print("== 结构变化热更新 ==")
    remove(dim, 2, 0, 0)
    ctrl.RecheckStructure()
    check(ctrl._state == STATE_NO_FRAME, "只剩 1 框架应判未成型")
    check(io_in.getMachineRef() is None, "未成型应解绑接口")
    check(io_in.bdata[K_IO_LINKED] is False, "接口应标记未接入")
    check(ctrl.bdata[K_TOTAL_MAX] == FRAME_CAPACITY, "上限应即时缩为 1 个框架")

    put(dim, 2, 0, 0, FRAME)
    put(dim, 3, 0, 0, FRAME)
    ctrl.RecheckStructure()
    check(ctrl._state == STATE_OK, "补回后应重新成型")
    check(ctrl.bdata[K_TOTAL_MAX] == 3 * FRAME_CAPACITY, "上限应即时增为 3 个框架")
    check(ctrl.bdata[K_FRAME_COUNT] == 3, "框架数应为 3")
    check(io_in.getMachineRef() is ctrl, "重新成型应重新绑定")

    print("== 双控制器 ==")
    ctrl2 = put(dim, 4, 0, 0, CONTROLLER, Controller)
    flush_later()
    ctrl.RecheckStructure()
    ctrl2.RecheckStructure()
    check(ctrl._state == STATE_MULTI_CONTROLLER, "连通域双控制器应判未成型")
    check(ctrl2._state == STATE_MULTI_CONTROLLER, "第二个控制器也应判未成型")
    remove(dim, 4, 0, 0)
    cb._controllers.pop((dim, 4, 0, 0), None)
    ctrl.RecheckStructure()
    check(ctrl._state == STATE_OK, "拆除多余控制器后应恢复成型")

    print("== 未加载区块边缘 ==")
    # 控制器 (14,0,0)，框架 (13,0,0)/(15,0,0)；(15,0,0) 的邻居 (16,0,0) 落在未加载区块
    UNLOADED_CHUNKS.add((dim, 1, 0))
    ctrl3 = put(dim, 14, 0, 0, CONTROLLER, Controller)
    put(dim, 13, 0, 0, FRAME)
    put(dim, 15, 0, 0, FRAME)
    flush_later()
    ctrl3.RecheckStructure()
    check(ctrl3._state == STATE_UNLOADED,
          "边缘未加载应判未成型，state=%d" % ctrl3._state)
    UNLOADED_CHUNKS.discard((dim, 1, 0))
    ctrl3.RecheckStructure()
    check(ctrl3._state == STATE_OK, "区块加载后应恢复成型")

    print("== 性能回归（结算路径不得遍历框架） ==")
    # 1) 引擎门面必须被缓存：每次调用都重新构造是纯粹的开销
    check(CALLS["CreateBlockInfo"] == 1,
          "CreateBlockInfo 应只构造 1 次（门面缓存），实际 %d" % CALLS["CreateBlockInfo"])
    check(CALLS["CreateBlockEntityData"] == 1,
          "CreateBlockEntityData 应只构造 1 次，实际 %d"
          % CALLS["CreateBlockEntityData"])
    # 2) 传输上限查询必须是 O(1)：走电量镜像，不读方块实体
    ctrl.ResyncFrames()
    ctrl._write_aggregates()
    before = CALLS["GetBlockEntityData"]
    for _ in range(200):
        ctrl.GetEnergyTransferLimits(5)
    delta = CALLS["GetBlockEntityData"] - before
    check(delta == 0,
          "传输上限查询不应读方块实体（应走电量镜像），实际 %d 次" % delta)
    # 3) 小额充放电只处理到满足为止，不遍历全部框架
    before = CALLS["GetBlockEntityData"]
    ctrl.AddPower(1000)
    delta = CALLS["GetBlockEntityData"] - before
    check(delta <= 2, "小额充电不应遍历全部框架，实际读 %d 次" % delta)
    ctrl._write_aggregates()
    before = CALLS["GetBlockEntityData"]
    ctrl.TakeoutPower(1000)
    delta = CALLS["GetBlockEntityData"] - before
    check(delta <= 2, "小额取电不应遍历全部框架，实际读 %d 次" % delta)

    print("== 结构重算开销（边界缓存 + 差额校正） ==")
    # 独立结构，避免前面用例的缓存/镜像互相干扰
    bx, bz = 40, 40
    ctrl4 = put(dim, bx, 0, bz, CONTROLLER, Controller)
    for i in range(1, 11):
        put(dim, bx + i, 0, bz, FRAME)
    flush_later()
    ctrl4.RecheckStructure()
    check(ctrl4._state == STATE_OK, "独立结构应成型，state=%d" % ctrl4._state)
    check(len(ctrl4._frame_positions) == 10, "应有 10 个框架")
    check(bool(ctrl4._known), "首次扫描应建立名字缓存")
    for i in range(1, 11):
        BLOCK_ENTITY_DATA[(dim, bx + i, 0, bz)]["store_rf"] = 1000
    ctrl4.ResyncFrames()

    # 1) 结构没变：一次重算不应产生任何引擎调用
    ctrl4._scan_count = 0
    reset_calls()
    ctrl4.RecheckStructure()
    check(CALLS["GetBlockNew"] == 0,
          "未变结构的重算不应探测方块，实际 %d 次" % CALLS["GetBlockNew"])
    check(CALLS["GetBlockEntityData"] == 0,
          "成员未变的重算不应读框架，实际 %d 次" % CALLS["GetBlockEntityData"])
    check(ctrl4._total_cache == 10000, "跳过重读不能改变镜像，实际 %d" % ctrl4._total_cache)

    # 2) 放一块：只探测新暴露的边界，只读新增的那一个框架
    new_pos = (bx + 11, 0, bz)
    put(dim, new_pos[0], 0, new_pos[2], FRAME)
    BLOCK_ENTITY_DATA.setdefault((dim,) + new_pos, FakeBData())["store_rf"] = 5000
    before_total = ctrl4._total_cache
    reset_calls()
    cb._queue_recheck(dim, new_pos[0], new_pos[1], new_pos[2])
    flush_later()
    check(ctrl4._state == STATE_OK and len(ctrl4._frame_positions) == 11,
          "放一块后应仍是 11 框架的成型结构")
    check(ctrl4._total_cache == before_total + 5000,
          "新增框架的电量应按差额并入镜像，实际 %d" % ctrl4._total_cache)
    check(CALLS["GetBlockEntityData"] == 1,
          "只应读新增的那 1 个框架，实际 %d 次" % CALLS["GetBlockEntityData"])
    # 这里同时含无缝贴图的邻域刷新（7 位置 × 7 读，与结构大小无关）；
    # 结构扫描本身只应当探测新暴露的那几个位置。
    check(1 <= CALLS["GetBlockNew"] <= 70,
          "放一块的探测数应与结构规模无关（≤70），实际 %d 次" % CALLS["GetBlockNew"])

    # 3) 拆一块：从镜像扣掉它那份，成员数即时回退
    before_total = ctrl4._total_cache
    remove(dim, new_pos[0], new_pos[1], new_pos[2])
    reset_calls()
    cb._queue_recheck(dim, new_pos[0], new_pos[1], new_pos[2])
    flush_later()
    check(len(ctrl4._frame_positions) == 10, "拆一块后应剩 10 框架")
    check(ctrl4._total_cache == before_total - 5000,
          "拆掉的框架电量应从镜像扣除，实际 %d" % ctrl4._total_cache)

    # 4) 没有事件通知的改动：普通重算看不到，全量校验必须捡回来
    sneaky = (bx + 11, 0, bz)
    ctrl4._scan_count = 0
    ctrl4.RecheckStructure()  # 先扫一次，把这个"拆掉后留下的空位"记成空气
    WORLD[(dim,) + sneaky] = FRAME  # 绕开 put()：模拟无事件的改动（/setblock、其他模组）
    BLOCK_ENTITY_DATA.setdefault((dim,) + sneaky, FakeBData())["store_rf"] = 7000
    ctrl4._scan_count = 0
    ctrl4.RecheckStructure()
    check(len(ctrl4._frame_positions) == 10,
          "缓存命中时不重扫已知空气（事件是主路径），实际 %d"
          % len(ctrl4._frame_positions))
    before_total = ctrl4._total_cache
    ctrl4._scan_count = cb._DEEP_SCAN_EVERY - 1
    reset_calls()
    ctrl4.RecheckStructure()
    check(len(ctrl4._frame_positions) == 11,
          "全量校验应捡回未通知的改动，实际 %d" % len(ctrl4._frame_positions))
    check(ctrl4._total_cache == before_total + 7000,
          "全量校验应把它的电量并进镜像，实际 %d" % ctrl4._total_cache)
    check(CALLS["GetBlockNew"] > 0, "全量校验必须真的重扫（探测数应大于 0）")
    check(CALLS["GetBlockEntityData"] == 11,
          "全量校验应重读全部 11 个框架，实际 %d" % CALLS["GetBlockEntityData"])

    # 5) 缓存失效接口：单点精确移除 / 整区块丢弃
    ctrl4._remember((0, 0, 0), "")
    check(ctrl4._known.get((0, 0, 0)) == "", "名字缓存应记下该位置")
    ctrl4.ForgetBlock(0, 0, 0)
    check((0, 0, 0) not in ctrl4._known, "ForgetBlock 应精确移除该位置")
    ctrl4._remember((1, 2, 3), "")
    ctrl4.ForgetChunk(0, 0)
    check((1, 2, 3) not in ctrl4._known, "ForgetChunk 应整桶丢弃该区块")

    print("== 净额结算 / 预留 / 统计（P0+P1） ==")
    nx, nz = 60, 60
    ctrl5 = put(dim, nx, 0, nz, CONTROLLER, Controller)
    for i in range(1, 5):
        put(dim, nx + i, 0, nz, FRAME)
    flush_later()
    ctrl5.RecheckStructure()
    full = 4 * FRAME_CAPACITY
    for i in range(1, 5):
        BLOCK_ENTITY_DATA[(dim, nx + i, 0, nz)]["store_rf"] = FRAME_CAPACITY
    ctrl5.ResyncFrames(flush=False)
    ctrl5._output_sum = 0
    ctrl5._input_sum = 0

    # 1) 抽满再全退回：净变化为 0 -> 一次落盘都不应该有
    reset_calls()
    taken = ctrl5.TakeoutPower(5000)
    ctrl5.SettleExtract(taken, 0)
    ctrl5.FlushFrames()
    check(taken == 5000, "应抽到 5000，实际 %d" % taken)
    check(CALLS["GetBlockEntityData"] == 0,
          "全退回的转移不应写框架（优化前 2 次），实际 %d 次"
          % CALLS["GetBlockEntityData"])
    check(ctrl5._total_cache == full, "全退回后电量应不变，实际 %d" % ctrl5._total_cache)
    check(ctrl5._reserved == 0, "票据结算后预留应归零，实际 %d" % ctrl5._reserved)
    check(ctrl5._output_sum == 0, "全退回不计输出，实际 %d" % ctrl5._output_sum)

    # 2) 部分消费：每触及一个框架写一次
    reset_calls()
    taken = ctrl5.TakeoutPower(5000)
    ctrl5.SettleExtract(taken, 1200)
    ctrl5.FlushFrames()
    check(CALLS["GetBlockEntityData"] == 1,
          "部分消费只应写 1 个框架（优化前 2 次），实际 %d 次"
          % CALLS["GetBlockEntityData"])
    check(ctrl5._total_cache == full - 1200,
          "只应扣掉送出去的 1200，实际 %d" % ctrl5._total_cache)
    check(ctrl5._output_sum == 1200,
          "输出统计应按实际送达记 1200，实际 %d" % ctrl5._output_sum)

    # 3) 预留占住空间：输入口不能把"可能要退回来"的空间吃掉
    ctrl5._output_sum = 0
    ctrl5.ResyncFrames(flush=False)
    taken = ctrl5.TakeoutPower(1000)
    incoming, _o = ctrl5.GetEnergyTransferLimits(5)
    ok, leftover = ctrl5.AddPower(full)
    check(leftover >= 1000,
          "输入不能吃掉预留空间（应剩 >=1000），实际剩 %d" % leftover)
    ctrl5.SettleExtract(taken, 0)
    check(ctrl5._total_cache == full,
          "退回后应刚好满库（不丢电），实际 %d" % ctrl5._total_cache)
    check(ctrl5._reserved == 0, "预留应归零，实际 %d" % ctrl5._reserved)

    # 4) 多票据交错：统计按增量记账，不再少算
    ctrl5._output_sum = 0
    ta = ctrl5.TakeoutPower(1000)
    tb = ctrl5.TakeoutPower(500)
    ctrl5.SettleExtract(ta, 800)
    ctrl5.SettleExtract(tb, 400)
    check(ctrl5._output_sum == 1200,
          "交错票据的实际送达应为 1200，实际 %d" % ctrl5._output_sum)
    check(ctrl5._total_cache == full - 1200,
          "交错结算后电量应只少 1200，实际 %d" % ctrl5._total_cache)
    check(ctrl5._reserved == 0, "两笔票据都应释放预留，实际 %d" % ctrl5._reserved)

    # 5) 结构断裂期间结算：退回不能丢电
    ctrl5._output_sum = 0
    before = ctrl5._total_cache
    taken = ctrl5.TakeoutPower(1000)
    ctrl5._state = STATE_NO_FRAME
    ctrl5.SettleExtract(taken, 0)
    check(ctrl5._total_cache == before,
          "断裂时退回不应丢电（%d vs %d）" % (ctrl5._total_cache, before))
    ctrl5._state = STATE_OK

    # 6) 脏数据清空后 flush 幂等
    ctrl5.FlushFrames()
    reset_calls()
    ctrl5.FlushFrames()
    check(CALLS["GetBlockEntityData"] == 0, "没有脏数据时 flush 不应写框架")

    # 8b) 票据泄漏（有预留、没结算）：结构重算时必须把在途电量退回框架
    ctrl5.ResyncFrames(flush=False)
    base_total = ctrl5._total_cache
    leaked = ctrl5.TakeoutPower(3000)
    check(leaked == 3000, "泄漏用例应先抽到 3000")
    ctrl5.RecheckStructure()  # 结构没变，但重算会清理孤儿预留
    check(ctrl5._reserved == 0, "重算后应在途预留清零，实际 %d" % ctrl5._reserved)
    check(ctrl5._total_cache == base_total,
          "在途电量应退回框架，总量应复原（%d vs %d）"
          % (ctrl5._total_cache, base_total))

    # 8) 旧协议一对（前置兜底路径）：Takeout(X) -> Giveback(退回量)
    #    必须按"整笔 X 关闭"结算，只释放退回量会让送出去的那部分永久占住库容。
    ctrl5.ResyncFrames(flush=False)
    base_total = ctrl5._total_cache
    ctrl5._output_sum = 0
    ctrl5.TakeoutPower(5000)
    ctrl5.GivebackPower(2000)  # 实际送出 3000
    check(ctrl5._reserved == 0,
          "旧协议结算后预留应归零，实际 %d" % ctrl5._reserved)
    check(ctrl5._total_cache == base_total - 3000,
          "旧协议应只扣实际送出的 3000，实际 %d" % ctrl5._total_cache)
    check(ctrl5._output_sum == 3000,
          "旧协议输出统计应为 3000，实际 %d" % ctrl5._output_sum)

    # 7) 票据没结算就被卸载：解绑前必须先落盘，否则这笔扣减丢失
    ctrl5.FlushFrames()  # 先把上一笔的净变化落盘，再取基准值
    before_bdata = frame_rf(dim, nx + 1, 0, nz)
    taken = ctrl5.TakeoutPower(3000)
    check(taken == 3000, "应抽到 3000，实际 %d" % taken)
    ctrl5._unbind_ios()
    # 这张票没有结算就卸载：电量必须退回框架（而不是把 3000 吞掉）
    check(frame_rf(dim, nx + 1, 0, nz) == before_bdata,
          "未结算票据在卸载时应退回框架（%d -> %d）"
          % (before_bdata, frame_rf(dim, nx + 1, 0, nz)))
    check(ctrl5._reserved == 0, "卸载后在途预留应清零，实际 %d" % ctrl5._reserved)


    print("== 反复截断 / 重建（玩家操作模拟，30 轮） ==")
    import random
    rnd = random.Random(20261212)
    bx, by, bz = 80, 0, 80
    ctrl6 = put(dim, bx, by, bz, CONTROLLER, Controller)
    line = []
    for i in range(1, 9):
        pos = (bx + i, by, bz)
        put(dim, pos[0], pos[1], pos[2], FRAME)
        line.append(pos)
    flush_later()
    ctrl6.RecheckStructure()
    for pos in line:
        BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = rnd.randrange(FRAME_CAPACITY + 1)
    ctrl6.ResyncFrames(flush=False)

    def _sum_frames(positions):
        ctrl6.FlushFrames()
        return sum(frame_rf(dim, p[0], p[1], p[2]) for p in positions)

    def _check_state(tag):
        check(ctrl6._state == STATE_OK, "%s: 结构应保持成型，实际 state=%d" % (tag, ctrl6._state))
        total = _sum_frames(ctrl6._frame_positions)
        check(ctrl6._total_cache == total,
              "%s: 镜像应等于框架之和（%d vs %d）" % (tag, ctrl6._total_cache, total))
        check(ctrl6._reserved == 0, "%s: 在途预留应清零，实际 %d" % (tag, ctrl6._reserved))
        check(not ctrl6._dirty_frames, "%s: 不应残留未落盘帧" % tag)

    err0 = len(FAILS)
    for round_id in range(30):
        # 1) 随机充放，制造未落盘的脏数据
        ctrl6.AddPower(rnd.randrange(0, FRAME_CAPACITY))
        tk = ctrl6.TakeoutPower(rnd.randrange(0, FRAME_CAPACITY))
        ctrl6.SettleExtract(tk, tk // 3)

        # 2) 截断：拆掉最后一帧（该帧必须带着它最新电量离场）
        if len(ctrl6._frame_positions) > 2:
            pos = ctrl6._frame_positions[-1]
            expect = ctrl6._rf_cache.get(pos)
            remove(dim, pos[0], pos[1], pos[2])
            cb._queue_recheck(dim, pos[0], pos[1], pos[2])
            flush_later()
            check(frame_rf(dim, pos[0], pos[1], pos[2]) == expect,
                  "第%d轮: 被拆框架应带上最新电量（%s vs %s）"
                  % (round_id, frame_rf(dim, pos[0], pos[1], pos[2]), expect))
            _check_state("第%d轮-拆尾帧" % round_id)

        # 3) 重建：在尾部补回一帧
        if len(ctrl6._frame_positions) < 9:
            pos = (bx + len(ctrl6._frame_positions) + 1, by, bz)
            put(dim, pos[0], pos[1], pos[2], FRAME)
            cb._queue_recheck(dim, pos[0], pos[1], pos[2])
            flush_later()
            _check_state("第%d轮-补帧" % round_id)

        # 4) 每 3 轮做一次"从中间截断"（结构被切成两半）
        if round_id % 3 == 2 and len(ctrl6._frame_positions) >= 5:
            mid = ctrl6._frame_positions[len(ctrl6._frame_positions) // 2]
            orphan_side = [p for p in ctrl6._frame_positions
                           if p[0] > mid[0]]
            expect_orphan = {p: ctrl6._rf_cache.get(p) for p in orphan_side}
            expect_mid = ctrl6._rf_cache.get(mid)
            remove(dim, mid[0], mid[1], mid[2])
            cb._queue_recheck(dim, mid[0], mid[1], mid[2])
            flush_later()
            # 控制器这一半必须自洽；被切走的一半保持各自电量（惰性存储）
            _check_state("第%d轮-中段截断" % round_id)
            for p, v in expect_orphan.items():
                check(frame_rf(dim, p[0], p[1], p[2]) == v,
                      "第%d轮: 孤岛帧电量应保持不变 %s（%s vs %s）"
                      % (round_id, p, frame_rf(dim, p[0], p[1], p[2]), v))
            check(frame_rf(dim, mid[0], mid[1], mid[2]) == expect_mid,
                  "第%d轮: 被拆的中段帧应带上最新电量" % round_id)
            # 把中段补回去，两半重新连成一个结构，电量必须全部回来
            put(dim, mid[0], mid[1], mid[2], FRAME)
            cb._queue_recheck(dim, mid[0], mid[1], mid[2])
            flush_later()
            _check_state("第%d轮-重新连通" % round_id)

        # 5) 每 10 轮拆掉控制器（结构失效），再重建控制器
        if round_id % 10 == 9:
            expect_total = ctrl6._total_cache
            frames_now = list(ctrl6._frame_positions)
            ctrl6._on_destroy()  # 走真实销毁路径：结算在途 + 落盘 + 清状态
            cb._controllers.pop((dim, bx, by, bz), None)
            MACHINES.pop((dim, bx, by, bz), None)
            remove(dim, bx, by, bz)
            cb._queue_recheck(dim, bx, by, bz)
            flush_later()
            got = sum(frame_rf(dim, p[0], p[1], p[2]) for p in frames_now)
            check(got == expect_total,
                  "第%d轮: 控制器销毁后，框架电量总和应等于原总量（%d vs %d）"
                  % (round_id, got, expect_total))
            ctrl6 = put(dim, bx, by, bz, CONTROLLER, Controller)
            flush_later()
            ctrl6.RecheckStructure()
            _check_state("第%d轮-控制器重建" % round_id)

    # 循环结束后再补一个"销毁时仍有在途票据"的场景
    ctrl6.FlushFrames()
    frames_now = list(ctrl6._frame_positions)
    before = sum(frame_rf(dim, p[0], p[1], p[2]) for p in frames_now)
    tk = ctrl6.TakeoutPower(2000)
    check(tk == 2000, "销毁前应能抽到 2000，实际 %d" % tk)
    ctrl6._on_destroy()
    cb._controllers.pop((dim, bx, by, bz), None)
    after = sum(frame_rf(dim, p[0], p[1], p[2]) for p in frames_now)
    check(after == before,
          "控制器销毁时在途 2000 应退回框架（%d vs %d）" % (after, before))

    print("  30 轮截断/重建完成，新增失败项：%d" % (len(FAILS) - err0))

    print("== 多结构并发：反复新建/拆毁（50 轮） ==")
    import random
    rnd2 = random.Random(7788)
    ax, ay, az = 120, 0, 120
    ctrl_a = put(dim, ax, ay, az, CONTROLLER, Controller)
    a_frames = []
    for i in range(1, 7):
        pos = (ax + i, ay, az)
        put(dim, pos[0], pos[1], pos[2], FRAME)
        a_frames.append(pos)
    flush_later()
    ctrl_a.RecheckStructure()
    for pos in a_frames:
        BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = rnd2.randrange(FRAME_CAPACITY + 1)
    ctrl_a.ResyncFrames(flush=False)

    def _a_consistent(tag):
        ctrl_a.FlushFrames()
        total = sum(frame_rf(dim, p[0], p[1], p[2]) for p in ctrl_a._frame_positions)
        check(ctrl_a._state == STATE_OK, "%s: A 应保持成型" % tag)
        check(ctrl_a._total_cache == total,
              "%s: A 镜像应等于框架之和（%d vs %d）" % (tag, ctrl_a._total_cache, total))
        check(not ctrl_a._dirty_frames, "%s: A 不应残留未落盘帧" % tag)

    err0 = len(FAILS)
    built = 0
    for round_id in range(50):
        ctrl_a.AddPower(rnd2.randrange(0, FRAME_CAPACITY // 2))
        tk = ctrl_a.TakeoutPower(rnd2.randrange(0, FRAME_CAPACITY // 2))
        ctrl_a.SettleExtract(tk, tk // 2)

        op = rnd2.randrange(3)
        if op == 0 and len(ctrl_a._frame_positions) > 3:
            pos = ctrl_a._frame_positions[-1]
            expect = ctrl_a._rf_cache.get(pos)
            remove(dim, pos[0], pos[1], pos[2])
            cb._queue_recheck(dim, pos[0], pos[1], pos[2])
            flush_later()
            check(frame_rf(dim, pos[0], pos[1], pos[2]) == expect,
                  "第%d轮: A 被拆帧应带走最新电量" % round_id)
            _a_consistent("第%d轮-拆A帧" % round_id)
        elif op == 1 and len(ctrl_a._frame_positions) < 9:
            pos = (ax + len(ctrl_a._frame_positions) + 1, ay, az)
            put(dim, pos[0], pos[1], pos[2], FRAME)
            cb._queue_recheck(dim, pos[0], pos[1], pos[2])
            flush_later()
            _a_consistent("第%d轮-补A帧" % round_id)
        else:
            # 新建一座独立结构，灌电、校验，然后整座拆毁
            built += 1
            bx2, bz2 = 200 + built * 8, 200
            n = rnd2.randrange(2, 6)
            ctrl_b = put(dim, bx2, 0, bz2, CONTROLLER, Controller)
            b_frames = []
            for i in range(1, n + 1):
                pos = (bx2 + i, 0, bz2)
                put(dim, pos[0], pos[1], pos[2], FRAME)
                b_frames.append(pos)
            flush_later()
            ctrl_b.RecheckStructure()
            for pos in b_frames:
                BLOCK_ENTITY_DATA[(dim,) + pos]["store_rf"] = rnd2.randrange(FRAME_CAPACITY + 1)
            ctrl_b.ResyncFrames(flush=False)
            ctrl_b.AddPower(rnd2.randrange(0, FRAME_CAPACITY))
            ctrl_b.FlushFrames()
            total_b = sum(frame_rf(dim, p[0], p[1], p[2]) for p in b_frames)
            check(ctrl_b._total_cache == total_b,
                  "第%d轮: 新结构镜像应等于框架之和" % round_id)
            expect_b = dict((p, ctrl_b._rf_cache.get(p)) for p in b_frames)
            ctrl_b._on_destroy()
            cb._controllers.pop((dim, bx2, 0, bz2), None)
            for pos in b_frames:
                remove(dim, pos[0], pos[1], pos[2])
            for pos, v in expect_b.items():
                check(frame_rf(dim, pos[0], pos[1], pos[2]) == v,
                      "第%d轮: 拆毁结构的框架应保留各自电量 %s" % (round_id, pos))
            _a_consistent("第%d轮-拆毁B" % round_id)

        # 远处放一个孤立外壳方块：不应扰动 A
        far = (500 + round_id, 0, 500)
        put(dim, far[0], far[1], far[2], FRAME)
        cb._queue_recheck(dim, far[0], far[1], far[2])
        flush_later()
        _a_consistent("第%d轮-远处方块" % round_id)

    check(len(cb._controllers) >= 1, "登记表不应因为反复拆建而丢控制器")
    print("  50 轮多结构并发完成，新建 %d 座，新增失败项：%d" % (built, len(FAILS) - err0))
    print("== 接口类基类组装（防 duplicate-bases） ==")
    from advmachines_scripts.advmachines.server import capacitor_banks as cbmod
    for cls in cbmod._registered:
        if cls.block_name in (IO_INPUT, IO_OUTPUT):
            check(len(cls.__bases__) == len(set(cls.__bases__)),
                  "%s 的直接基类不应有重复项" % cls.__name__)
            check(cls.block_name in (IO_INPUT, IO_OUTPUT),
                  "%s 应带上自己的方块名（不被 BaseMachine 默认值盖住）" % cls.__name__)
    orig_bi = cbmod._BaseInterface

    class _SubInterface(cbmod._GUIControl):
        pass

    cbmod._BaseInterface = _SubInterface
    try:
        e_in, e_out = cbmod._build_io_classes()
        check(cbmod._GUIControl not in e_in.__bases__,
              "BaseInterface 已继承 GUIControl 时，输入口不应重复列入 GUIControl")
        check(cbmod._GUIControl not in e_out.__bases__,
              "BaseInterface 已继承 GUIControl 时，输出口不应重复列入 GUIControl")
        check(e_in.block_name == IO_INPUT and e_out.block_name == IO_OUTPUT,
              "组装后的接口类仍应带正确的 block_name")
    finally:
        cbmod._BaseInterface = orig_bi

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
