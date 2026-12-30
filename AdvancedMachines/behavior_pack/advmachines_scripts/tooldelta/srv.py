# coding=utf-8
from mod.server.extraServerApi import GetComponent, GetLevelId, GetEngineCompFactory

CF = GetEngineCompFactory()
LEVEL_ID = GetLevelId()

def GetLevelComponent(namespace, name):
    return GetComponent(LEVEL_ID, namespace, name)


__all__ = ["CF", "LEVEL_ID", "GetLevelComponent"]
