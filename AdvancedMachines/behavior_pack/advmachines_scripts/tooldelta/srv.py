# coding=utf-8
from mod.server.extraServerApi import GetComponent, GetLevelId, GetEngineCompFactory

CF = GetEngineCompFactory()
LEVEL_ID = GetLevelId()


def GetLevelComponent(namespace, name):
    return GetComponent(LEVEL_ID, namespace, name)


def _CreateServerComp(create_name):
    # 每次现取工厂与关卡 id：模块级 CF / LEVEL_ID 在退出存档重进、切换关卡后会失效，
    # 表现是组件接口静默失败或抛引擎异常（MC Studio 单进程看不出来）。
    factory = GetEngineCompFactory()
    creator = getattr(factory, create_name, None)
    if creator is None:
        raise AttributeError("GetEngineCompFactory has no %s" % create_name)
    return creator(GetLevelId())


def GetItemComp():
    """服务端物品组件（CreateItem），用于读写容器物品。"""
    return _CreateServerComp("CreateItem")


def GetBlockInfoComp():
    """服务端方块信息组件（CreateBlockInfo）：GetBlockNew / GetBlockTags 等。"""
    return _CreateServerComp("CreateBlockInfo")


def GetBlockStateComp():
    """服务端方块状态组件（CreateBlockState）：GetBlockStates / SetBlockStates。"""
    return _CreateServerComp("CreateBlockState")


def GetBlockEntityDataComp():
    """服务端自定义方块实体数据组件（CreateBlockEntityData）：读写并直接落盘。"""
    return _CreateServerComp("CreateBlockEntityData")


def GetChunkSourceComp():
    """服务端区块组件（CreateChunkSource）：CheckChunkState 等。"""
    return _CreateServerComp("CreateChunkSource")


__all__ = [
    "CF",
    "LEVEL_ID",
    "GetLevelComponent",
    "GetItemComp",
    "GetBlockInfoComp",
    "GetBlockStateComp",
    "GetBlockEntityDataComp",
    "GetChunkSourceComp",
]
