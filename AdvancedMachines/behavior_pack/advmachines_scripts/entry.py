# coding=utf-8
"""按“前置是否已加载”决定何时启动本附属。

顺序问题：附属与前置的加载顺序不确定。前置先加载时直接跑；本附属先加载时，
等前置广播 Loaded 事件再跑。两种情况都不能重复初始化。

注意：能 ImportModule 到前置模块 ≠ 前置业务已就绪（配方集合是加载末尾才建的），
所以必须看 IsServerLoaded() / IsClientLoaded()，不能只看模块是否存在。

2026-12 修复（真实游戏里"版本检测一直卡、完全用不了"）：
    以前 init_server/init_client 在版本检查不通过时直接 return，连 Loaded 事件都不订阅；
    而且版本检查把"当前读不到前置模块"缓存成永久失败。
    真实游戏里本附属可能先于前置初始化（或前置模块还没被引擎允许导入），
    于是版本号读成 None -> 永久刷版本警报、永远不启动；
    MC Studio 本地测试时前置往往已就绪，所以看不出问题。
    现在：
      1. 无论版本状态如何都先订阅前置 Loaded 事件；
      2. "读不到模块"不再视为最终失败：按 0.5s 间隔有限次重试（约 10 秒），
         期间前置加载完成或模块变为可导入就立刻通过并启动；只有确认版本过低
         （前置存在但版本 < 2.0.0）或重试耗尽后，才进入常驻警报。
"""
from advmachines_scripts.advmachines.common.const import ST_EXPORT_EVENTS, LOG_PREFIX
from advmachines_scripts.advmachines.common.loaded_events import (
    SkyblueTechServerLoaded,
    SkyblueTechClientLoaded,
)
from advmachines_scripts.advmachines.common.modules import ImportModule

# 读不到前置模块时的重试节奏（秒 / 次数）：约 10 秒后仍读不到才判定为“未安装”
RETRY_INTERVAL = 0.5
RETRY_LIMIT = 20

_server_started = False
_client_started = False
_server_listening = False
_client_listening = False


def _log(msg):
    try:
        print(LOG_PREFIX + " " + msg)
    except Exception:
        pass


def _schedule(func, delay):
    # type: (object, float) -> bool
    """延迟调用 func；定时器不可用时返回 False（调用方自行决定是否降级）。"""
    try:
        from advmachines_scripts.tooldelta.utils.timer import ExecLater

        ExecLater(delay, func)
        return True
    except Exception:
        return False


def _start_server(_event=None):
    global _server_started
    if _server_started:
        return
    _server_started = True
    from advmachines_scripts.advmachines import server

    server.Init()


def _start_client(_event=None):
    global _client_started
    if _client_started:
        return
    _client_started = True
    from advmachines_scripts.advmachines import client

    client.Init()


def _check_server():
    # type: () -> bool
    """前置模块暴露了 Loaded 标志就据此判断；返回是否已启动。"""
    events = ImportModule(ST_EXPORT_EVENTS)
    if events is None:
        _log("SkyblueTech not available, waiting for its loaded event")
        return False
    if not hasattr(events, "IsServerLoaded"):
        raise RuntimeError(
            "AdvancedMachines requires a SkyblueTech build exposing "
            "IsServerLoaded() in common/export/events.py"
        )
    if events.IsServerLoaded():
        _start_server()
        return True
    return False


def _check_client():
    # type: () -> bool
    events = ImportModule(ST_EXPORT_EVENTS)
    if events is None:
        _log("SkyblueTech not available, waiting for its loaded event")
        return False
    if not hasattr(events, "IsClientLoaded"):
        raise RuntimeError(
            "AdvancedMachines requires a SkyblueTech build exposing "
            "IsClientLoaded() in common/export/events.py"
        )
    if events.IsClientLoaded():
        _start_client()
        return True
    return False


def _on_server_loaded(_event=None):
    # type: (object) -> None
    """前置广播“服务端加载完成”：重新判版本并启动（前置可能晚于本附属初始化）。"""
    from advmachines_scripts.advmachines.common import version_check

    version_check.Recheck("server")
    if version_check.ServerVersionOK():
        try:
            _check_server()
        except Exception as error:
            _log("server start after SkyblueTech loaded failed: %r" % (error,))
    else:
        version_check.CheckAndWarn()


def _on_client_loaded(_event=None):
    # type: (object) -> None
    from advmachines_scripts.advmachines.common import version_check

    version_check.Recheck("client")
    if version_check.ClientVersionOK():
        try:
            _check_client()
        except Exception as error:
            _log("client start after SkyblueTech loaded failed: %r" % (error,))
    else:
        version_check.CheckAndWarn()


def _try_start_server(retries_left):
    # type: (int) -> None
    from advmachines_scripts.advmachines.common import version_check

    state = version_check.ServerVersionState()
    if state == "ok":
        try:
            if _check_server():
                return
            # 前置模块已可导入但业务未就绪：已订阅 Loaded 事件，等回调启动。
            return
        except Exception as error:
            # 例如本模组脚本环境尚未初始化完（InServerEnv 取不到线程标识）：
            # 有限次重试，不能静默卡死。
            _log("server check failed: %r" % (error,))
            if retries_left > 0 and _schedule(
                lambda: _try_start_server(retries_left - 1), RETRY_INTERVAL
            ):
                return
            version_check.CheckAndWarn()
            return
    if state == "low":
        version_check.CheckAndWarn()
        return
    # state == "unknown"：前置尚未加载/还不可导入。有限次重试，不要立刻常驻刷屏。
    if retries_left > 0 and _schedule(
        lambda: _try_start_server(retries_left - 1), RETRY_INTERVAL
    ):
        return
    version_check.CheckAndWarn()


def _try_start_client(retries_left):
    # type: (int) -> None
    from advmachines_scripts.advmachines.common import version_check

    state = version_check.ClientVersionState()
    if state == "ok":
        try:
            if _check_client():
                return
            return
        except Exception as error:
            _log("client check failed: %r" % (error,))
            if retries_left > 0 and _schedule(
                lambda: _try_start_client(retries_left - 1), RETRY_INTERVAL
            ):
                return
            version_check.CheckAndWarn()
            return
    if state == "low":
        version_check.CheckAndWarn()
        return
    if retries_left > 0 and _schedule(
        lambda: _try_start_client(retries_left - 1), RETRY_INTERVAL
    ):
        return
    version_check.CheckAndWarn()


def init_server():
    """订阅前置 Loaded 事件，然后尝试启动。

    版本不达标时不启动业务（前置接口不兼容，硬跑只会到处报错）；
    警报由 version_check 负责，但“前置还没加载出来”会先重试而不是永久判死。
    """
    global _server_listening
    if not _server_listening:
        try:
            SkyblueTechServerLoaded.Listen()(_on_server_loaded)
        except Exception as error:
            _log("cannot listen SkyblueTechServerLoaded: %r" % (error,))
        _server_listening = True
    _try_start_server(RETRY_LIMIT)


def init_client():
    global _client_listening
    if not _client_listening:
        try:
            SkyblueTechClientLoaded.Listen()(_on_client_loaded)
        except Exception as error:
            _log("cannot listen SkyblueTechClientLoaded: %r" % (error,))
        _client_listening = True
    _try_start_client(RETRY_LIMIT)
