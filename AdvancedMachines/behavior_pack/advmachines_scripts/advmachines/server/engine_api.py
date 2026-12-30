# coding=utf-8
"""引擎管理器对象的惰性缓存（服务端专用）。

`CF.CreateBlockInfo(LEVEL_ID)` / `CreateBlockState` / `CreateChunkSource` /
`CreateBlockEntityData` 每调一次都会新建一个管理器包装对象。电容库的结构重算、
电量读写、连接刷新是高频路径（一次结构重算就是几百次调用），
把这些对象缓存成模块级单例，可以去掉"每次调用一次构造"的固定开销。

这些管理器都是无状态的门面（真正持有状态的是引擎侧的世界数据），
跨 tick 复用是安全的 —— 前置各模块之所以每次新建，只是因为调用频率低。

注意：`CF.CreateDimension(player_id)` 是**带参数**的工厂，不能缓存，这里不提供。
"""
from advmachines_scripts.tooldelta.srv import CF, LEVEL_ID

_cache = {}


def _get(key, factory):
    obj = _cache.get(key)
    if obj is None:
        obj = factory(LEVEL_ID)
        _cache[key] = obj
    return obj


def BlockInfo():
    # type: () -> object
    return _get("block_info", CF.CreateBlockInfo)


def BlockState():
    # type: () -> object
    return _get("block_state", CF.CreateBlockState)


def ChunkSource():
    # type: () -> object
    return _get("chunk_source", CF.CreateChunkSource)


def BlockEntityData():
    # type: () -> object
    return _get("block_entity_data", CF.CreateBlockEntityData)


def Reset():
    # type: () -> None
    """服务端卸载时清掉，避免重连后拿到上一局的失效门面。"""
    _cache.clear()
