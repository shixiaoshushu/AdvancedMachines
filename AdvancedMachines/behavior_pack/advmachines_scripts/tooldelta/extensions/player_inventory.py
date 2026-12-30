# coding=utf-8
from mod.server.extraServerApi import GetMinecraftEnum
from ..srv import CF
from ..define import Item


def GetSelectedSlot(player_id):
    return CF.CreateItem(player_id).GetSelectSlotId()


def GetInventoryItem(player_id, slot):
    data = CF.CreateItem(player_id).GetPlayerItem(
        GetMinecraftEnum().ItemPosType.INVENTORY, slot, True)
    return Item.from_dict(data) if data else None


def SetInventoryItem(player_id, slot, item):
    key = (GetMinecraftEnum().ItemPosType.INVENTORY, slot)
    result = CF.CreateItem(player_id).SetPlayerAllItems({key: item.marshal()})
    return bool(result and result.get(key))
