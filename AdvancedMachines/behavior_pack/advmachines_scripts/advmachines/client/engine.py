# coding=utf-8
"""客户端引擎组件的惰性访问。

不要在模块级缓存 `CF = GetEngineCompFactory()`。本模组的客户端模块在
`OnClientInited` 阶段就被导入，那时引擎组件工厂还没完全就绪，缓存下来的对象
之后调用 `CreateBlockInfo(...)` 一律返回 None —— 表现就是每 tick 抛
`AttributeError: 'NoneType' object has no attribute 'GetBlockEntityData'`，
界面完全不刷新，日志还被刷屏。

统一在这里现取现用，并统一处理取不到的情况。
"""
from mod.client.extraClientApi import GetEngineCompFactory, GetLevelId

__all__ = ["BlockInfo", "ReadExData", "BlockId"]


def BlockInfo():
    # type: () -> object
    return GetEngineCompFactory().CreateBlockInfo(GetLevelId())


def ReadExData(pos):
    # type: (tuple) -> object
    """读方块实体的 exData；未加载/组件不可用时返回 None。"""
    if not pos:
        return None
    try:
        data = BlockInfo().GetBlockEntityData(tuple(pos))
    except Exception:
        return None
    if data is None:
        return None
    try:
        return data["exData"]
    except Exception:
        return None


def BlockId(pos):
    # type: (tuple) -> str
    if not pos:
        return ""
    try:
        block = BlockInfo().GetBlock(tuple(pos))
    except Exception:
        return ""
    return block[0] if block else ""
