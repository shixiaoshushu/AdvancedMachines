# coding=utf-8
"""升级机器的界面：外观完全沿用前置，只换两处数据源。

前置的界面是"按机器类型一份"的（MaceratorUI 服务所有磨粉机），里面的
电量条按基础容量换算、查看配方按钮绑在基础机器的配方集合上。升级机器
直接沿用就会出两个问题：
    * 电量条比例不对（容量是基础的 16~32 倍，条会一直显示接近满电）；
    * 点"配方"看到的是基础机器的表，也就是"跳到别的机器"。

做法：继承前置界面类，OnCreate / OnTicking 里按当前方块 id 取本机器的
配方集合与储电上限。资源包里的 AdvMachines*UI.json 是前置界面定义的副本，
控件树完全一致，所以外观没有区别。
"""
from advmachines_scripts.tooldelta.ui import RegistToolDeltaScreen
from advmachines_scripts.tooldelta.utils.nbt import GetValueWithDefault as GetValue

from advmachines_scripts.advmachines.client import engine
from advmachines_scripts.advmachines.common import machine_slots
from advmachines_scripts.advmachines.common.machine_recipes import (
    GetCapacity,
    GetCollection,
)
from advmachines_scripts.advmachines.common.modules import RequireModule
from advmachines_scripts.advmachines.common.tiers import TIER_MULTIPLIER

ST_CLIENT_UI = "skybluetech_scripts.skybluetech.client.ui.machinery."
ST_ST_UI_UTILS = ST_CLIENT_UI + "utils"
ST_DEFINE_EX = ST_CLIENT_UI + "define_ex"
ST_RECIPE_CHECKER = "skybluetech_scripts.skybluetech.client.ui.recipe_checker"
ST_BASIC_DEF = "skybluetech_scripts.skybluetech.common.machinery_def.basic"
ST_DEF = "skybluetech_scripts.skybluetech.common.machinery_def."

_env = {}


def _env_get():
    """延迟取前置模块：本模块在客户端初始化完成之后才会被 import。"""
    if not _env:
        basic = RequireModule(ST_BASIC_DEF)
        _env["utils"] = RequireModule(ST_ST_UI_UTILS)
        _env["main_path"] = RequireModule(ST_DEFINE_EX).MAIN_PATH
        _env["bind_btn"] = RequireModule(ST_RECIPE_CHECKER).AsRecipeCheckerBtn
        _env["k_store_rf"] = basic.K_STORE_RF
        _env["k_progress"] = basic.K_PROGRESS
        _env["k_mode"] = RequireModule(ST_DEF + "freezer").K_MODE
        _env["fluid_max"] = {
            "magma_furnace": float(
                RequireModule(ST_DEF + "magma_furnace").MAX_FLUID_VOLUME
            ),
            "freezer": float(RequireModule(ST_DEF + "freezer").MAX_FLUID_VOLUME),
            "fluid_condenser": float(
                RequireModule(ST_DEF + "fluid_condenser").MAX_FLUID_VOLUME
            ),
        }
        _env["magma_centrifuge_volumes"] = dict(
            RequireModule(ST_DEF + "magma_centrifuge").FLUID_SLOT_MAX_VOLUMES
        )
    return _env


def _block_pos(ui):
    # type: (object) -> tuple
    """界面所在方块的坐标。ui.pos 形如 (维度, x, y, z)。"""
    pos = getattr(ui, "pos", None)
    if not pos:
        return ()
    return tuple(pos[1:])


def _current_block_id(ui):
    # type: (object) -> str
    """当前界面所在方块的 identifier；取不到退回空串。"""
    return engine.BlockId(_block_pos(ui))


def _read_exdata(ui):
    # type: (object) -> object
    """读方块实体里的 exData；方块未加载/组件不可用时返回 None。"""
    return engine.ReadExData(_block_pos(ui))


# 流体槽上限随档位倍率放大的机器（与服务端 machines._fluid_slot_volumes 一致）：
#   freezer         —— 输入容量 ×档位倍率（1000 / 2000 / 3000 / 4000）
#   fluid_condenser —— 输入容量 ×档位倍率（进阶 2x / 高级 3x / 专精 4x）
#   magma_centrifuge—— 全部 7 个流体槽（1 进 6 出）×档位倍率
#   magma_furnace   —— 仅出口容量固定翻倍（前置本体已放大过，不随档位变）
FLUID_OUTPUT_SCALE = {
    "magma_furnace": 2.0,
}


