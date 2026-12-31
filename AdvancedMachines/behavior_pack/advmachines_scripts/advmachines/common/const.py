# coding=utf-8
"""AdvancedMachines 全部常量。

改 Mod 名称 / 命名空间时只改这里（以及 manifest.json、目录名），
不要在业务代码里散写字符串。
"""

# ----------------------------------------------------------------- Mod 自身
# Mod 名称：@Mod.Binding 的 name，也是 TD 系统命名空间
MOD_NAME = "AdvancedMachines"

# Mod 版本：与 manifest.json 的两处 version 保持一致
MOD_VERSION = "0.0.4"

# 内容命名空间，自定义方块 / 物品的 identifier 前缀，如 advmachines:crusher
NAMESPACE = "advmachines"

# 在蔚蓝科技 MiniJEI 分类下拉框中显示的名字
ADDON_DISPLAY_NAME = "高级机器"

# 脚本包（行为包内 python 根目录）
SCRIPT_PACKAGE = "advmachines_scripts"

# 日志前缀，方便在“脚本测试日志”窗口里筛选
LOG_PREFIX = "[AdvancedMachines]"

# 调试开关：关闭后 DEBUG 日志与 !am 聊天指令不再生效
DEBUG = True

# --------------------------------------------------------- 前置模组：蔚蓝科技
# 蔚蓝科技的 Mod 名（其 modMain 中 @Mod.Binding 的 name，也是 TD 的 ModName）
SKYBLUETECH_MOD_NAME = "SkyblueTech"

# 蔚蓝科技 TD 系统名：TD 内部固定拼作 ModName + ".TDServer" / ".TDClient"
SKYBLUETECH_SERVER_SYSTEM = SKYBLUETECH_MOD_NAME + ".TDServer"
SKYBLUETECH_CLIENT_SYSTEM = SKYBLUETECH_MOD_NAME + ".TDClient"

# 蔚蓝科技对外导出的模块路径（跨包只能用 ImportModule 取，禁止直接 import）
ST_EXPORT_EVENTS = "skybluetech_scripts.skybluetech.common.export.events"
ST_EXPORT_ADDON_REGISTRY = "skybluetech_scripts.skybluetech.common.export.addon_registry"
ST_EXPORT_MACHINERY = "skybluetech_scripts.skybluetech.common.export.machinery"
ST_EXPORT_RECIPES = "skybluetech_scripts.skybluetech.common.export.recipes"
ST_EXPORT_FLUIDS = "skybluetech_scripts.skybluetech.common.export.fluids"
