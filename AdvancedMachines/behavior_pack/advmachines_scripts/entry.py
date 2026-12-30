# coding=utf-8
"""按“前置是否已加载”决定何时启动本附属。

顺序问题：附属与前置的加载顺序不确定。前置先加载时直接跑；本附属先加载时，
等前置广播 Loaded 事件再跑。两种情况都不能重复初始化。

注意：能 ImportModule 到前置模块 ≠ 前置业务已就绪（配方集合是加载末尾才建的），
所以必须看 IsServerLoaded() / IsClientLoaded()，不能只看模块是否存在。
"""
from advmachines_scripts.advmachines.common.const import ST_EXPORT_EVENTS, LOG_PREFIX
from advmachines_scripts.advmachines.common.loaded_events import (
    SkyblueTechServerLoaded,
    SkyblueTechClientLoaded,
)
from advmachines_scripts.advmachines.common.modules import ImportModule

_server_started = False
_client_started = False
_server_listening = False
_client_listening = False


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
    # type: () -> None
    events = ImportModule(ST_EXPORT_EVENTS)
    if events is None:
        print(LOG_PREFIX + " SkyblueTech not available, waiting for its loaded event")
        return
    if not hasattr(events, "IsServerLoaded"):
        raise RuntimeError(
            "AdvancedMachines requires a SkyblueTech build exposing "
            "IsServerLoaded() in common/export/events.py"
        )
    if events.IsServerLoaded():
        _start_server()


def _check_client():
    # type: () -> None
    events = ImportModule(ST_EXPORT_EVENTS)
    if events is None:
        print(LOG_PREFIX + " SkyblueTech not available, waiting for its loaded event")
        return
    if not hasattr(events, "IsClientLoaded"):
        raise RuntimeError(
            "AdvancedMachines requires a SkyblueTech build exposing "
            "IsClientLoaded() in common/export/events.py"
        )
    if events.IsClientLoaded():
        _start_client()


def init_server():
    """先做版本检查，再订阅 Loaded 事件、查一次标志。

    版本不达标时不订阅也不初始化：前置接口不兼容，硬跑只会到处报错；
    警报由 version_check 自己持续播报。
    """
    global _server_listening
    from advmachines_scripts.advmachines.common import version_check

    if not version_check.CheckAndWarn():
        return
    if not _server_listening:
        SkyblueTechServerLoaded.Listen()(_start_server)
        _server_listening = True
    _check_server()


def init_client():
    global _client_listening
    from advmachines_scripts.advmachines.common import version_check

    if not version_check.ClientVersionOK():
        return
    if not _client_listening:
        SkyblueTechClientLoaded.Listen()(_start_client)
        _client_listening = True
    _check_client()
