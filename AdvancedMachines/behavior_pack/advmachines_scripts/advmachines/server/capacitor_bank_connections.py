# coding=utf-8
"""电容库外壳的六向连接状态维护（无缝纹理的服务端半边）。

照前置 multiblock_shell_connections.py 的模式自建：
    放置 / 拆除 / 邻居变化 / 区块加载时，检查六邻是否属于本族方块，
    把结果写进 skybluetech:connection_<face> 布尔状态；
    客户端模型按这些状态切换骨组显隐，实现无缝连接纹理。

与前置不同族：本族四种方块互连，不与前置电池仓/熔岩钻外壳连接。
连接键沿用 skybluetech:connection_*（电线逻辑也写这组键，同键互认）。
"""
from advmachines_scripts.tooldelta.events.server import (
    BlockNeighborChangedServerEvent,
    BlockRemoveServerEvent,
    EntityPlaceBlockAfterServerEvent,
    ServerPlaceBlockEntityEvent,
)
from advmachines_scripts.tooldelta.events.server.world import (
    ChunkAcquireDiscardedServerEvent,
    ChunkLoadedServerEvent,
)
from advmachines_scripts.tooldelta.general import ServerUninitCallback
from advmachines_scripts.tooldelta.srv import CF, LEVEL_ID  # noqa: F401
from advmachines_scripts.tooldelta.utils.timer import ExecLater

from advmachines_scripts.advmachines.server import engine_api as _engine

from advmachines_scripts.advmachines.common.capacitor_bank_def import (
    CONNECTION_STATE_PREFIX,
    NEIGHBOR_STATES,
    SHELL_BLOCKS,
)

_pending_positions = set()  # type: set[tuple[int, int, int, int]]
# 只索引已加载的外壳，区块加载时修复边界邻接，无需遍历区块内所有方块。
_loaded_shells = {}  # type: dict[tuple[int, int, int], set[tuple[int, int, int]]]


