# coding=utf-8
"""5 台产线机器的「机件加工台」配方。

为什么不走原版工作台：蔚蓝科技所有机器都由机件加工台合成（九宫格 + 扳手/钳等级），
附属机器如果做成工作台配方会显得游离在体系之外，也会绕过前置的材料门槛。

做法：
    直接往前置的 `common.machinery_def.machinery_workstation.recipes` 这个
    RecipesCollection 里 add_recipe。前置的机件加工台服务端逻辑本身就遍历这个集合，
    客户端界面（recipes_grid / MiniJEI 配方页）也遍历同一个集合，所以两端都执行一次
    Register() 即可，不需要发事件同步。

注意：
    1. 必须在两端各注册一次。只注册服务端 → 界面里看不到配方；只注册客户端 → 放料不认。
    2. 不动 `electric_machinery_workstation` 的集合：那份是 import 时对
       workstation_recipes 的快照，且电动版会把 craft_times 换算成耗时+耗能，
       自动合成属于另一个平衡问题，这轮不碰。
    3. 有 9 个格子，空着的格子必须真空着（前置逻辑要求"未使用位置无物品"）。
"""
from advmachines_scripts.advmachines.common.log import log_info
from advmachines_scripts.advmachines.common.modules import RequireModule

ST_WORKSTATION_DEF = (
    "skybluetech_scripts.skybluetech.common.machinery_def.machinery_workstation"
)
ST_WORKSTATION_RECIPE = (
    "skybluetech_scripts.skybluetech.common.mini_jei.machinery.machinery_workstation"
)
ST_ID_ENUM = "skybluetech_scripts.skybluetech.common.define.id_enum"
ST_TAG_ENUM = "skybluetech_scripts.skybluetech.common.define.tag_enum"

