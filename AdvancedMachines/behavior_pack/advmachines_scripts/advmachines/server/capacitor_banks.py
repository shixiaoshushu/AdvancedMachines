# coding=utf-8
"""电容库：自由连通多方块结构 + 分布式储电 + 电力接口。

结构判定（不用前置的固定模板 MultiBlockStructure，那个要求固定摆位）：
    从控制器出发，沿六面相邻的本族方块做 BFS，得到一个连通域：
        * 框架 >= 2 且控制器恰好 1 个 -> 成型；
        * 连通域里出现第二个控制器 -> 两个控制器都判未成型；
        * 连通域边缘碰到未加载区块 -> 暂判未成型，区块加载后自动重算。
    放置 / 拆除 / 区块装卸都会增量重算（只重算 AABB 覆盖到该位置的控制器），
    另外每个控制器每 400 tick（20 秒）全量重算一次：
    事件丢失、区块加载顺序、玩家手动改动都能自愈，不依赖单一时序。

    重算的"次数"不变，只压每次重算的引擎调用：
        * 名字缓存 `_known`：成员与已确认的非外壳邻居不再重复 GetBlockNew，
          结构不变时整次 BFS 0 次探测；每 8 次重算做一次完整校验兜底；
        * 电量差额校正 `_sync_frames_delta`：成员没变不读框架，变了只读新增、
          只扣移除；只有完整校验才全量 ResyncFrames。

结算模型（预留 + 净额结算）：
    每次输出抽取先"预留"（从镜像扣掉，AddPower/上限查询都会减掉预留量），
    票据结算时把没送出去的退回去、整笔预留释放，最后按"净变化"落盘：
        * 全退回 -> 净变化 0 -> 一次都不写框架；
        * 部分消费 -> 每个被触及的框架写一次；
        * 同一 tick 里多路电线填/抽同一框架 -> tick 末合并成一次写。
    落盘点：每 tick 的 OnTicking、RecheckStructure 开头、ResyncFrames 之前、
    拆散/卸载（_unbind_ios）之前。刷新频率没有降低 —— 有流量时仍然每 tick 都写。

储电（电量永远只在框架里）：
    电量直接存在框架方块实体的 "store_rf" 键（与前置 BaseMachine 同一个键）。
    控制器**不持有框架实例**，按坐标读写：
        框架只是储电容器，不需要 tick、不需要 transferlib。若走
        GetMachineWithoutCls -> LoadMachine -> transferlib.prepare 这条链，
        任何一步失败都会让框架在结构里"消失"（表现为永远判"框架不足"）。
        改按坐标读写后，BFS 只认方块名，储电只认方块实体，两边都不依赖实例。
    控制器自身 store_rf_max = 1 且 is_non_energy_machine = True，只做聚合与转发。

接口（对外走前置的「外部能量端点」通道，见 capacitor_bank_energy_port.py）：
    输入口：BaseInterface 子类，AddPower/GetEnergyTransferLimits 原样转发控制器。
    输出口：BasePowerProvider + BaseInterface，TakeoutPower/GivebackPower 原样转发。
    两个口都标记 is_non_energy_machine = True，前置就不会把它们登记成 radium
    机器端口 —— radium 端口拿接口自己的 store_rf（恒 0、上限 1）结算，输出口
    会永远抽不出电（实测：只能给不走 radium 的少数多方块端口 / 虚空放电器供电）。
    改由 export.energy.RegisterEnergyProvider 注册端点后，抽取/接收直接落到控制器，
    无论 radium 在不在，电线都走同一条原生结算路径。
    不做每 tick 主动推电：前置的结算模型是"取电方主动拉"，主动推会与电线路径并行。
    两个接口各有独立界面（bound_ui 不同）与独立开关（K_IO_ENABLE），互不影响。
    结构成型时 SetMachineRef(控制器)，拆散/卸载时 UnsetMachineRef，
    并让电线重刷一次接入点分类（成型前 canExtract 为假，不刷就永远等不到电）。
"""
from advmachines_scripts.tooldelta.events.server import (
    BlockRemoveServerEvent,
    EntityPlaceBlockAfterServerEvent,
    ServerBlockUseEvent,
    ServerPlaceBlockEntityEvent,
)
from advmachines_scripts.tooldelta.events.server.world import (
    ChunkAcquireDiscardedServerEvent,
    ChunkLoadedServerEvent,
)
from advmachines_scripts.tooldelta.general import ServerUninitCallback
from advmachines_scripts.tooldelta.srv import CF, LEVEL_ID
from advmachines_scripts.tooldelta.utils.timer import ExecLater

from advmachines_scripts.advmachines.common.capacitor_bank_def import (
    ACTIVE_STATE,
    CONTROLLER,
    FRAME,
    FRAME_CAPACITY,
    FRAME_RF_KEY,
    IO_INPUT,
    IO_OUTPUT,
    K_BANK_STATE,
    K_FRAME_COUNT,
    K_INPUT_POWER,
    K_IO_ENABLE,
    K_IO_IN_COUNT,
    K_IO_LINKED,
    K_IO_OUT_COUNT,
    K_IO_STATE,
    K_IO_TOTAL_MAX,
    K_IO_TOTAL_STORE,
    K_OUTPUT_POWER,
    K_TOTAL_MAX,
    K_TOTAL_STORE,
    MAX_BFS_STEPS,
    MAX_CONTROLLERS,
    MAX_STRUCTURE_BLOCKS,
    MIN_FRAMES,
    NEIGHBOR_STATES,
    SHELL_BLOCKS,
    STATE_MULTI_CONTROLLER,
    STATE_NO_FRAME,
    STATE_OK,
    STATE_OVERFLOW,
    STATE_UNLOADED,
    UI_KEY,
    UI_KEY_INPUT,
    UI_KEY_OUTPUT,
)
from advmachines_scripts.advmachines.common.capacitor_bank_events import (
    CapacitorBankActionRequest,
    CapacitorBankIOStatesUpdate,
)
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.advmachines.common.modules import RequireModule
from advmachines_scripts.advmachines.server import engine_api as _engine

try:
    from advmachines_scripts.advmachines.server import (
        capacitor_bank_connections as _connections,
    )
except Exception:  # 连接维护不可用时，结构功能本身不能跟着挂掉
    _connections = None

try:
    from advmachines_scripts.advmachines.server import (
        capacitor_bank_energy_port as _energy_port,
    )
except Exception:  # 端点扩展不可用时退回普通机器端点（老版本行为）
    _energy_port = None

ST_SERVER_EXPORT_MACHINERY = (
    "skybluetech_scripts.skybluetech.server.export.machinery"
)
ST_SERVER_INTERFACES = (
    "skybluetech_scripts.skybluetech.server.machinery.interfaces.base_interface"
)
ST_SERVER_POOL = "skybluetech_scripts.skybluetech.server.machinery.core.pool"
ST_COMMON_FLAGS = "skybluetech_scripts.skybluetech.common.define.flags"