def _refresh_connections(dimension, x, y, z):
    # type: (int, int, int, int) -> None
    pos = (x, y, z)
    block_info = _engine.BlockInfo()
    block = block_info.GetBlockNew(pos, dimension)
    if block is None:
        return
    chunk_key = (dimension, x // 16, z // 16)
    if block.get("name") not in SHELL_BLOCKS:
        positions = _loaded_shells.get(chunk_key)
        if positions is not None:
            positions.discard(pos)
            if not positions:
                _loaded_shells.pop(chunk_key, None)
        return
    _loaded_shells.setdefault(chunk_key, set()).add(pos)
    block_state = _engine.BlockState()
    states = block_state.GetBlockStates(pos, dimension)
    if states is None:
        return
    changed = False
    for (dx, dy, dz), face in NEIGHBOR_STATES:
        neighbor = block_info.GetBlockNew((x + dx, y + dy, z + dz), dimension)
        # 读取失败不是空气，不覆盖尚未加载/不可读取位置的已有状态。
        if neighbor is None:
            continue
        connected = neighbor.get("name") in SHELL_BLOCKS
        state_name = CONNECTION_STATE_PREFIX + face
        if states.get(state_name) != connected:
            states[state_name] = connected
            changed = True
    if changed:
        # 仅更新六向连接，原样保留朝向与 active 等其他状态。
        block_state.SetBlockStates(pos, states, dimension)


def _flush_pending():
    # type: () -> None
    positions = tuple(_pending_positions)
    _pending_positions.clear()
    for dimension, x, y, z in positions:
        _refresh_connections(dimension, x, y, z)


def RefreshForPositions(dimension, positions):
    # type: (int, object) -> None
    """由控制器在结构重算后调用：把一批位置的六向连接状态直接重算一遍。

    放置 / 拆除事件已经维护过一次，这里是不依赖事件时序的兜底 ——
    结构重算时所有成员一起刷新，避免个别方块漏更新导致拼缝里有边框残留
    （表现就是"无缝纹理连不上"）。只写有变化的方块，重复调用是幂等的。
    """
    for x, y, z in positions:
        _refresh_connections(dimension, x, y, z)


def RefreshNeighborhood(dimension, positions):
    # type: (int, object) -> None
    """只刷新"这些位置及其六邻居"的连接状态。

    结构重算时用：成员变化通常只有 1 格（放/拆一个方块），
    全量刷新整结构（每个方块 1 次状态读 + 6 次邻居读）是纯浪费。
    """
    todo = set()
    for x, y, z in positions:
        todo.add((x, y, z))
        for (dx, dy, dz), _face in NEIGHBOR_STATES:
            todo.add((x + dx, y + dy, z + dz))
    for x, y, z in todo:
        _refresh_connections(dimension, x, y, z)


def _queue_refresh(dimension, x, y, z):
    # type: (int, int, int, int) -> None
    was_empty = not _pending_positions
    _pending_positions.add((dimension, x, y, z))
    if was_empty:
        ExecLater(0, _flush_pending)


def _queue_neighborhood(dimension, x, y, z):
    # type: (int, int, int, int) -> None
    _queue_refresh(dimension, x, y, z)
    for (dx, dy, dz), _face in NEIGHBOR_STATES:
        _queue_refresh(dimension, x + dx, y + dy, z + dz)


@EntityPlaceBlockAfterServerEvent.Listen()
def on_entity_placed(event):
    # type: (EntityPlaceBlockAfterServerEvent) -> None
    if event.fullName in SHELL_BLOCKS:
        _queue_neighborhood(event.dimensionId, event.x, event.y, event.z)


@ServerPlaceBlockEntityEvent.Listen()
def on_block_entity_placed(event):
    # type: (ServerPlaceBlockEntityEvent) -> None
    if event.blockName in SHELL_BLOCKS:
        _queue_neighborhood(event.dimension, event.posX, event.posY, event.posZ)


@BlockNeighborChangedServerEvent.Listen()
def on_neighbor_changed(event):
    # type: (BlockNeighborChangedServerEvent) -> None
    if event.blockName not in SHELL_BLOCKS:
        return
    # 邻块仅改变状态不会改变能否连接，避免状态写入相互触发。
    if event.fromBlockName == event.toBlockName:
        return
    distance = (
        abs(event.neighborPosX - event.posX)
        + abs(event.neighborPosY - event.posY)
        + abs(event.neighborPosZ - event.posZ)
    )
    if distance != 1:
        return
    _queue_refresh(event.dimensionId, event.posX, event.posY, event.posZ)


@BlockRemoveServerEvent.Listen()
def on_block_removed(event):
    # type: (BlockRemoveServerEvent) -> None
    if event.fullName in SHELL_BLOCKS:
        # 同步移除回调仍能读到旧方块；下一 tick 按现状更新，也兼容快速重放。
        _queue_neighborhood(event.dimension, event.x, event.y, event.z)


def _queue_loaded_positions(dimension, positions):
    # type: (int, tuple[tuple[int, int, int], ...]) -> None
    for x, y, z in positions:
        _queue_refresh(dimension, x, y, z)


@ChunkLoadedServerEvent.Listen()
def on_chunk_loaded(event):
    # type: (ChunkLoadedServerEvent) -> None
    positions = set(
        (block["posX"], block["posY"], block["posZ"])
        for block in event.blockEntities
        if block["blockName"] in SHELL_BLOCKS
    )
    chunk_x, chunk_z = event.chunkPosX, event.chunkPosZ
    chunk_key = (event.dimension, chunk_x, chunk_z)
    if positions:
        _loaded_shells[chunk_key] = positions.copy()
    else:
        _loaded_shells.pop(chunk_key, None)
    # 即使新加载区块没有外壳，也要修复邻区块面向它的边界外壳。
    for dx, dz, axis, boundary in (
        (-1, 0, 0, chunk_x * 16 - 1),
        (1, 0, 0, (chunk_x + 1) * 16),
        (0, -1, 2, chunk_z * 16 - 1),
        (0, 1, 2, (chunk_z + 1) * 16),
    ):
        neighbor_key = (event.dimension, chunk_x + dx, chunk_z + dz)
        for pos in _loaded_shells.get(neighbor_key, ()):
            if pos[axis] == boundary:
                positions.add(pos)
    if positions:
        ExecLater(1, _queue_loaded_positions, event.dimension, tuple(positions))


@ChunkAcquireDiscardedServerEvent.Listen()
def on_chunk_unloaded(event):
    # type: (ChunkAcquireDiscardedServerEvent) -> None
    _loaded_shells.pop((event.dimension, event.chunkPosX, event.chunkPosZ), None)


@ServerUninitCallback()
def on_server_uninit():
    # type: () -> None
    _pending_positions.clear()
    _loaded_shells.clear()