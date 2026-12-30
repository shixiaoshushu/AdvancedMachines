# coding=utf-8
"""第三方附属配方的增量同步。

问题
----
前置的配方集合是**全局共享对象**，其他附属可以直接往里追加：

    ImportModule("...machinery_def.alloy_furnace").recipes.add_recipe(...)

「更多电力」就是这么做的（`common/dependencies/alloy_furnace_recipes.py`
在模块导入时执行）。两个附属谁先初始化不确定：如果它比我们晚，
我们的 `BuildAll()` 深拷贝时那条配方还不存在，升级机器就永远缺这一条。

做法
----
启动后按 2s / 5s / 10s / 20s / 40s / 90s 各跑一次差集补入：

    machine_recipes.SyncExternal()   # 按 Marshal 签名找"没见过的"配方

只处理新增的，幂等；服务端与客户端各跑一份（各自进程内的集合）。
`!am resync` 可以手动触发，排查时不用重启。

注意：本模块不 import 客户端模块。服务端 import 客户端包会连带加载
`tooldelta.ui`（客户端 API），在服务端直接抛异常。客户端专用的渲染器补注册
放在按端判断的分支里。
"""
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.tooldelta.internal import inServerEnv

_DELAYS = (2.0, 5.0, 10.0, 20.0, 40.0, 90.0, 180.0)
_installed = False


def Sync(reason="manual"):
    # type: (str) -> int
    """跑一次差集同步，返回新增配方条数。"""
    from advmachines_scripts.advmachines.common import machine_recipes

    try:
        added = machine_recipes.SyncExternal()
    except Exception as error:
        log_error("third-party recipe sync failed: %r", error)
        return 0
    if not added:
        return 0

    log_info("third-party recipes synced: %d (%s)", len(added), reason)

    # 客户端才有渲染器；服务端不碰客户端包
    if not inServerEnv():
        try:
            from advmachines_scripts.advmachines.client import renderers

            renderers.EnsureAll(added)
        except Exception as error:
            log_error("bind renderer for synced recipes failed: %r", error)
    return len(added)


def Install():
    # type: () -> None
    """两端各调用一次：安排若干个时间点的重试。"""
    global _installed
    if _installed:
        return
    _installed = True

    from advmachines_scripts.tooldelta.utils.timer import ExecLater

    for delay in _DELAYS:
        try:
            ExecLater(delay, Sync, "delay %.0fs" % delay)
        except Exception as error:
            # 定时器不可用（极早期）就直接跑一次，宁可少几次重试
            log_error("schedule recipe sync failed: %r", error)
            Sync("fallback")
            return
    log_info("third-party recipe sync scheduled at %r", _DELAYS)