_DEACTIVE_STRUCTURE_BROKEN = 16  # b(4)，与前置 flags 一致；RegisterAll 时取真值覆盖

# 前置基类（RegisterAll 时取）
_BaseMachine = None
_BasePowerProvider = None
_GUIControl = None
_OperationListener = None
_BaseInterface = None
_GetMachineWithoutCls = None
_RegisterMachine = None

_registered = []
_inited = False

# 已加载的控制器索引：(dim, x, y, z) -> 实例；结构重算只围绕它们做
_controllers = {}  # type: dict[tuple[int, int, int, int], object]
_pending_recheck = set()  # type: set[tuple[int, int, int, int]]
_recheck_scheduled = False

# 采样/同步节拍（tick）
_SAMPLE_PERIOD = 100    # 5 秒：写一次近 5 秒平均输入/输出功率
_SYNC_PERIOD = 5        # 0.25 秒：聚合值有变化时最多写这么频繁
_RECHECK_PERIOD = 400   # 20 秒：全量重算兜底（结构变化由事件驱动即时重算）

# 边界缓存的全量校验节拍：每 N 次重算丢弃缓存、完整重扫一次。
# 这是"重算次数"的节拍，不是 tick 节拍 —— 重算频率本身（400 tick / 事件驱动）
# 一点没变。作用是兜住"没有事件通知的改动"（其他模组、/setblock、读档异常）。
_DEEP_SCAN_EVERY = 8


# ================================================================ 工具
def _machine_at(dim, x, y, z, block_name):
    """取该位置的机器实例（接口需要实例做 SetMachineRef 转发）。

    框架**不用**这个函数：控制器按坐标读写框架的方块实体，不创建框架实例。
    """
    try:
        return _GetMachineWithoutCls(dim, x, y, z, block_name)
    except Exception:
        return None


def _block_name_at(dim, x, y, z):
    block = _engine.BlockInfo().GetBlockNew((x, y, z), dim)
    return block.get("name") if block else None


def _chunk_loaded(dim, x, y, z):
    return bool(_engine.ChunkSource().CheckChunkState(dim, (x, y, z)))


def _read_frame_rf(dim, pos):
    # type: (int, tuple) -> int
    """读框架电量；方块实体取不到（区块卸载/正在退出）按 0 处理。"""
    try:
        data = _engine.BlockEntityData().GetBlockEntityData(
            dim, tuple(pos)
        )
        if data is None:
            return 0
        # BlockEntityData 只支持下标访问（前置 BaseMachine 也是 `bdata[K] or 0`），
        # 没有 .get() 方法，写成 .get() 会 AttributeError。
        return int(data[FRAME_RF_KEY] or 0)
    except Exception:
        return 0


def _write_frame_rf(dim, pos, value):
    # type: (int, tuple, int) -> bool
    """写框架电量；写不进去返回 False（区块卸载时可能发生，下 tick 会重算）。"""
    try:
        data = _engine.BlockEntityData().GetBlockEntityData(
            dim, tuple(pos)
        )
        if data is None:
            return False
        data[FRAME_RF_KEY] = int(value)
        return True
    except Exception:
        return False


def _queue_recheck(dim, x, y, z):
    """把受影响的控制器排进下一 tick 的统一重算。

    只重算 AABB（外扩 1 格）覆盖到该位置的控制器 —— 早期版本是"同维度全部重算"，
    放十几个方块就会把每个结构都全量 BFS 一遍，这是放置时卡顿的主因之一。
    结构没算过（`_bounds is None`）时无条件重算，保证新控制器能被正确判定。

    同时作废这些控制器在该位置的边界缓存：这个位置刚变成外壳（或刚被拆掉），
    缓存里"它不是外壳"的记录已经不成立。
    """
    global _recheck_scheduled
    for key in tuple(_controllers):
        if key[0] != dim:
            continue
        ctrl = _controllers.get(key)
        if ctrl is None:
            continue
        bounds = getattr(ctrl, "_bounds", None)
        if bounds is not None:
            minx, miny, minz, maxx, maxy, maxz = bounds
            if not (
                minx - 1 <= x <= maxx + 1
                and miny - 1 <= y <= maxy + 1
                and minz - 1 <= z <= maxz + 1
            ):
                continue
        ctrl.ForgetBlock(x, y, z)
        _pending_recheck.add(key)
    if _pending_recheck and not _recheck_scheduled:
        _recheck_scheduled = True
        ExecLater(0, _flush_recheck)


def _flush_recheck():
    global _recheck_scheduled
    _recheck_scheduled = False
    keys = tuple(_pending_recheck)
    _pending_recheck.clear()
    for key in keys:
        ctrl = _controllers.get(key)
        if ctrl is not None:
            try:
                ctrl.RecheckStructure()
            except Exception as error:
                log_error("capacitor bank recheck failed at %s: %r", key, error)


# ================================================================ 框架
def _build_frame_class():
    """框架 = 纯储电单元。不接电网（无 IO tag），电量由控制器按坐标读写。

    注册它只为让 `!am reg` 能列出、以及前置把它当本包机器；
    控制器的结构判定与储电都不依赖这个实例。
    """

    class CapacitorBankFrame(_BaseMachine):
        block_name = FRAME
        store_rf_max = FRAME_CAPACITY
        energy_io_mode = (2, 2, 2, 2, 2, 2)  # 六面都不直接接电

    return CapacitorBankFrame


