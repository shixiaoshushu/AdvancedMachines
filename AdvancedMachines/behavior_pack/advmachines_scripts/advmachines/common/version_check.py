# coding=utf-8
"""前置版本检查与常驻警报。

要求《蔚蓝科技》>= 2.0.0。不满足（未安装 / 版本过低 / 取不到版本号）时：

    * 不初始化本附属的任何业务 —— 前置接口不兼容，硬初始化只会到处报错；
    * 服务端在聊天栏**持续**播报红色警报，直到玩家处理。

必须在"前置完全没装"的前提下也能执行完，所以取版本号只用
mod.server / mod.client 的原始 ImportModule，不走本项目的 modules.py
（那一层要先判定前置模块能否取到，恰恰是这里要判的东西）。
"""
import traceback

FRONTEND_MODULE = "skybluetech_scripts.skybluetech.common"
FRONTEND_MIN_VERSION = (2, 0, 0)

# 逐字使用发行说明里的措辞，不要改标点。
VERSION_ERROR_TEXT = (
    "在启动运行时发生了一个错误,蔚蓝科技 高级机器需要前置蔚蓝科技版本至少为2.0.0;"
    "而您当前未安装或者安装了未知的版本，请检查后再试"
)

WARN_INTERVAL = 1.0   # 常驻播报间隔（秒）
JOIN_DELAY = 1.0      # 玩家进服后首条警报的延迟（聊天框此时才就绪）

_server_checked = None
_client_checked = None
_loop_started = False
_join_listened = False


def _log(msg):
    # type: (str) -> None
    try:
        from mod_log import logger

        logger.info("[AdvancedMachines] " + msg)
    except Exception:
        pass


def _read_version(side):
    # type: (str) -> tuple | None
    """读前置版本号；未安装 / 取不到模块 / 没有 MOD_VERSION / 格式异常都返回 None。"""
    try:
        if side == "server":
            import mod.server.extraServerApi as api
        else:
            import mod.client.extraClientApi as api
        module = api.ImportModule(FRONTEND_MODULE)
        if module is None:
            return None
        return tuple(int(v) for v in getattr(module, "MOD_VERSION"))
    except Exception:
        return None


def _version_ok(side):
    # type: (str) -> bool
    """版本是否达标；结果缓存，整个进程只判一次。"""
    global _server_checked, _client_checked
    if side == "server":
        if _server_checked is None:
            version = _read_version("server")
            _server_checked = bool(
                version is not None and version >= FRONTEND_MIN_VERSION
            )
            _log(
                "frontend version %r, need >= %r -> %s"
                % (version, FRONTEND_MIN_VERSION, "OK" if _server_checked else "FAIL")
            )
        return _server_checked
    if _client_checked is None:
        version = _read_version("client")
        _client_checked = bool(
            version is not None and version >= FRONTEND_MIN_VERSION
        )
    return _client_checked


def ServerVersionOK():
    # type: () -> bool
    return _version_ok("server")


def ClientVersionOK():
    # type: () -> bool
    return _version_ok("client")


# ---------------------------------------------------------------- 警报播报
def _say(player_id):
    # type: (str) -> None
    try:
        import mod.server.extraServerApi as serverApi

        comp = serverApi.GetEngineCompFactory().CreateMsg(player_id)
        comp.NotifyOneMessage(player_id, "§c" + VERSION_ERROR_TEXT, "§c")
    except Exception:
        traceback.print_exc()


def _schedule(func, delay):
    # type: (object, float) -> None
    """延迟执行；定时器不可用时退化成直接调用（宁可多发一条，也不要静默失败）。"""
    try:
        from advmachines_scripts.tooldelta.utils.timer import ExecLater

        ExecLater(delay, func)
    except Exception:
        try:
            func()
        except Exception:
            traceback.print_exc()


def _loop():
    # type: () -> None
    """给所有在线玩家播一遍，然后排下一次。只播一次的话，玩家进世界时聊天框
    还没就绪、或者被别的消息顶走，就会以为模组只是没生效。"""
    if ServerVersionOK():
        return
    try:
        import mod.server.extraServerApi as serverApi

        players = serverApi.GetPlayerList()
    except Exception:
        players = []
    for player_id in players:
        _say(player_id)
    _schedule(_loop, WARN_INTERVAL)


def _on_player_join(event):
    # type: (object) -> None
    if ServerVersionOK():
        return
    # tooldelta 的事件监听传的是事件实例（.id），原始引擎监听传的是 dict。
    if isinstance(event, dict):
        player_id = event.get("id")
    else:
        player_id = getattr(event, "id", None)
    if not player_id:
        return

    def _do():
        if not ServerVersionOK():
            _say(player_id)

    _schedule(_do, JOIN_DELAY)


def CheckAndWarn():
    # type: () -> bool
    """服务端启动时调用；不达标就启动常驻播报并返回 False。"""
    global _loop_started, _join_listened
    if ServerVersionOK():
        return True

    if not _join_listened:
        try:
            from advmachines_scripts.tooldelta.events.server import (
                AddServerPlayerEvent,
            )

            AddServerPlayerEvent.Listen()(_on_player_join)
            _join_listened = True
        except Exception:
            traceback.print_exc()

    if not _loop_started:
        _loop_started = True
        _loop()
    return False
