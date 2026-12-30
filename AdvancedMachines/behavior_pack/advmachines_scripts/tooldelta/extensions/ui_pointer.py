# coding=utf-8
from mod.client.extraClientApi import GetLocalPlayerId
from ..cli import CF, LEVEL_ID


def GetMousePosition():
    return CF.CreateActorMotion(GetLocalPlayerId()).GetMousePosition()


def SetPointerCallbacks(button, on_move, on_cancel):
    button.base.AddTouchEventParams({"isSwallow": True})
    button.base.SetButtonTouchMoveCallback(on_move)
    button.base.SetButtonTouchCancelCallback(on_cancel)


def ShowTip(message):
    CF.CreateGame(LEVEL_ID).SetTipMessage(message)
