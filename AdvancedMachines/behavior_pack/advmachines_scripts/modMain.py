# coding=utf-8
"""AdvancedMachines —— Mod 入口（ToolDelta 框架）。

本文件必须位于脚本包根目录（advmachines_scripts/modMain.py），否则手机端会失效。
TD 会替我们注册 ToolDeltaModServer / ToolDeltaModClient 两个系统，
业务模块通过事件总线接入，不再自己 RegisterSystem。
"""
from advmachines_scripts.tooldelta.mod_main import ToolDeltaMod, RegisterMod

from advmachines_scripts.advmachines.common.const import MOD_NAME, MOD_VERSION


@RegisterMod()
class AdvancedMachines(ToolDeltaMod):
    name = MOD_NAME
    version = tuple(int(x) for x in MOD_VERSION.split("."))

    def OnServerInited(self):
        from advmachines_scripts import entry

        entry.init_server()

    def OnClientInited(self):
        from advmachines_scripts import entry

        entry.init_client()