# ================================================================ 控制器
def _build_controller_class():
    # 不继承 WorkRenderer：它会在停机标志变化时写 skybluetech:active 状态键，
    # 而本族方块声明的是 advmachines:active。运行态贴图由本类自己维护。
    class CapacitorBankController(_OperationListener, _GUIControl):
        block_name = CONTROLLER
        # 自定义容器：界面由方块自身的 netease:block_container.screen_name 打开。
        # 不走前置的 PushUIRequest —— 那个事件名前置 tooldelta 也监听，它没有我们的
        # 界面 key，会抛 ValueError("UI not found: ...") 并打断同事件的后续派发。
        bound_ui = None
        # 界面 key 只用于客户端 RegisterScreenProxy，服务端不需要重复推送
        ui_key = UI_KEY
        store_rf_max = 1
        is_non_energy_machine = True  # 电网不直接把它当储能端点
        energy_io_mode = (2, 2, 2, 2, 2, 2)  # 六面都不是电网端点，只经接口转发

        def __init__(self, dim, x, y, z, block_entity_data):
            super(CapacitorBankController, self).__init__(
                dim, x, y, z, block_entity_data
            )
            self._frame_positions = []  # type: list[tuple[int, int, int]]
            self._ios_in = []           # type: list[object]
            self._ios_out = []          # type: list[object]
            self._state = STATE_UNLOADED
            self._reserved = 0     # 已被未结算票据"预留"的电量（已从镜像扣掉）
            self._legacy_taken = 0  # 旧协议（Takeout -> Giveback 一对）当前票据额
            # 结构代次：结构变化时自增，让"结构变化前开出的票据"失效。
            # 否则结构截断时已把在途电量退回框架，旧票据之后再结算一次就会重复退。
            self._epoch = 0
            self._input_sum = 0
            self._output_sum = 0
            self._sample_ticks = 0
            self._last_total_store = -1.0
            self._last_total_max = -1.0
            self._last_counts = None   # (框架数, 输入口数, 输出口数)
            self._last_state_written = None
            # 电量镜像：pos -> 当前电量，与框架方块实体同步维护。
            # 能量结算绝对不能每次去读全部框架（一次转移 4 次 O(框架数) 的
            # GetBlockEntityData，几十个框架加几个端点就能把服务端拖死）。
            self._rf_cache = {}   # type: dict[tuple[int, int, int], int]
            self._persisted = {}  # type: dict[tuple[int, int, int], int] 上次落盘值
            self._dirty_frames = set()  # 待落盘的框架位置
            self._total_cache = 0  # type: int
            self._dirty = False    # 聚合值待写回 bdata
            self._members = frozenset()  # 上次结构成员集合（含控制器自身）
            self._bounds = None    # type: tuple[int, int, int, int, int, int] | None
            # 「已知方块名」缓存：pos -> 方块名，空字符串表示"确认不是外壳"。
            # 结构不变时，BFS 的每个邻居要么是成员、要么是已确认的空气/异类方块，
            # 两者都能直接命中缓存，不必再问引擎（实测 300 框架一次重算 979 次探测）。
            # 失效时机：该位置被放置/拆除（_queue_recheck）、所在区块加载或卸载
            # （ForgetChunk）、以及每 _DEEP_SCAN_EVERY 次重算做一次全量校验。
            self._known = {}       # type: dict[tuple[int, int, int], str]
            self._known_chunks = {}  # type: dict[tuple[int, int], set[tuple[int, int, int]]]
            self._scan_count = 0   # 重算次数，用于全量校验节拍（不是 tick 节拍）
            _controllers[(dim, x, y, z)] = self
            self.handler.SubscribeOnTicking(self._on_ticking)
            self.handler.SubscribeOnClick(self._on_click)
            self.handler.SubscribeOnSync(self._on_sync)
            self.handler.SubscribeOnUnload(self._on_unload)
            self.handler.SubscribeOnDestroy(self._on_destroy)
            # 首次成型判定排到下一 tick（此时方块实体与邻居都已就绪）
            ExecLater(0, self._safe_recheck)

        # ------------------------------------------------ 结构检测
        def _safe_recheck(self):
            if _controllers.get((self.dim, self.x, self.y, self.z)) is self:
                self.RecheckStructure()

        def RecheckStructure(self):
            """从本控制器 BFS 连通域，判定成型并绑定/解绑接口。

            两条既有开销在这里被压掉（频率不变，只减少每次重算的引擎调用）：
              1. 探测：成员与已确认的非外壳邻居都命中 `_known` 名字缓存，
                 结构不变时整次 BFS 不产生 GetBlockNew；
              2. 读电：成员集合没变就不重读框架（电量镜像本来就是结算真源），
                 成员变了只读/减变化的差额，不再全量 ResyncFrames。
            每 `_DEEP_SCAN_EVERY` 次重算仍做一次"丢缓存 + 全量重读"的完整校验。
            """
            # 结构可能马上变化：先把未落盘的净额写回，再把"在途"的预留电量退回框架。
            # 这两步保证结构截断前后，电量只在框架之间移动，不会凭空消失。
            self.FlushFrames()
            self._settle_orphan_reservation()
            self._scan_count += 1
            deep = self._scan_count % _DEEP_SCAN_EVERY == 0
            frame_positions, ios_in, ios_out, state, visited = self._scan(deep)
            old_ok = self._state == STATE_OK
            old_frames = set(self._frame_positions)
            members = frozenset(visited)
            previous = self._members
            members_changed = members != previous
            self._members = members
            self._frame_positions = frame_positions
            self._ios_in = ios_in
            self._ios_out = ios_out
            self._state = state
            # 结构包围盒：放置/拆除事件只重算 AABB 覆盖到的控制器
            xs = [pos[0] for pos in visited]
            ys = [pos[1] for pos in visited]
            zs = [pos[2] for pos in visited]
            self._bounds = (min(xs), min(ys), min(zs), max(xs), max(ys), max(zs))
            # 全量校正电量镜像：
            #   * 完整校验（每 N 次重算）-> 全量重读，兼作"外部改动"兜底；
            #   * 成员变化 -> 只处理增删的差额（新增读一次、删除从镜像扣掉）；
            #   * 成员没变 -> 一次都不读（镜像由 Add/Takeout/Giveback 增量维护）。
            # 结算路径上永远不遍历框架，这里也不会把它写回去。
            if deep:
                self.ResyncFrames()
            elif members_changed:
                self._sync_frames_delta(old_frames, set(frame_positions))
            if state == STATE_OK:
                for io in ios_in + ios_out:
                    io.SetMachineRef(self)
                    io.SetLinked(True)
                self.UnsetDeactiveFlag(_DEACTIVE_STRUCTURE_BROKEN)
            else:
                for io in ios_in + ios_out:
                    io.UnsetMachineRef()
                    io.SetLinked(False)
                self.SetDeactiveFlag(_DEACTIVE_STRUCTURE_BROKEN)
            # 运行态贴图：本族方块声明的是 advmachines:active
            block_state = _engine.BlockState()
            states = block_state.GetBlockStates(
                (self.x, self.y, self.z), self.dim
            )
            if states is not None and states.get(ACTIVE_STATE) != (state == STATE_OK):
                states[ACTIVE_STATE] = state == STATE_OK
                block_state.SetBlockStates(
                    (self.x, self.y, self.z), states, self.dim
                )
            # 无缝纹理兜底：只在结构成员变化时刷新，而且优先只刷"变化点及其邻居"。
            # 每个方块要读 1 次状态 + 6 个邻居；全量刷新整结构是 O(结构大小)，
            # 放一个方块时却只需要 7 个位置 —— 大面积变化（爆炸拆除）
            # 才退回全量，避免 7 倍于成员的重复读。
            if _connections is not None and members_changed and previous:
                try:
                    changed = members ^ previous
                    if len(changed) * 7 > len(members):
                        _connections.RefreshForPositions(self.dim, visited)
                    else:
                        _connections.RefreshNeighborhood(self.dim, changed)
                except Exception as error:
                    log_error("refresh connections failed: %r", error)
            # 电线的接入点是在"建立连接"时按 canExtract/canReceive 分类的：
            # 结构没成型时输出口不是供端，成型后必须让电线重新判断一次，
            # 否则要等玩家把电线拆了重接才会来电。
            if (state == STATE_OK) != old_ok or members_changed:
                self._refresh_power_ports(ios_in + ios_out)
            self._write_aggregates()
            self.CallSync()
            if (state == STATE_OK) != old_ok:
                log_info(
                    "capacitor bank %s at (%d,%d,%d): frames=%d io_in=%d io_out=%d",
                    "formed" if state == STATE_OK else "broken",
                    self.x, self.y, self.z,
                    len(frame_positions), len(ios_in), len(ios_out),
                )

        def _scan(self, deep=False):
            """BFS 连通域。返回 (框架坐标列表, 输入口列表, 输出口列表, 状态)。

            框架只记坐标、不创建实例 —— 这是"检测不到相邻框架"的修复点：
            实例创建链（GetMachineWithoutCls -> LoadMachine -> transferlib）
            任意一环失败都会让框架从结构里消失，而按坐标记录没有这个依赖。

            `deep=True` 时丢弃名字缓存，完整重扫一遍（自愈用）。
            其余时候，成员与已确认的非外壳邻居都直接命中缓存 —— 结构不变时
            整个 BFS 不产生任何 GetBlockNew（实测 300 框架一次重算 979 次探测）。
            """
            dim, x, y, z = self.dim, self.x, self.y, self.z
            if deep:
                self._known = {}
                self._known_chunks = {}
            visited = set()
            queue = [(x, y, z)]
            visited.add((x, y, z))
            frame_positions = []
            ios_in = []
            ios_out = []
            controllers = 1  # 自己
            unloaded = False
            steps = 0

            def classify(name, pos):
                # type: (str, tuple) -> int
                """把已确认的外壳方块归到框架 / 接口 / 控制器。"""
                if name == CONTROLLER:
                    return 1
                if name == FRAME:
                    frame_positions.append(pos)
                    return 0
                if name not in (IO_INPUT, IO_OUTPUT):
                    return 0
                machine = _machine_at(dim, pos[0], pos[1], pos[2], name)
                if machine is None:
                    log_error(
                        "capacitor bank: %s at %s has no machine instance",
                        name, pos,
                    )
                    return 0
                if name == IO_INPUT:
                    ios_in.append(machine)
                else:
                    ios_out.append(machine)
                return 0

            while queue:
                cx, cy, cz = queue.pop(0)
                steps += 1
                if steps > MAX_BFS_STEPS or len(visited) > MAX_STRUCTURE_BLOCKS:
                    return frame_positions, ios_in, ios_out, STATE_OVERFLOW, visited
                for (dx, dy, dz), _face in NEIGHBOR_STATES:
                    nx, ny, nz = cx + dx, cy + dy, cz + dz
                    pos = (nx, ny, nz)
                    if pos in visited:
                        continue
                    known = self._known.get(pos)
                    if known is not None:
                        if not known:
                            # 已确认不是外壳（空气/异类方块）
                            continue
                        visited.add(pos)
                        queue.append(pos)
                        controllers += classify(known, pos)
                        continue
                    # 先读方块名：读不到（区块未加载）才算边缘未定义。
                    # 反过来先判 CheckChunkState，会把"已加载但状态查询有延迟"
                    # 的邻居误判成未加载，结构永远不成立。
                    name = _block_name_at(dim, nx, ny, nz)
                    if name is None:
                        if not _chunk_loaded(dim, nx, ny, nz):
                            unloaded = True
                        continue
                    if name not in SHELL_BLOCKS:
                        # 只有"确实读到、且不是外壳"才记成空名；读不到不缓存，
                        # 否则区块边缘会永远不再复查。
                        self._remember(pos, "")
                        continue
                    self._remember(pos, name)
                    visited.add(pos)
                    queue.append(pos)
                    controllers += classify(name, pos)
            if controllers > MAX_CONTROLLERS:
                return (frame_positions, ios_in, ios_out,
                        STATE_MULTI_CONTROLLER, visited)
            if unloaded:
                return frame_positions, ios_in, ios_out, STATE_UNLOADED, visited
            if len(frame_positions) < MIN_FRAMES:
                return frame_positions, ios_in, ios_out, STATE_NO_FRAME, visited
            return frame_positions, ios_in, ios_out, STATE_OK, visited

        # ------------------------------------------------ 聚合与同步
        def ResyncFrames(self, flush=True):
            """按方块实体重建电量镜像。

            正常路径不需要调它：Add/Takeout/Giveback 会增量维护镜像。
            结构重算（每 8 次一次的全量校验）会走一次。

            `flush=True`（默认）先把手头没落盘的净额写回框架，保证"已经送出去的
            电不会被这次重读复活"；`flush=False` 用于"以方块实体为准"的重建
            （调试、存档热载、测试里模拟外部改写）。
            """
            if flush:
                self.FlushFrames()
            cache = {}
            total = 0
            for pos in self._frame_positions:
                have = _read_frame_rf(self.dim, pos)
                cache[pos] = have
                total += have
            if self._reserved:
                # 全量重建时若有在途票据，先作废它，避免它之后结算时重复退款
                self._epoch += 1
            self._rf_cache = cache
            self._persisted = dict(cache)
            self._dirty_frames = set()
            self._reserved = 0
            self._legacy_taken = 0
            self._total_cache = total
            self._dirty = True

        def _sync_frames_delta(self, old_frames, new_frames):
            # type: (set, set) -> None
            """成员变化时只处理差额：新增框架读一次，移除框架从镜像里扣掉。

            与 `ResyncFrames()` 的结果完全一致（总电量 = 当前框架电量之和），
            但读放大从 O(框架数) 降到 O(变化数)：
            往 300 框架的墙上再贴一块，只读这 1 块，不再读 300 次。
            """
            cache = self._rf_cache
            total = self._total_cache
            for pos in old_frames - new_frames:
                # 这一帧要离开结构（被拆掉/被切成孤岛）：先把镜像里的最新值写回它自己，
                # 否则它带走的是上一次落盘的旧值，电量会凭空少一截。
                have = cache.get(pos)
                if have is not None and self._persisted.get(pos) != have:
                    if _write_frame_rf(self.dim, pos, have):
                        self._persisted[pos] = have
                total -= cache.pop(pos, 0)
                self._persisted.pop(pos, None)
                self._dirty_frames.discard(pos)
            for pos in new_frames - old_frames:
                if pos in cache:
                    continue
                have = _read_frame_rf(self.dim, pos)
                cache[pos] = have
                self._persisted[pos] = have
                total += have
            # 外部把某个框架清零/超填时差额可能为负，夹到 0（全量校验会纠正上限）
            self._total_cache = total if total > 0 else 0
            self._dirty = True

        # ------------------------------------------------ 名字缓存失效
        def _remember(self, pos, name):
            # type: (tuple, str) -> None
            """记下某个位置的方块名（空字符串 = 已确认不是外壳）。"""
            if pos in self._known:
                return
            self._known[pos] = name
            chunk_key = (pos[0] // 16, pos[2] // 16)
            bucket = self._known_chunks.get(chunk_key)
            if bucket is None:
                self._known_chunks[chunk_key] = bucket = set()
            bucket.add(pos)

        def ForgetBlock(self, x, y, z):
            # type: (int, int, int) -> None
            """某个位置刚被放置/拆除：它可能已经变成外壳（或不再是），缓存作废。"""
            pos = (x, y, z)
            if self._known.pop(pos, None) is None:
                return
            bucket = self._known_chunks.get((x // 16, z // 16))
            if bucket is not None:
                bucket.discard(pos)
                if not bucket:
                    self._known_chunks.pop((x // 16, z // 16), None)

        def ForgetChunk(self, chunk_x, chunk_z):
            # type: (int, int) -> None
            """整个区块加载/卸载：该区块里缓存的位置可能已变，整桶丢弃。"""
            bucket = self._known_chunks.pop((chunk_x, chunk_z), None)
            if not bucket:
                return
            known = self._known
            for pos in bucket:
                known.pop(pos, None)

        def _total_store(self):
            # 结算路径读镜像；需要与方块实体核对时走 RecheckStructure
            return self._total_cache

        def _total_max(self):
            return len(self._frame_positions) * FRAME_CAPACITY

        def CanSupply(self):
            # type: () -> bool
            """外部能量端点问"现在能不能被抽电"。O(1)，只读镜像。"""
            return self._state == STATE_OK and self._total_cache > 0

        def CanAccept(self):
            # type: () -> bool
            """外部能量端点问"现在还能不能收电"。O(1)，只读镜像。"""
            if self._state != STATE_OK:
                return False
            return self._total_cache + self._reserved < self._total_max()

        def _write_aggregates(self):
            """把聚合值写回 bdata。值取电量镜像，O(1)，不再遍历框架。"""
            self._dirty = False
            total_store = float(self._total_cache)
            total_max = float(self._total_max())
            # 值没变就不写，避免无谓的引擎同步写
            if total_store != self._last_total_store:
                self.bdata[K_TOTAL_STORE] = total_store
                self._last_total_store = total_store
            if total_max != self._last_total_max:
                self.bdata[K_TOTAL_MAX] = total_max
                self._last_total_max = total_max
            # 用实例缓存判断"要不要写"，不要为了判断先去读方块实体
            # （bdata 的单次读写都是跨语言调用，成本同量级）
            counts = (len(self._frame_positions), len(self._ios_in), len(self._ios_out))
            if counts != self._last_counts:
                self._last_counts = counts
                self.bdata[K_FRAME_COUNT] = counts[0]
                self.bdata[K_IO_IN_COUNT] = counts[1]
                self.bdata[K_IO_OUT_COUNT] = counts[2]
            if self._state != self._last_state_written:
                self._last_state_written = self._state
                self.bdata[K_BANK_STATE] = self._state
            # 接口界面只读自己的方块实体，这里把聚合值同步过去
            for io in self._ios_in + self._ios_out:
                try:
                    io.SyncBankAggregates(total_store, total_max, self._state)
                except Exception:
                    pass

        def _is_current(self):
            # type: () -> bool
            """登记表里当前这个位置是不是本实例。

            区块重载时前置会直接替换缓存里的实例（不调用旧实例的 OnUnload），
            旧实例的订阅可能还在被派发；非当前实例不能再写聚合值或清登记。
            """
            return _controllers.get((self.dim, self.x, self.y, self.z)) is self

        def _on_ticking(self):
            if not self._is_current():
                return
            # 同一 tick 内可能有多路电线填/抽同一框架：这里统一落盘，每框架最多写 1 次。
            # 刷新频率没有变化 —— 有流量时仍然每 tick 都写。
            if self._dirty_frames:
                self.FlushFrames()
            self._sample_ticks += 1
            # 聚合值按 SYNC_PERIOD 节流写回：能量结算只标脏，不再每次写 bdata
            # （bdata 的 __setitem__ 约 50us/次，接口多时每 tick 数十次写入很可观）
            if self._dirty and self._sample_ticks % _SYNC_PERIOD == 0:
                self._write_aggregates()
            if self._sample_ticks % _SAMPLE_PERIOD == 0:
                in_rate = self._input_sum * 1.0 / _SAMPLE_PERIOD
                out_rate = self._output_sum * 1.0 / _SAMPLE_PERIOD
                self.bdata[K_INPUT_POWER] = in_rate if in_rate > 0 else 0.0
                self.bdata[K_OUTPUT_POWER] = out_rate if out_rate > 0 else 0.0
                self._input_sum = 0
                self._output_sum = 0
            if self._sample_ticks >= _RECHECK_PERIOD:
                self._sample_ticks = 0
                # 周期性全量重算：事件时序问题、外部改动的兜底自愈
                self.RecheckStructure()

        def _on_sync(self):
            if self._is_current() and self._dirty:
                self._write_aggregates()

        def _on_click(self, event, extra_datas=None):
            # type: (ServerBlockUseEvent, dict | None) -> None
            # 控制器界面只看电量，没有开关要回显；这里只保证数据是最新的。
            self._write_aggregates()

        def _on_unload(self):
            self._unbind_ios()
            if self._is_current():
                _controllers.pop((self.dim, self.x, self.y, self.z), None)

        def _on_destroy(self):
            self._unbind_ios()
            if self._is_current():
                _controllers.pop((self.dim, self.x, self.y, self.z), None)

        def _refresh_power_ports(self, ios):
            # type: (list) -> None
            """让电线按接口当前状态（成型 / 开关）重新分类接入点。"""
            if _energy_port is None:
                return
            for io in ios:
                try:
                    _energy_port.RefreshAt(io.dim, io.x, io.y, io.z)
                except Exception:
                    pass

        def _unbind_ios(self):
            # 拆散/卸载前：先把在途票据退回框架，再把未落盘的净额写掉。
            # 控制器实例销毁后内存状态就没了，这两步是电量的最后一道保险。
            self._settle_orphan_reservation()
            self.FlushFrames()
            for io in self._ios_in + self._ios_out:
                try:
                    io.SetLinked(False)
                    io.UnsetMachineRef()
                except Exception:
                    pass
            # 解绑后接口不再是端点，让电线把接入点摘掉（否则会一直尝试抽取）
            self._refresh_power_ports(self._ios_in + self._ios_out)
            self._ios_in = []
            self._ios_out = []
            self._frame_positions = []
            # 电量镜像跟着作废：下次成型时会从方块实体重新读一遍
            self._rf_cache = {}
            self._persisted = {}
            self._dirty_frames = set()
            self._reserved = 0
            self._legacy_taken = 0
            self._total_cache = 0
            self._members = frozenset()
            self._bounds = None
            # 名字缓存也作废：结构已拆散/区块已卸载，旧缓存不再可信
            self._known = {}
            self._known_chunks = {}
            self._scan_count = 0

        # ------------------------------------------------ 能量转发
        #
        # 全部走电量镜像 self._rf_cache / self._total_cache：
        # 一次转移（limits + takeout + giveback）原本要 4 轮 O(框架数) 的
        # GetBlockEntityData，十几个框架就足以把服务端拖到卡死。
        # 现在只有真正被改动的框架才会写一次方块实体。
        def GetEnergyTransferLimits(self, period_ticks):
            if self._state != STATE_OK:
                return 0, 0
            total_max = len(self._frame_positions) * FRAME_CAPACITY
            # 已经预留给未结算票据的电量不能再被充进来（否则退回时会没地方放）
            incoming = total_max - self._total_cache - self._reserved
            if incoming < 0:
                incoming = 0
            return incoming, self._total_cache

        def _fill_frames(self, amount, frames, cache):
            # type: (int, list, dict) -> int
            """把 amount 塞进 frames（按顺序），返回实际塞入量。

            只改内存镜像并标脏，不落盘 —— 落盘统一由 FlushFrames() 在 tick 末
            或卸载/重算前做一次，同一 tick 里被反复填/抽的框架只写一次。
            """
            remaining = amount
            for pos in frames:
                if remaining <= 0:
                    break
                have = cache.get(pos)
                if have is None:
                    # 镜像里没有这一格（刚成型/被外部改过）：读真实值再算
                    have = _read_frame_rf(self.dim, pos)
                    cache[pos] = have
                    self._persisted[pos] = have
                space = FRAME_CAPACITY - have
                if space <= 0:
                    continue
                add = space if space < remaining else remaining
                cache[pos] = have + add
                self._dirty_frames.add(pos)
                remaining -= add
            return amount - remaining

        def _drain_frames(self, amount, frames, cache):
            # type: (int, list, dict) -> int
            """从 frames 里抽 amount，返回实际抽出量。同样只改镜像、标脏。"""
            taken = 0
            for pos in frames:
                if taken >= amount:
                    break
                have = cache.get(pos)
                if have is None:
                    have = _read_frame_rf(self.dim, pos)
                    cache[pos] = have
                    self._persisted[pos] = have
                if have <= 0:
                    continue
                out = have if have < (amount - taken) else (amount - taken)
                cache[pos] = have - out
                self._dirty_frames.add(pos)
                taken += out
            return taken

        def FlushFrames(self):
            # type: () -> None
            """把镜像里的净变化写回框架方块实体。

            只写"确实变了"的框架（和上次落盘值比较）：一次"抽满再全退回"的
            转移净变化为 0，这里一次都不写（优化前是抽写一次 + 退回再写一次）。
            写失败的保留在脏集合里，下个 tick 重试。
            """
            dirty = self._dirty_frames
            if not dirty:
                return
            cache = self._rf_cache
            persisted = self._persisted
            pending = set()
            for pos in dirty:
                value = cache.get(pos)
                if value is None:
                    continue
                if persisted.get(pos) == value:
                    continue
                if _write_frame_rf(self.dim, pos, value):
                    persisted[pos] = value
                else:
                    pending.add(pos)
            self._dirty_frames = pending

        def AddPower(self, rf):
            # type: (int) -> tuple[bool, int]
            if self._state != STATE_OK:
                return False, rf
            total_max = len(self._frame_positions) * FRAME_CAPACITY
            space = total_max - self._total_cache - self._reserved
            if space <= 0:
                return False, rf
            offer = rf if rf < space else space
            accepted = self._fill_frames(offer, self._frame_positions, self._rf_cache)
            self._total_cache += accepted
            leftover = rf - accepted
            self._input_sum += accepted
            if accepted:
                self._dirty = True
            return accepted > 0, leftover

        def TakeoutPower(self, rf):
            # type: (int) -> int
            """抽取并"预留"电量：从镜像扣掉、记进 _reserved，等 GivebackPower 结算。

            预留期间这部分电量既不能再被别的接口抽走（镜像已扣），也不能被
            输入口占掉空间（AddPower/上限查询都减掉 _reserved），否则票据结算时
            会没地方退回、只能凭空丢弃。
            """
            if self._state != STATE_OK:
                return 0
            want = rf if rf < self._total_cache else self._total_cache
            if want <= 0:
                return 0
            taken = self._drain_frames(want, self._frame_positions, self._rf_cache)
            self._total_cache -= taken
            self._reserved += taken
            self._legacy_taken += taken
            self._output_sum += taken
            if taken:
                self._dirty = True
            return taken

        def _settle_orphan_reservation(self):
            # type: () -> None
            """结构变化前收拾"没有票据来结算"的预留电量。

            正常路径上预留寿命只在一个 tick 内（电线 prepare -> finish），
            结构重算发生在 tick 边界，这时 `_reserved` 应该已经是 0。
            非 0 说明有票据在异常路径里没结算（或脚本热重载），
            这里把电量退回框架，并让旧票据因为 epoch 不匹配而失效。
            """
            orphan = self._reserved
            if orphan <= 0:
                return
            self._epoch += 1
            self._legacy_taken = 0
            log_error(
                "capacitor bank at (%d,%d,%d): %d RF 的在途票据未结算，已退回框架",
                self.x, self.y, self.z, orphan,
            )
            self.SettleExtract(orphan, 0)

        def SettleExtract(self, taken, accepted, epoch=None):
            # type: (int, int, int | None) -> None
            """票据结算：accepted 是真正送出去的，其余退回框架。

            预留额度整笔释放（`taken`），不是只释放退回量 —— 否则"送出去的那部分"
            会一直占着预留空间，库容越用越小（实测：每笔送出都永久少一块空间）。
            退还与结构状态无关：中途判未成型也要把电退回去。
            """
            if epoch is not None and epoch != self._epoch:
                # 结构变化时已经把在途电量统一退回过，这张票据不能再结算一次
                return
            taken = int(taken)
            accepted = int(accepted)
            if accepted < 0:
                accepted = 0
            elif accepted > taken:
                accepted = taken
            refund = taken - accepted
            if refund > 0:
                space = len(self._frame_positions) * FRAME_CAPACITY - self._total_cache
                give = refund if refund < space else space
                if give > 0:
                    returned = self._fill_frames(
                        give, self._frame_positions, self._rf_cache
                    )
                    self._total_cache += returned
                    self._output_sum -= returned
                    if returned:
                        self._dirty = True
            # 整笔票据关闭：预留归零（即使有极小概率没退回成功，也不能留下永久预留）
            self._reserved -= taken
            if self._reserved < 0:
                self._reserved = 0
            self._legacy_taken -= taken
            if self._legacy_taken < 0:
                self._legacy_taken = 0

        def GivebackPower(self, rf):
            # type: (int) -> None
            """旧协议入口：前置的 `_Extraction.finish` 只传"没送出去的那部分"。

            它配对的 `TakeoutPower` 已经记下整笔票据额（`_legacy_taken`），这里按
            "整笔关闭、退 rf"结算，既退电又释放完整预留 —— 只释放 rf 会让送出去的
            那部分永久占着库容（旧前置兜底路径每笔都漏一块空间）。
            电容库自己的端点直接走 SettleExtract(taken, accepted)。
            """
            rf = int(rf) if rf > 0 else 0
            taken = self._legacy_taken
            if taken <= 0:
                taken = rf
            accepted = taken - rf
            if accepted < 0:
                accepted = 0
            self.SettleExtract(taken, accepted)

    return CapacitorBankController


# ================================================================ 接口
def _build_io_classes():
    """输入/输出口：原样转发到控制器，各自有独立界面与独立开关。"""

    class _CapacitorBankIOBase(object):
        """接口共用：独立开关、聚合值同步、点击回显。"""

        store_rf_max = 1

        def _setup_io(self):
            self.handler.SubscribeOnClick(self._on_io_click)
            # 开关缓存：Add/Takeout 每 5 tick 都会查一次，不必每次读方块实体
            self._io_enabled_cache = None
            # 聚合值缓存：避免"为了判断要不要写"而先读三次方块实体
            self._last_sync = None

        def _on_io_click(self, event, extra_datas=None):
            ExecLater(
                0.1,
                lambda: CapacitorBankIOStatesUpdate(self.io_enabled).send(
                    event.playerId
                ),
            )

        def SetLinked(self, linked):
            # type: (bool) -> None
            value = bool(linked)
            if bool(self.bdata[K_IO_LINKED]) != value:
                self.bdata[K_IO_LINKED] = value

        def SyncBankAggregates(self, total_store, total_max, state):
            # type: (float, float, int) -> None
            # 注意 bdata 是 BlockEntityData：只支持下标读写，没有 .get()
            snapshot = (total_store, total_max, state)
            if snapshot == self._last_sync:
                return
            self._last_sync = snapshot
            self.bdata[K_IO_TOTAL_STORE] = total_store
            self.bdata[K_IO_TOTAL_MAX] = total_max
            self.bdata[K_IO_STATE] = state

        @property
        def io_enabled(self):
            cached = self._io_enabled_cache
            if cached is not None:
                return cached
            try:
                res = self.bdata[K_IO_ENABLE]
            except Exception:
                res = None
            if res is None:
                self.bdata[K_IO_ENABLE] = res = True
            self._io_enabled_cache = bool(res)
            return self._io_enabled_cache

        @io_enabled.setter
        def io_enabled(self, value):
            value = bool(value)
            self._io_enabled_cache = value
            if bool(self.bdata[K_IO_ENABLE]) != value:
                self.bdata[K_IO_ENABLE] = value

    def _is_subclass(child, parent):
        try:
            return issubclass(child, parent)
        except TypeError:
            return False

    def _io_bases(*candidates):
        """运行期组装接口基类：去 None、去重、去掉已被其他基类继承的祖先项。

        前置不同版本里 `BaseInterface` / `GUIControl` / `BasePowerProvider`
        的继承关系会变（例如 `BaseInterface` 自己就派生自 `GUIControl`），
        把三个名字字面写在 class 头部，机审（以及新版前置）会判成重复基类：
        `duplicate-bases (E0241)`。这里按运行期真实类关系收口，只保留最具体的
        那几个，顺序仍按传入顺序，MRO 与原写法一致。
        """
        uniq = []
        for base in candidates:
            if base is None:
                continue
            if not any(base is item for item in uniq):
                uniq.append(base)
        if len(uniq) > 1:
            uniq = [
                base for base in uniq
                if not any(
                    other is not base and _is_subclass(other, base)
                    for other in uniq
                )
            ]
        return tuple(uniq) if uniq else (object,)

    def _compose_io(name, impl, extra_bases):
        """用 `type()` 组装最终接口类：不再把动态基类写进 class 头部。"""
        # impl 必须排在最前：它带着 block_name / bound_ui / 转发方法等覆盖项，
        # 若排在前置基类之后，MRO 会让 BaseMachine 的默认属性把它们盖住。
        bases = _io_bases(impl, *tuple(extra_bases))

        def __init__(self, dim, x, y, z, block_entity_data):
            super(final_cls, self).__init__(dim, x, y, z, block_entity_data)
            self._setup_io()

        final_cls = type(
            name,
            bases,
            {
                "__module__": __name__,
                "__init__": __init__,
            },
        )
        return final_cls

    class _CapacitorBankEnergyInputImpl(_CapacitorBankIOBase):
        block_name = IO_INPUT
        bound_ui = None  # 同上：自定义容器，界面靠 screen_name 打开
        ui_key = UI_KEY_INPUT
        store_rf_max = 1
        energy_io_mode = (0, 0, 0, 0, 0, 0)  # 六面受电

        def GetEnergyTransferLimits(self, period_ticks):
            m = self.getMachineRef()
            if m is None:
                return 0, 0
            # 不设单口上限：只受控制器（框架剩余空间）约束
            incoming, _outgoing = m.GetEnergyTransferLimits(period_ticks)
            return incoming, 0

        def AddPower(self, rf):
            # type: (int) -> tuple[bool, int]
            if not self.io_enabled:
                return False, rf
            m = self.getMachineRef()
            if m is None:
                return False, rf
            return m.AddPower(rf)

    class _CapacitorBankEnergyOutputImpl(_CapacitorBankIOBase):
        block_name = IO_OUTPUT
        bound_ui = None  # 同上：自定义容器，界面靠 screen_name 打开
        ui_key = UI_KEY_OUTPUT
        store_rf_max = 1
        energy_io_mode = (1, 1, 1, 1, 1, 1)  # 六面供电（电线按面模式判定可抽取）

        def GetEnergyTransferLimits(self, period_ticks):
            m = self.getMachineRef()
            if m is None:
                return 0, 0
            # 不设单口上限：只受控制器（框架现有电量）约束
            _incoming, outgoing = m.GetEnergyTransferLimits(period_ticks)
            return 0, outgoing

        def TakeoutPower(self, rf):
            # type: (int) -> int
            if not self.io_enabled:
                return 0
            m = self.getMachineRef()
            if m is None:
                return 0
            return m.TakeoutPower(rf)

        def GivebackPower(self, rf):
            # type: (int) -> None
            # 旧签名入口：rf 视为整笔原样退回。电容库自己的端点在结算时会走
            # SettleExtract(taken, accepted)，那里才能精确知道成交多少。
            m = self.getMachineRef()
            if m is not None:
                m.GivebackPower(rf)

        def OutputPower(self, rf):
            # type: (int) -> tuple[bool, int]
            # 电容库不实现"主动推电"：结算模型是取电方（电线）主动拉。
            # 前置 BasePowerProvider.GeneratePower 会把没推出去的电写进接口
            # 自己的 store_rf（上限 1），等于凭空造电，所以这里直接如实拒绝，
            # 让调用方按自己的电池/线缆逻辑处理剩余电量。
            return False, rf

    # 最终类按运行期真实基类组装（`_io_bases` 去重 + 去掉祖先项），
    # 既避免机审 duplicate-bases，也兼容前置改版后 BaseInterface 继承 GUIControl 的情况。
    EnergyInput = _compose_io(
        "CapacitorBankEnergyInput",
        _CapacitorBankEnergyInputImpl,
        (_GUIControl, _BaseInterface),
    )
    EnergyOutput = _compose_io(
        "CapacitorBankEnergyOutput",
        _CapacitorBankEnergyOutputImpl,
        (_BasePowerProvider, _BaseInterface, _GUIControl),
    )
    return EnergyInput, EnergyOutput


# ================================================================ 事件
def _install_event_listeners():
    @EntityPlaceBlockAfterServerEvent.Listen()
    def on_placed(event):
        # type: (EntityPlaceBlockAfterServerEvent) -> None
        if event.fullName in SHELL_BLOCKS:
            _queue_recheck(event.dimensionId, event.x, event.y, event.z)

    @ServerPlaceBlockEntityEvent.Listen()
    def on_be_placed(event):
        # type: (ServerPlaceBlockEntityEvent) -> None
        if event.blockName in SHELL_BLOCKS:
            _queue_recheck(event.dimension, event.posX, event.posY, event.posZ)

    @BlockRemoveServerEvent.Listen()
    def on_removed(event):
        # type: (BlockRemoveServerEvent) -> None
        if event.fullName in SHELL_BLOCKS:
            _queue_recheck(event.dimension, event.x, event.y, event.z)

    @ChunkLoadedServerEvent.Listen()
    def on_chunk_loaded(event):
        # type: (ChunkLoadedServerEvent) -> None
        # 新区块加载可能补全结构边缘，重算本区块及邻区块的控制器。
        # 先用包围盒粗筛，避免每次区块加载都对全部控制器做 9 次循环。
        # 同时丢掉该区块的边界缓存：离线期间被改过的方块不会发事件。
        lo_x = (event.chunkPosX - 1) * 16
        hi_x = (event.chunkPosX + 2) * 16
        lo_z = (event.chunkPosZ - 1) * 16
        hi_z = (event.chunkPosZ + 2) * 16
        for key in tuple(_controllers):
            if key[0] != event.dimension:
                continue
            ctrl = _controllers.get(key)
            if ctrl is None:
                continue
            ctrl.ForgetChunk(event.chunkPosX, event.chunkPosZ)
            bounds = getattr(ctrl, "_bounds", None)
            if bounds is not None and (
                bounds[3] < lo_x or bounds[0] >= hi_x
                or bounds[5] < lo_z or bounds[2] >= hi_z
            ):
                continue
            _pending_recheck.add(key)
        if _pending_recheck:
            global _recheck_scheduled
            if not _recheck_scheduled:
                _recheck_scheduled = True
                ExecLater(1, _flush_recheck)

    @ChunkAcquireDiscardedServerEvent.Listen()
    def on_chunk_unloaded(event):
        # type: (ChunkAcquireDiscardedServerEvent) -> None
        for key in tuple(_controllers):
            if key[0] != event.dimension:
                continue
            ctrl = _controllers.get(key)
            if ctrl is None:
                continue
            # 该区块的边界缓存作废：重新加载时要按真实方块重扫。
            # 缓存里"某位置是空气"的记录在区块卸载期间可能已经失效。
            ctrl.ForgetChunk(event.chunkPosX, event.chunkPosZ)
            if (key[1] // 16 == event.chunkPosX
                    and key[3] // 16 == event.chunkPosZ):
                ctrl._state = STATE_UNLOADED
                ctrl._unbind_ios()
                ctrl._write_aggregates()

    @ServerUninitCallback()
    def on_uninit():
        _controllers.clear()
        _pending_recheck.clear()
        _engine.Reset()


# ================================================================ 入口
def RegisterAll():
    # type: () -> None
    global _BaseMachine, _BasePowerProvider, _GUIControl
    global _OperationListener, _BaseInterface, _GetMachineWithoutCls, _RegisterMachine
    global _DEACTIVE_STRUCTURE_BROKEN, _inited
    if _inited:
        return
    _inited = True

    api = RequireModule(ST_SERVER_EXPORT_MACHINERY)
    _BaseMachine = api.BaseMachine
    _BasePowerProvider = api.BasePowerProvider
    _GUIControl = api.GUIControl
    _OperationListener = api.OperationListener
    _RegisterMachine = api.RegisterMachine
    _GetMachineWithoutCls = RequireModule(ST_SERVER_POOL).GetMachineWithoutCls
    _BaseInterface = RequireModule(ST_SERVER_INTERFACES).BaseInterface
    _DEACTIVE_STRUCTURE_BROKEN = RequireModule(
        ST_COMMON_FLAGS
    ).DEACTIVE_FLAG_STRUCTURE_BROKEN

    Frame = _build_frame_class()
    Controller = _build_controller_class()
    EnergyInput, EnergyOutput = _build_io_classes()

    for cls in (Frame, Controller, EnergyInput, EnergyOutput):
        try:
            _RegisterMachine(cls)
            _registered.append(cls)
            log_info("capacitor bank registered: %s", cls.block_name)
        except Exception as error:
            log_error("capacitor bank register failed: %s: %r", cls.block_name, error)

    # 两个接口必须走「外部能量端点」，不能当前置的 radium 机器端口：
    # radium 端口拿接口自己的 store_rf（恒 0、上限 1）结算，输出口抽不出电、
    # 输入口一次只能进 1 RF。注册成功后把它们标成非能源机器，前置就会跳过
    # radium 端口登记，改由 capacitor_bank_energy_port 转发控制器。
    # 注册失败（老版本前置没有 export.energy）时保持原样，退回机器端点。
    port_ok = False
    if _energy_port is not None:
        try:
            port_ok = _energy_port.Register()
        except Exception as error:
            log_error("capacitor bank: energy port register failed: %r", error)
    if port_ok:
        EnergyInput.is_non_energy_machine = True
        EnergyOutput.is_non_energy_machine = True
        log_info("capacitor bank: 输入/输出口走外部能量端点")
    else:
        log_error(
            "capacitor bank: 外部能量端点不可用，接口退回前置机器端点"
            "（输出口可能无法给 radium 机器供电）"
        )

    # 开关事件：接口自己处理（每个接口独立配置），按需取实例而不依赖缓存
    @CapacitorBankActionRequest.Listen()
    def on_action(event):
        # type: (CapacitorBankActionRequest) -> None
        if event.op not in (
            CapacitorBankActionRequest.OPERATION_INPUT,
            CapacitorBankActionRequest.OPERATION_OUTPUT,
        ):
            return
        try:
            dim = CF.CreateDimension(event.player_id).GetEntityDimensionId()
        except Exception:
            return
        name = _block_name_at(dim, event.x, event.y, event.z)
        if name not in (IO_INPUT, IO_OUTPUT):
            return
        machine = _machine_at(dim, event.x, event.y, event.z, name)
        if machine is None:
            return
        machine.io_enabled = bool(event.value)
        machine.CallSync()
        # 关了开关的接口不能再被电线当端点：刷一次接入点分类
        if _energy_port is not None:
            _energy_port.RefreshAt(dim, event.x, event.y, event.z)

    _install_event_listeners()
    log_info("capacitor bank modules registered: %d", len(_registered))