# 格子内容写法：
#   ("tag", "PlateTag.STEEL")      -> 物品标签（任意钢板）
#   ("const", "MACHINERY_FRAME")   -> 前置 id_enum 里的常量，支持 "ControlCircuit.BASIC"
#   ("raw", "minecraft:piston")    -> 原版物品 id
#
# 难度梯度：进阶线用铁级工具、钢/铁件；高级线用殷钢级工具 + 换热器/激光探头；
# 专精线用殷钢工具 + 钛板/蔚蓝板 + 高级电路，加工次数从 8 递增到 32。
#
# 能量立方单独成组放在最前：它属于"能量设备"而不是加工产线，但同样走机件加工台
# （前置的能量立方就是这么合的）。中心槽放**上一级能量立方**：
#     junior（前置）-> 进阶 -> 高级 -> 专精
# 和升级机器一样是"拿旧机器改造"，而不是平白用机体框架另起一台。
CRAFTS = [
    {
        "out": "energy_cube_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("tag", "PlateTag.STEEL"),
            1: ("raw", "advmachines:capacitor_cell"),
            2: ("tag", "PlateTag.STEEL"),
            3: ("raw", "advmachines:energy_conduit"),
            4: ("const", "Machinery.ENERGY_CUBE_JUNIOR"),
            5: ("raw", "advmachines:energy_conduit"),
            6: ("tag", "PlateTag.STEEL"),
            7: ("const", "ControlCircuit.BASIC"),
            8: ("tag", "PlateTag.STEEL"),
        },
    },
    {
        "out": "energy_cube_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("tag", "PlateTag.INVAR"),
            1: ("raw", "advmachines:resonance_core"),
            2: ("tag", "PlateTag.INVAR"),
            3: ("raw", "advmachines:capacitor_cell"),
            4: ("raw", "advmachines:energy_cube_advanced"),
            5: ("raw", "advmachines:capacitor_cell"),
            6: ("raw", "advmachines:energy_conduit"),
            7: ("const", "ControlCircuit.ADVANCED"),
            8: ("raw", "advmachines:energy_conduit"),
        },
    },
    {
        "out": "energy_cube_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("tag", "PlateTag.TITANIUM"),
            1: ("raw", "advmachines:flux_stabilizer"),
            2: ("tag", "PlateTag.TITANIUM"),
            3: ("raw", "advmachines:resonance_core"),
            4: ("raw", "advmachines:energy_cube_elite"),
            5: ("raw", "advmachines:resonance_core"),
            6: ("raw", "advmachines:capacitor_cell"),
            7: ("const", "ControlCircuit.PROFESSIONAL"),
            8: ("raw", "advmachines:capacitor_cell"),
        },
    },
    # ---- 产线机器：把"该机器自己的核心件"从 1~2 个提到 3~4 个，
    #      顶掉同位置的普通板材。加价的同时强化"这台机器是干什么的"。
    {
        "out": "line_frame_presser",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("tag", "PlateTag.STEEL"),
            1: ("const", "ELECTRIC_MOTOR"),
            2: ("tag", "PlateTag.STEEL"),
            3: ("const", "ELECTRIC_MOTOR"),
            4: ("const", "MACHINERY_FRAME"),
            5: ("raw", "skybluetech:steel_block"),
            6: ("tag", "PlateTag.STEEL"),
            7: ("const", "ControlCircuit.BASIC"),
            8: ("tag", "PlateTag.STEEL"),
        },
    },
    {
        "out": "line_alloy_infuser",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("tag", "PlateTag.INVAR"),
            1: ("const", "HEAT_EXCHANGER"),
            2: ("const", "HEAT_EXCHANGER"),
            3: ("const", "HEAT_EXCHANGER"),
            4: ("const", "MACHINERY_FRAME"),
            5: ("const", "HEAT_EXCHANGER"),
            6: ("tag", "PlateTag.INVAR"),
            7: ("const", "ControlCircuit.ADVANCED"),
            8: ("tag", "PlateTag.INVAR"),
        },
    },
    {
        "out": "line_precision_etcher",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("tag", "PlateTag.INVAR"),
            1: ("const", "LASER_PROBE"),
            2: ("const", "LASER_PROBE"),
            3: ("tag", "PlateTag.GOLD"),
            4: ("const", "MACHINERY_FRAME"),
            5: ("tag", "PlateTag.GOLD"),
            6: ("const", "LASER_PROBE"),
            7: ("const", "ControlCircuit.ADVANCED"),
            8: ("tag", "PlateTag.INVAR"),
        },
    },
    {
        "out": "line_singularity_compressor",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("tag", "PlateTag.TITANIUM"),
            1: ("raw", "minecraft:netherite_ingot"),
            2: ("const", "AIR_COMPRESS_UNIT"),
            3: ("const", "AIR_COMPRESS_UNIT"),
            4: ("const", "MACHINERY_FRAME"),
            5: ("const", "AIR_COMPRESS_UNIT"),
            6: ("const", "AIR_COMPRESS_UNIT"),
            7: ("const", "ControlCircuit.PROFESSIONAL"),
            8: ("tag", "PlateTag.TITANIUM"),
        },
    },
    {
        "out": "line_quantum_assembler",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 32,
        "cells": {
            0: ("tag", "PlateTag.SKYBLUE"),
            1: ("const", "SKYBLUE_CORE"),
            2: ("const", "ELECTRIC_MOTOR"),
            3: ("const", "ELECTRIC_MOTOR"),
            4: ("const", "MACHINERY_FRAME"),
            5: ("const", "ELECTRIC_MOTOR"),
            6: ("const", "SKYBLUE_CORE"),
            7: ("const", "ControlCircuit.PROFESSIONAL"),
            8: ("tag", "PlateTag.SKYBLUE"),
        },
    },
    # ================================================================
    # 15 台升级机器的机件加工台配方
    # ================================================================
    # 中心槽（4）放上一级机器，其余 8 项材料围一圈。
    # 材料与原先的工作台配方完全一致，只是换了合成载体 ——
    # 蔚蓝科技所有机器都走机件加工台，附属机器也该在同一套体系里。
    {
        "out": "macerator_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:macerator"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "macerator_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:macerator_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "macerator_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:macerator_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    {
        "out": "alloy_furnace_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:alloy_furnace"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "alloy_furnace_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:alloy_furnace_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "alloy_furnace_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:alloy_furnace_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    {
        "out": "redstone_furnace_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:redstone_furnace"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "redstone_furnace_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:redstone_furnace_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "redstone_furnace_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:redstone_furnace_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    {
        "out": "magma_furnace_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:magma_furnace"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "magma_furnace_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:magma_furnace_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "magma_furnace_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:magma_furnace_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    {
        "out": "freezer_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:freezer"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "freezer_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:freezer_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "freezer_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:freezer_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    # ---- 补充机器（各只有一个「进阶」档）：沿用进阶线配方骨架，
    #      中心槽放对应前置基础机器，周围是强化机架 + 钢块 + 铜锭/能量核心。
    {
        "out": "fluid_condenser_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:fluid_condenser"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "compressor_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:compressor"),
            5: ("raw", "skybluetech:steel_ingot"),
            6: ("raw", "skybluetech:steel_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },
    {
        "out": "magma_centrifuge_advanced",
        "wrench": "IRON",
        "pincer": "IRON",
        "times": 8,
        "cells": {
            0: ("raw", "advmachines:upgrade_frame"),
            1: ("raw", "advmachines:upgrade_frame"),
            2: ("raw", "skybluetech:steel_block"),
            3: ("raw", "skybluetech:steel_block"),
            4: ("raw", "skybluetech:magma_centrifuge"),
            5: ("raw", "skybluetech:bronze_ingot"),
            6: ("raw", "skybluetech:bronze_ingot"),
            7: ("raw", "skybluetech:redstoneflux_core"),
            8: ("raw", "skybluetech:redstoneflux_core"),
        },
    },

    {
        "out": "fluid_condenser_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:fluid_condenser_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "fluid_condenser_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:fluid_condenser_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    {
        "out": "compressor_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:compressor_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "compressor_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:compressor_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
    {
        "out": "magma_centrifuge_elite",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 16,
        "cells": {
            0: ("raw", "advmachines:upgrade_core_elite"),
            1: ("raw", "advmachines:upgrade_core_elite"),
            2: ("raw", "skybluetech:titanium_ingot"),
            3: ("raw", "skybluetech:titanium_ingot"),
            4: ("raw", "advmachines:magma_centrifuge_advanced"),
            5: ("raw", "skybluetech:heat_exchanger"),
            6: ("raw", "skybluetech:heat_exchanger"),
            7: ("raw", "advmachines:upgrade_frame_infused"),
            8: ("raw", "advmachines:upgrade_frame_infused"),
        },
    },
    {
        "out": "magma_centrifuge_specialized",
        "wrench": "INVAR",
        "pincer": "INVAR",
        "times": 24,
        "cells": {
            0: ("raw", "advmachines:upgrade_module"),
            1: ("raw", "advmachines:upgrade_module"),
            2: ("raw", "skybluetech:light_skyblue_ingot"),
            3: ("raw", "skybluetech:light_skyblue_ingot"),
            4: ("raw", "advmachines:magma_centrifuge_elite"),
            5: ("raw", "advmachines:upgrade_core_singularity"),
            6: ("raw", "advmachines:upgrade_core_singularity"),
            7: ("raw", "skybluetech:ultraheatinum_ingot"),
            8: ("raw", "skybluetech:ultraheatinum_ingot"),
        },
    },
]

_LEVEL_NAMES = ("IRON", "INVAR")
_inited = False


def _resolve(spec, id_enum, tag_enum, Input):
    # type: (tuple, object, object, object) -> object
    kind, name = spec
    if kind == "tag":
        obj = tag_enum
        for part in name.split("."):
            obj = getattr(obj, part)
        return Input(obj, is_tag=True)
    if kind == "const":
        obj = id_enum
        for part in name.split("."):
            obj = getattr(obj, part)
        return Input(obj)
    if kind == "raw":
        return Input(name)
    raise ValueError("unknown ingredient kind: " + str(kind))


def _level(MRecipe, name):
    # type: (object, str) -> int
    if name not in _LEVEL_NAMES:
        raise ValueError("unknown tool level: " + name)
    return getattr(MRecipe, "LEVEL_" + name)


def Register():
    # type: () -> None
    """两端各调用一次；重复调用无副作用。"""
    global _inited
    if _inited:
        return
    _inited = True

    defn = RequireModule(ST_WORKSTATION_DEF)
    recipe_module = RequireModule(ST_WORKSTATION_RECIPE)
    id_enum = RequireModule(ST_ID_ENUM)
    tag_enum = RequireModule(ST_TAG_ENUM)

    collection = defn.recipes
    MRecipe = recipe_module.MachineryWorkstationRecipe
    Input = recipe_module.Input

    existing = set()
    for recipe in collection:
        existing.add(getattr(recipe, "output_item_id", None))

    added = 0
    for craft in CRAFTS:
        output_id = "advmachines:%s" % craft["out"]
        if output_id in existing:
            continue
        cells = {}
        for slot, spec in craft["cells"].items():
            cells[slot] = _resolve(spec, id_enum, tag_enum, Input)
        collection.add_recipe(
            MRecipe(
                cells,
                output_id,
                _level(MRecipe, craft["wrench"]),
                _level(MRecipe, craft["pincer"]),
                craft["times"],
            )
        )
        added += 1

    log_info("workstation recipes registered: %d (total %d)", added, len(collection))
