# coding=utf-8
"""服务端初始化：注册附属命名空间，再挂上各功能模块。

注册命名空间的作用：让蔚蓝科技的 MiniJEI 把 `advmachines:` 前缀的物品
当成自家内容、并作为独立分类出现在配方页分类下拉框中。

每个模块单独 try/except：曾经电容库的 RegisterAll 在取前置基类时抛了一个
AttributeError，连带后面的机件加工台配方注册和 !am 调试指令全都没执行 ——
一个模块的错误不该拖垮其它模块。失败会打日志，不会静默吞掉。
"""
from advmachines_scripts.advmachines.common.const import (
    ADDON_DISPLAY_NAME,
    NAMESPACE,
    ST_EXPORT_ADDON_REGISTRY,
)
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.advmachines.common.modules import RequireModule

_inited = False


def _safe(label, func):
    # type: (str, object) -> None
    try:
        func()
    except Exception as error:
        log_error("module init failed: %s: %r", label, error)


def Init():
    global _inited
    if _inited:
        return
    _inited = True

    registry = RequireModule(ST_EXPORT_ADDON_REGISTRY)
    registry.RegisterAddonNamespace(NAMESPACE, ADDON_DISPLAY_NAME)

    def _recipes():
        # 配方表与储电容量：两端共用同一份构造逻辑
        from advmachines_scripts.advmachines.common import machine_recipes

        machine_recipes.BuildAll()

    _safe("machine_recipes", _recipes)

    def _machines():
        # 升级机器：继承前置机器类，把配方按倍率放大后注册
        from advmachines_scripts.advmachines.server import machines

        machines.RegisterAll()

    _safe("machines", _machines)

    def _line_machines():
        from advmachines_scripts.advmachines.server import line_machines

        line_machines.RegisterAll()

    _safe("line_machines", _line_machines)

    def _energy_cubes():
        # 能量立方：不是加工机器，没有配方表，只需要注册机器类
        from advmachines_scripts.advmachines.server import energy_cubes

        energy_cubes.RegisterAll()

    _safe("energy_cubes", _energy_cubes)

    def _capacitor_banks():
        # 电容库：自由连通多方块结构（框架储电 + 控制器聚合 + 电力接口）
        from advmachines_scripts.advmachines.server import capacitor_banks

        capacitor_banks.RegisterAll()

    _safe("capacitor_banks", _capacitor_banks)

    def _capacitor_connections():
        # 电容库外壳的六向连接状态（无缝纹理的服务端半边）
        from advmachines_scripts.advmachines.server import (  # noqa: F401
            capacitor_bank_connections,
        )

    _safe("capacitor_bank_connections", _capacitor_connections)

    def _radium_energy():
        # 电容库输入/输出口接入 Radium 能量能力层（Radium 不在时自动跳过）
        from advmachines_scripts.advmachines.server import radium_energy

        radium_energy.Init()

    _safe("radium_energy", _radium_energy)

    def _workstation():
        # 产线机器的机件加工台配方（两端各注册一次，这里是服务端那份）
        from advmachines_scripts.advmachines.common import workstation_recipes

        workstation_recipes.Register()

    _safe("workstation_recipes", _workstation)

    def _recipe_sync():
        # 第三方附属的配方是"它们初始化时"才追加进前置集合的，顺序不确定，
        # 所以启动后按几个时间点做增量补入（幂等）
        from advmachines_scripts.advmachines.common import recipe_sync

        recipe_sync.Install()

    _safe("recipe_sync", _recipe_sync)

    def _debug():
        # 功能模块：import 即挂上事件监听
        from advmachines_scripts.advmachines.server import debug  # noqa: F401

    _safe("debug", _debug)

    log_info("server init done, namespace=%s", NAMESPACE)
