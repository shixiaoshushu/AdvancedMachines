from mod_log import logger

from ..events.server.ui import CreateUIRequest, PushUIRequest, ForceRemoveUIRequest
from ..events.client.control import OnKeyPressInGame
from ..ui.reg import GetScreen
from .pool import GetActiveToolDeltaScreen


# 这些事件是全局的：NotifyToClient 投递到引擎命名空间，同一客户端上所有模组的
# tooldelta 副本都会收到。前置（skybluetech_scripts.tooldelta）也监听同名事件，
# 它查不到我们的界面 key 会直接 raise。为了让日志干净、也为了不打断同一事件的
# 后续派发，本副本只处理自己注册过的界面 key，其余静默跳过。
# 说明：只跳过"未注册"的 key；注册过但实例化失败仍然会照常报错，不会被吞掉。
def _get_own_screen(ui_key):
    # type: (str) -> object
    ui = GetScreen(ui_key)
    if ui is None:
        logger.debug("ToolDelta: skip ui event for unregistered screen " + ui_key)
    return ui


@CreateUIRequest.Listen()
def onCreateUIRequest(event):
    # type: (CreateUIRequest) -> None
    ui = _get_own_screen(event.ui_key)
    if ui is None:
        return
    ui.CreateUI(params=event.params)


@PushUIRequest.Listen()
def onPushUIRequest(event):
    # type: (PushUIRequest) -> None
    ui = _get_own_screen(event.ui_key)
    if ui is None:
        return
    ui.PushUI(params=event.params)


@ForceRemoveUIRequest.Listen()
def onForceRemoveUIRequest(event):
    # type: (ForceRemoveUIRequest) -> None
    uiNode = GetActiveToolDeltaScreen(event.ui_key)
    if uiNode is None:
        return
    uiNode.RemoveUI()
