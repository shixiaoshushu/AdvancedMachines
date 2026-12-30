# coding=utf-8
"""给升级机器的配方类挂上独立的 MiniJEI 渲染器。

MiniJEI 的"用途 / 来源"是按渲染器的 ``recipe_icon_id`` 分组的
（见前置 client/ui/recipe_checker/action.py）。配方子类默认继承父类的
渲染器，图标仍是基础机器，于是所有升级配方都会挤进基础机器那一栏，
点进去就"跳到别的机器"。

这里给每个配方子类派生出自己的渲染器：只换图标与本栏标题，
渲染模板（render_ui_def_name）沿用父类，所以配方页的样子和基础机器一致。
"""
from advmachines_scripts.advmachines.common.log import log_info
from advmachines_scripts.advmachines.common.machine_recipes import (
    AllBlockIds,
    BuildAll,
    DisplayName,
    GetRecipeClasses,
)

_registered = []
_bound = set()  # 已经挂过渲染器的配方类


def _bind(block_id, recipe_cls):
    # type: (str, type) -> None
    """给一个配方类挂独立渲染器；已挂过则跳过。"""
    if recipe_cls is None or recipe_cls in _bound:
        return
    title = DisplayName(block_id)
    base_renderer = recipe_cls.GetRenderer()
    if base_renderer is None:
        # 没有渲染器的配方进不了配方页，跳过但不影响机器本身
        return
    renderer = type(
        str("Adv%sRenderer" % recipe_cls.__name__),
        (base_renderer,),
        {
            "recipe_icon_id": block_id,
            "minijei_title": title,
        },
    )
    recipe_cls.SetRenderer(renderer)
    _bound.add(recipe_cls)
    _registered.append(renderer)
    log_info("minijei renderer: %s -> %s", block_id, title)


def EnsureAll(entries):
    # type: (list) -> None
    """为增量同步进来的配方类补渲染器。

    第三方附属的配方用同一个 `AlloyFurnaceRecipe` 类，命中的是我们已经建好的
    子类（`_bound` 里已有），这里会直接跳过；只有真正的新类才会新建渲染器。
    """
    for entry in entries:
        block_id, _attr, recipe_cls = entry
        _bind(block_id, recipe_cls)


def RegisterAll():
    # type: () -> None
    """必须在客户端初始化阶段调用（渲染器是客户端概念）。"""
    if _registered:
        return
    BuildAll()

    for block_id in AllBlockIds():
        for recipe_cls in GetRecipeClasses(block_id).values():
            _bind(block_id, recipe_cls)

    log_info("minijei renderers registered: %d", len(_registered))