def _prepare_ui(ui):
    """在 base.OnCreate 之前先把方块 id、容量、流体上限记下来。"""
    env = _env_get()
    ui._adv_block_id = _current_block_id(ui)
    ui._adv_capacity = GetCapacity(ui._adv_block_id) or 1
    from advmachines_scripts.advmachines.common.machine_recipes import TierOf

    machine_key, tier = TierOf(ui._adv_block_id)
    if not machine_key:
        machine_key = _machine_key_of(ui._adv_block_id)
    mult = float(TIER_MULTIPLIER.get(tier, 1)) if tier else 1.0
    if machine_key in ("fluid_condenser", "magma_centrifuge", "freezer"):
        fluid_scale = mult
    else:
        fluid_scale = FLUID_OUTPUT_SCALE.get(machine_key, 1.0)
    ui._adv_max_fluid = env["fluid_max"].get(machine_key, 0) * fluid_scale
    if machine_key == "magma_centrifuge":
        ui._adv_centrifuge_volumes = dict(
            (slot, float(vol) * mult)
            for slot, vol in env["magma_centrifuge_volumes"].items()
        )
    else:
        ui._adv_centrifuge_volumes = {}


def _machine_key_of(block_id):
    # type: (str) -> str
    from advmachines_scripts.advmachines.common.machine_recipes import TierOf

    machine_key, _tier = TierOf(block_id)
    if machine_key:
        return machine_key
    if block_id.startswith("advmachines:line_"):
        return "alloy_furnace"
    return ""


def _bind_recipe_button(ui):
    """把"查看配方"按钮改绑到本机器的配方集合。"""
    env = _env_get()
    collection = GetCollection(ui._adv_block_id)
    if collection is None:
        return
    try:
        button = ui.GetElement(env["main_path"] / "recipe_check_btn").asButton()
    except Exception:
        return
    env["bind_btn"](button, collection)


# ------------------------------------------------------------ 各机器的刷新
def _tick_macerator(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0.0)
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateProgress(self.progress, progress)


def _tick_alloy(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0)
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateFlame(
        self.flame, float(store_rf) / max(1, self._adv_capacity)
    )
    env["utils"].UpdateProgress(self.progress, progress)


def _tick_redstone(self):
    # 红石炉界面没有配方按钮，只刷电量与火焰
    _tick_alloy(self)


def _tick_magma(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    FluidSlotClient = RequireModule(ST_BASIC_DEF).FluidSlotClient
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0)
    fluid = FluidSlotClient(data)
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateProgress(self.progress, progress)
    self.fluid_displayer.update(fluid.fluid_id, fluid.volume, self._adv_max_fluid)


def _tick_freezer(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    FluidSlotClient = RequireModule(ST_BASIC_DEF).FluidSlotClient
    freezer_ui = RequireModule(ST_CLIENT_UI + "freezer")
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0.0)
    self.freezer_mode = GetValue(data, env["k_mode"], 0)
    fluid = FluidSlotClient(data)
    self.fluid_displayer.update(fluid.fluid_id, fluid.volume, self._adv_max_fluid)
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateProgress(self.progress, progress)
    if self.freezer_mode != self.shown_mode:
        self.shown_mode = self.freezer_mode
        for mode, btn in enumerate(self.mode_btns):
            btn["default"].asImage().SetSprite(
                freezer_ui.MODE_SELECTED_TEXTURE
                if mode == self.freezer_mode
                else freezer_ui.MODE_NORMAL_TEXTURE
            )


def _tick_fluid_condenser(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    FluidSlotClient = RequireModule(ST_BASIC_DEF).FluidSlotClient
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0.0)
    fluid = FluidSlotClient(data)
    self.fluid_displayer.update(fluid.fluid_id, fluid.volume, self._adv_max_fluid)
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateProgress(self.progress, progress)


def _tick_compressor(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0)
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateProgress(self.progress, progress)


