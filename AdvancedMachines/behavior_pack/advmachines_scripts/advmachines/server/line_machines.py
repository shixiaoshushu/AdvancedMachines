# coding=utf-8
"""三条升级产线的 5 台新机器。

它们不参与倍率体系，职责单一：把上游材料加工成升级组件。
最终这些组件在原版工作台里组装成升级机器。

槽位沿用合金炉（0-3 输入、4-5 输出、6 起升级槽），界面上也沿用合金炉的布局。

配方与储电容量统一放在 common/machine_recipes.py，客户端要用同一份数据
渲染 MiniJEI，所以这里只负责建类、注册。
"""
from advmachines_scripts.advmachines.common.log import log_info
from advmachines_scripts.advmachines.common.machine_recipes import (
    LINE_DEFS,
    GetCapacity,
    GetCollection,
)
from advmachines_scripts.advmachines.common.modules import RequireModule

ST_SERVER_EXPORT_MACHINERY = (
    "skybluetech_scripts.skybluetech.server.export.machinery"
)
ST_ALLOY_FURNACE = "skybluetech_scripts.skybluetech.server.machinery.alloy_furnace"

_inited = False
_registered = []


def RegisterAll():
    # type: () -> None
    global _inited
    if _inited:
        return
    _inited = True

    AlloyFurnace = RequireModule(ST_ALLOY_FURNACE).AlloyFurnace
    RegisterMachine = RequireModule(ST_SERVER_EXPORT_MACHINERY).RegisterMachine

    for machine_key, cn, _inputs, output_id, _power, _seconds in LINE_DEFS:
        block_id = "advmachines:line_%s" % machine_key
        attrs = {
            "block_name": block_id,
            "recipes": GetCollection(block_id),
            "store_rf_max": GetCapacity(block_id),
        }
        try:
            cls = type(
                str("Line" + machine_key.title().replace("_", "")),
                (AlloyFurnace,),
                attrs,
            )
            RegisterMachine(cls)
        except Exception as error:
            # 单台失败不能拖垮其余机器
            log_info("line machine register failed: %s: %r" % (block_id, error))
            continue
        _registered.append(cls)
        log_info("line machine registered: %s -> %s", block_id, output_id)

    log_info("line machines registered: %d", len(_registered))
