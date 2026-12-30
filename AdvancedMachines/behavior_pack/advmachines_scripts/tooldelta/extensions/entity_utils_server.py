# coding=utf-8
"""Shared server entity queries, data reads and sensing-region helpers."""
from mod.server.extraServerApi import GetMinecraftEnum, GetPlayerList

from ..srv import CF, LEVEL_ID

EntityType = GetMinecraftEnum().EntityType


def CreateEntityRegion(dim, name, bounds, callback):
    return CF.CreateDimension(LEVEL_ID).CreateEntityAOI(dim, name, bounds, callback)


def DeleteEntityRegion(dim, name):
    return CF.CreateDimension(LEVEL_ID).DeleteEntityAOI(dim, name)


def GetEntityType(entity_id):
    return CF.CreateEngineType(entity_id).GetEngineType()


def GetAiEnabled(entity_id):
    return CF.CreateControlAi(entity_id).GetBlockControlAi()


def GetEntityData(entity_id, key):
    return CF.CreateExtraData(entity_id).GetExtraData(key)


def GetEntityPosition(entity_id):
    return CF.CreatePos(entity_id).GetFootPos()


def IsEntityAlive(entity_id):
    return CF.CreateGame(LEVEL_ID).IsEntityAlive(entity_id)


def GetEntityDimension(entity_id):
    return CF.CreateDimension(entity_id).GetEntityDimensionId()


def GetOnlinePlayers():
    return GetPlayerList()
