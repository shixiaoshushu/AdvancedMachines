# coding=utf-8
"""跨模组取模块的唯一入口。

为什么要这么绕：ModSDK 的 `ImportModule` 分服务端/客户端两个版本，
而两端 API 不能互相 import。这里做一次按侧选择，业务代码不再重复判断。

跨包禁止直接 `import skybluetech_scripts...`（会触发机审告警，且包可能未加载）。
"""
from advmachines_scripts.tooldelta.internal import InServerEnv


def ImportModule(module_name):
    # type: (str) -> object | None
    """取前置模组的模块；前置未加载时返回 None。"""
    if InServerEnv():
        import mod.server.extraServerApi as api
    else:
        import mod.client.extraClientApi as api
    return api.ImportModule(module_name)


def RequireModule(module_name):
    # type: (str) -> object
    """取前置模组的模块；取不到直接抛错（用于明确依赖的场景）。"""
    module = ImportModule(module_name)
    if module is None:
        raise RuntimeError("AdvancedMachines requires SkyblueTech: " + module_name)
    return module
