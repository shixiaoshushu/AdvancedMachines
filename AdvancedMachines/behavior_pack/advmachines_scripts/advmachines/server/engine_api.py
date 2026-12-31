# coding=utf-8
"""引擎管理器对象的惰性缓存（服务端专用）。

`CF.CreateBlockInfo(LEVEL_ID)` / `CreateBlockState` / `CreateChunkSource` /
`CreateBlockEntityData` 每调一次都会新建一个管理器包装对象。电容库的结构重算、
电量读写、连接刷新是高频路径（一次结构重算就是几百次调用），
把这些对象缓存成模块级单例，可以去掉"每次调用一次构造"的固定开销。

2026-12 修复（真实游戏里引擎接入异常）：
    以前直接从 `tooldelta.srv` 导入模块级的 `CF = GetEngineCompFactory()` 与
    `LEVEL_ID = GetLevelId()`。那两个常量在本模组脚本包 import 时就固定了：
    真实游戏里退出存档/重进、切关卡或重连后，旧的工厂/关卡 id 会失效，
    缓存下来的管理器也会跟着失效（MC Studio 每次都是新进程，看不出来）。
    现在改为：
      * 每次都从 `mod.server.extraServerApi` 现取 `GetEngineCompFactory()` 与
        `GetLevelId()`（各一次 C 调用，开销可忽略）；
      * 缓存按关卡 id 分桶，关卡 id 一变自动清空重建；
      * 卸载时 `Reset()` 仍然可用。
"""
import mod.server.extraServerApi as _api

_cache = {}


def Factory():
    # type: () -> object
    """现取的引擎组件工厂（不要长期缓存跨存档复用）。"""
    return _api.GetEngineCompFactory()


def LevelId():
    # type: () -> int
    """现取的当前关卡 id。"""
    return _api.GetLevelId()


def _get(key, factory_attr):
    # type: (str, str) -> object
    level = LevelId()
    bucket = _cache.get(level)
    if bucket is None:
        bucket = _cache[level] = {}
    obj = bucket.get(key)
    if obj is None:
        obj = getattr(Factory(), factory_attr)(level)
        bucket[key] = obj
    return obj


def BlockInfo():
    # type: () -> object
    return _get("block_info", "CreateBlockInfo")


def BlockState():
    # type: () -> object
    return _get("block_state", "CreateBlockState")


def ChunkSource():
    # type: () -> object
    return _get("chunk_source", "CreateChunkSource")


def BlockEntityData():
    # type: () -> object
    return _get("block_entity_data", "CreateBlockEntityData")


def Dimension(player_id):
    # type: (str) -> object
    """`CF.CreateDimension(player_id)` 是带参数的工厂，不能缓存，每次现取。"""
    return Factory().CreateDimension(player_id)


def Msg(player_id):
    # type: (str) -> object
    return Factory().CreateMsg(player_id)


def LevelComponent(namespace, name):
    # type: (str, str) -> object
    """取已注册的关卡级组件（不创建）；不存在时返回 None。

    用于可选兼容层（如 Radium 的 `radium:transfer`）：用 GetComponent 而不是
    CreateComponent，对方未加载时不会凭空造出组件。
    """
    try:
        return _api.GetComponent(LevelId(), namespace, name)
    except Exception:
        return None


def Reset():
    # type: () -> None
    """服务端卸载时清掉，避免重连后拿到上一局的失效门面。"""
    _cache.clear()
