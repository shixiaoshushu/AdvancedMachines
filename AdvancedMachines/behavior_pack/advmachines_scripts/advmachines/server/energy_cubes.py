# coding=utf-8
"""三档能量立方的服务端注册。

做法：继承前置的 EnergyCubeJunior，只换四个数——
    block_name / bound_ui / store_rf_max / 输入输出功率上限。

为什么必须覆盖 AddPower / TakeoutPower / on_ticking：
    前置这几个方法把 MAX_INPUT_POWER(400)、MAX_OUTPUT_POWER(400) 当模块常量
    直接用了，不读实例属性。只改 store_rf_max 的结果是"桶变大了但管子还是细的"：
    装满 1080 万要 7.5 小时，毫无意义。

六面 I/O 模式、界面开关、邻居存取点的同步逻辑全部沿用前置，不重写。
"""
from advmachines_scripts.advmachines.common.energy_cube_def import (
    MAX_POWER,
    TIERS,
    UI_KEY,
    BlockId,
)
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.advmachines.common.modules import RequireModule

ST_SERVER_MACHINERY = "skybluetech_scripts.skybluetech.server.machinery."
ST_SERVER_BASIC = "skybluetech_scripts.skybluetech.server.machinery.basic"
ST_SERVER_EXPORT_MACHINERY = (
    "skybluetech_scripts.skybluetech.server.export.machinery"
)
ST_DEF_ENERGY_CUBE = (
    "skybluetech_scripts.skybluetech.common.machinery_def.energy_cube"
)

# 前置的 BasePowerProvider：AddPower/TakeoutPower/GetEnergyTransferLimits 的
# 正确实现在这里，直接调它的静态方法绕开 EnergyCubeJunior 里的常量版本。
_BasePowerProvider = None
_K_INPUT_POWER = "st:input_power"
_K_OUTPUT_POWER = "st:output_power"
# 新版前置的全局慢速 tick（每 5 刻派发一次）：旧版本没有这个模块，取不到时按空处理。
_slow_ticking = None
ST_SERVER_SLOW_TICKING = (
    "skybluetech_scripts.skybluetech.server.machinery.core.slow_ticking"
)

_registered = []
_inited = False


def _add_power(self, rf):
    # type: (object, int) -> tuple[bool, int]
    if not self.enable_input:
        return False, rf
    # 新版前置把能量立方改成全局慢速 tick（每 5 刻一次派发）：在途的 5 刻还没结算时，
    # 如果收电会让"待结算的送出"或容量判断失真，先结清再入账（与前置 AddPower 对齐）。
    if _slow_ticking is not None:
        try:
            pending = _slow_ticking.pending_ticks(self.handler)
            if pending and (self.store_rf < self.max_output_power * pending
                            or self.store_rf + rf > self.store_rf_max):
                self.handler.FlushSlowTicks()
        except Exception:
            pass
    # 每 5 tick 线缆取走一次能量，单次上限是功率的 5 倍
    in_rf = min(self.max_input_power * 5, rf)
    overflow = rf - in_rf
    ok, overflow_2 = _BasePowerProvider.AddPower(self, in_rf)
    self._input_sum += in_rf - overflow_2
    return ok, overflow + overflow_2


def _takeout_power(self, rf):
    # type: (object, int) -> int
    if not self.enable_output:
        return 0
    takeout = min(rf, self.max_output_power * 5)
    self._last_rf_provided = _BasePowerProvider.TakeoutPower(self, takeout)
    return self._last_rf_provided


def _get_energy_transfer_limits(self, period_ticks):
    # type: (object, int) -> tuple[int, int]
    incoming, outgoing = _BasePowerProvider.GetEnergyTransferLimits(
        self, period_ticks
    )
    return (
        min(incoming, self.max_input_power * period_ticks),
        min(outgoing, self.max_output_power * period_ticks),
    )


def _transfer_and_sample(self, elapsed_ticks):
    """推进 elapsed_ticks 刻的输出转移与功率采样（输出上限读实例属性）。"""
    if self.enable_output and self.store_rf > 0 and self._power_output_faces:
        output_rf = min(int(self.store_rf), self.max_output_power * elapsed_ticks)
        remaining = self._output_nearby(output_rf)[1]
        transferred = output_rf - remaining
        if transferred > 0:
            self.store_rf -= transferred
            self._output_sum += transferred

    self._power_sample_ticks += elapsed_ticks
    if self._power_sample_ticks < 20:
        return
    self.bdata[_K_INPUT_POWER] = self._input_sum * 1.0 / self._power_sample_ticks
    self.bdata[_K_OUTPUT_POWER] = self._output_sum * 1.0 / self._power_sample_ticks
    self._input_sum = 0
    self._output_sum = 0
    self._power_sample_ticks = 0
    self.CallSync()


def _on_ticking(self, elapsed_ticks=1):
    """前置同名方法的本档版本：输出上限读实例属性，并适配新版慢速 tick。

    旧版前置每 tick 调用一次（无参数 -> elapsed_ticks=1）；
    新版前置按 5 刻合并派发，传 elapsed_ticks（可能是 5），必须按刻数放大输出，
    否则吞吐会掉到 1/5；同时必须接受该参数，否则每次回调都会 TypeError。
    """
    try:
        elapsed = int(elapsed_ticks)
    except Exception:
        elapsed = 1
    if elapsed < 1:
        elapsed = 1
    while elapsed > 0:
        step = min(elapsed, 20 - self._power_sample_ticks)
        if step <= 0:
            step = 1
        _transfer_and_sample(self, step)
        elapsed -= step


# 覆盖的键必须是前置 __init__ 里订阅时的属性名，否则订阅的还是父类方法
_METHODS = {
    "AddPower": _add_power,
    "TakeoutPower": _takeout_power,
    "GetEnergyTransferLimits": _get_energy_transfer_limits,
    "_energy_cube_junior_on_ticking": _on_ticking,
}


def RegisterAll():
    # type: () -> None
    global _BasePowerProvider, _K_INPUT_POWER, _K_OUTPUT_POWER, _inited
    if _inited:
        return
    _inited = True

    base_module = RequireModule(ST_SERVER_MACHINERY + "energy_cube")
    Base = base_module.EnergyCubeJunior
    _BasePowerProvider = RequireModule(ST_SERVER_BASIC).BasePowerProvider
    RegisterMachine = RequireModule(ST_SERVER_EXPORT_MACHINERY).RegisterMachine

    defn = RequireModule(ST_DEF_ENERGY_CUBE)
    _K_INPUT_POWER = defn.K_INPUT_POWER
    _K_OUTPUT_POWER = defn.K_OUTPUT_POWER

    global _slow_ticking
    try:
        _slow_ticking = RequireModule(ST_SERVER_SLOW_TICKING)
    except Exception:
        _slow_ticking = None

    for tier, cn, capacity, power in TIERS:
        attrs = {
            "block_name": BlockId(tier),
            "bound_ui": UI_KEY,
            "store_rf_max": capacity,
            "max_input_power": power,
            "max_output_power": power,
            "__doc__": "%s能量立方" % cn,
        }
        attrs.update(_METHODS)
        cls = type(str("EnergyCube" + tier.capitalize()), (Base,), attrs)
        try:
            RegisterMachine(cls)
        except Exception as error:
            log_error(
                "energy cube register failed: %s: %r" % (BlockId(tier), error)
            )
            continue
        _registered.append(cls)
        log_info(
            "energy cube registered: %s (store_rf=%d, %d RF/t)",
            cls.block_name,
            capacity,
            MAX_POWER[tier],
        )

    log_info("energy cubes registered: %d", len(_registered))
