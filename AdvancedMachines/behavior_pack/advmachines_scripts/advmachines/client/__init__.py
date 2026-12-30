# coding=utf-8
"""客户端初始化：注册附属命名空间，再挂上表现层模块。

客户端与服务端各持一份命名空间注册表，两边都注册才会在对应侧生效。
每个模块单独 try/except：某个界面注册失败时，后面的界面仍要能注册上
（界面注册必须早于 UI 初始化事件，一旦链断掉就是"整套界面都打不开"）。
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
        # 配方表：客户端也要建一份，MiniJEI 的索引是本地数据
        from advmachines_scripts.advmachines.common import machine_recipes

        machine_recipes.BuildAll()

    _safe("machine_recipes", _recipes)

    def _renderers():
        # MiniJEI 渲染器：决定配方归到哪台机器名下
        from advmachines_scripts.advmachines.client import renderers

        renderers.RegisterAll()

    _safe("renderers", _renderers)

    def _machine_ui():
        # 机器界面：必须早于 UI 初始化事件，注册表在那时被读取
        from advmachines_scripts.advmachines.client import machine_ui

        machine_ui.RegisterAll()

    _safe("machine_ui", _machine_ui)

    def _energy_cube_ui():
        # 能量立方：直接套用前置的 EnergyCubeUI，只把电量百分比的分母
        # 换成本档容量（前置写死 40 万，专精款会显示 2700%）
        from advmachines_scripts.advmachines.client import energy_cube_ui

        energy_cube_ui.Install()

    _safe("energy_cube_ui", _energy_cube_ui)

    def _capacitor_bank_ui():
        # 电容库三界面：控制器 / 电力输入口 / 电力输出口
        from advmachines_scripts.advmachines.client import capacitor_bank_ui

        capacitor_bank_ui.RegisterAll()

    _safe("capacitor_bank_ui", _capacitor_bank_ui)

    def _workstation():
        # 机件加工台的配方列表在客户端也是遍历同一份集合，
        # 不在这里注册的话界面右侧配方栏里看不到我们的机器。
        from advmachines_scripts.advmachines.common import workstation_recipes

        workstation_recipes.Register()

    _safe("workstation_recipes", _workstation)

    def _recipe_sync():
        # 第三方配方增量同步：客户端也要补，否则配方页看不到新配方。
        # 必须在 renderers 之后，新配方类要靠 EnsureAll 补渲染器。
        from advmachines_scripts.advmachines.common import recipe_sync

        recipe_sync.Install()

    _safe("recipe_sync", _recipe_sync)

    def _debug():
        from advmachines_scripts.advmachines.client import debug  # noqa: F401

    _safe("debug", _debug)

    log_info("client init done, namespace=%s", NAMESPACE)