def _tick_magma_centrifuge(self):
    env = _env_get()
    data = _read_exdata(self)
    if data is None:
        return
    FluidSlotClient = RequireModule(ST_BASIC_DEF).FluidSlotClient
    store_rf = GetValue(data, env["k_store_rf"], 0)
    progress = GetValue(data, env["k_progress"], 0)
    volumes = self._adv_centrifuge_volumes
    env["utils"].UpdatePowerBar(self.power_bar, store_rf, self._adv_capacity)
    env["utils"].UpdateProgress(self.progress, progress)
    left = FluidSlotClient(data, 0)
    self.left_fluid_displayer.update(
        left.fluid_id, left.volume, volumes.get(0, 4000.0)
    )
    for i in range(6):
        fluid = FluidSlotClient(data, i + 1)
        self.right_fluid_displayers[i].update(
            fluid.fluid_id,
            fluid.volume,
            volumes.get(i + 1, 1000.0),
        )


# 界面名（与资源包 ui/AdvMachines*UI_<tier>.json 的 namespace 一致）
# (界面名基, 前置界面模块, 前置界面类, 是否绑配方按钮, 每 tick 刷新)
# 三档输出槽数不同，所以每档一份界面定义、一个界面类。
UI_SPECS = (
    ("AdvMachinesMaceratorUI", "macerator", "MaceratorUI", True, _tick_macerator),
    (
        "AdvMachinesAlloyFurnaceUI",
        "alloy_furnace",
        "AlloyFurnaceUI",
        True,
        _tick_alloy,
    ),
    (
        "AdvMachinesRedstoneFurnaceUI",
        "redstone_furnace",
        "RedstoneFurnaceUI",
        False,
        _tick_redstone,
    ),
    (
        "AdvMachinesMagmaFurnaceUI",
        "magma_furnace",
        "MagmaFurnaceUI",
        True,
        _tick_magma,
    ),
    ("AdvMachinesFreezerUI", "freezer", "FreezerUI", True, _tick_freezer),
    # 三台补充机器：各只有「进阶」一档
    (
        "AdvMachinesFluidCondenserUI",
        "fluid_condenser",
        "FluidCondenserUI",
        True,
        _tick_fluid_condenser,
    ),
    (
        "AdvMachinesCompressorUI",
        "compressor",
        "CompressorUI",
        True,
        _tick_compressor,
    ),
    (
        "AdvMachinesMagmaCentrifugeUI",
        "magma_centrifuge",
        "MagmaCentrifugeUI",
        True,
        _tick_magma_centrifuge,
    ),
)

# 产线机器（advmachines:line_*，5 台）没有档位，方块 screen_name 是
# `AdvMachinesAlloyFurnaceUI.main`，槽位布局与基础合金炉完全相同
# （0-3 输入 / 4-5 输出 / 6-9 升级），所以沿用基础合金炉界面即可。
# 之前这里只按 UI_SPECS × 档位注册了带 `_<tier>` 后缀的界面，基础名根本没注册，
# 导致产线机器界面打不开 —— 这是"悬空引用"，不是可选优化。
LINE_UI_BASE = "AdvMachinesAlloyFurnaceUI"
LINE_UI_SPEC = ("alloy_furnace", "AlloyFurnaceUI", True, _tick_alloy)

_registered = []


def _register_ui_class(full_name, base_cls, bind_recipe, tick_func):
    # type: (str, type, bool, object) -> type
    def _on_create(self, _base=base_cls, _bind=bind_recipe):
        _prepare_ui(self)
        _base.OnCreate(self)
        if _bind:
            _bind_recipe_button(self)

    def _on_ticking(self, _tick=tick_func):
        _tick(self)

    ui_cls = type(
        str(full_name),
        (base_cls,),
        {"OnCreate": _on_create, "OnTicking": _on_ticking},
    )
    RegistToolDeltaScreen(full_name + ".main", is_proxy=True)(ui_cls)
    _registered.append(ui_cls)
    return ui_cls


def RegisterAll():
    # type: () -> None
    """注册全部界面类；必须在客户端 UI 初始化事件之前完成。"""
    if _registered:
        return
    _env_get()

    for ui_name, machine_key, base_name, bind_recipe, tick_func in UI_SPECS:
        base_cls = getattr(RequireModule(ST_CLIENT_UI + machine_key), base_name)
        for tier in machine_slots.TiersFor(machine_key):
            _register_ui_class(
                "%s_%s" % (ui_name, tier), base_cls, bind_recipe, tick_func
            )

    line_key, line_base_name, line_bind, line_tick = LINE_UI_SPEC
    line_base = getattr(RequireModule(ST_CLIENT_UI + line_key), line_base_name)
    _register_ui_class(LINE_UI_BASE, line_base, line_bind, line_tick)
