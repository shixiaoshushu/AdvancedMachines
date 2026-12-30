# coding=utf-8
"""电容库的三个界面：控制器 / 电力输入口 / 电力输出口。

外观都套用前置共享面板框架（SkybluePanelLib.machine_screen：标题栏 + 状态灯 +
玩家背包），内容区按职责分：

    控制器   只看电量：大电量条 + 百分比 + 当前/上限，没有开关；
    输入接口 电量 + 「允许输入」开关（只影响自己这一路）；
    输出接口 电量 + 「允许输出」开关（只影响自己这一路）。

开关放在接口上而不是控制器上：一个结构可以放任意多个接口，
每个接口独立启停才有意义（比如白天关输出、夜里开）。

数据来源：控制器把聚合值（总电量/总上限/结构状态）同步写进每个接口的方块实体，
接口界面直接读自己那份，不需要跨方块查询。未成型时盖前置的
structure_not_finished_tip 并写明原因。
"""
from advmachines_scripts.tooldelta.ui import (
    Binder,
    RegistToolDeltaScreen,
    SCREEN_BASE_PATH,
)
from advmachines_scripts.tooldelta.utils.nbt import GetValueWithDefault as GetValue

from advmachines_scripts.advmachines.common.capacitor_bank_def import (
    K_BANK_STATE,
    K_FRAME_COUNT,
    K_INPUT_POWER,
    K_IO_ENABLE,
    K_IO_STATE,
    K_IO_TOTAL_MAX,
    K_IO_TOTAL_STORE,
    K_OUTPUT_POWER,
    K_TOTAL_MAX,
    K_TOTAL_STORE,
    STATE_OK,
    STATE_TEXT,
    UI_KEY,
    UI_KEY_INPUT,
    UI_KEY_OUTPUT,
    UI_NAME,
    UI_NAME_INPUT,
    UI_NAME_OUTPUT,
    FormatRF,
)
from advmachines_scripts.advmachines.common.capacitor_bank_events import (
    CapacitorBankActionRequest,
    CapacitorBankIOStatesUpdate,
)
from advmachines_scripts.advmachines.client import engine
from advmachines_scripts.advmachines.common.modules import RequireModule

ST_CLIENT_UI_DEFINE = (
    "skybluetech_scripts.skybluetech.client.ui.machinery.define"
)
ST_CLIENT_UI_UTILS = (
    "skybluetech_scripts.skybluetech.client.ui.machinery.utils"
)

_BG_PATH = SCREEN_BASE_PATH / "root_panel/bg"
MAIN_PATH = _BG_PATH / "main"

ENERGY_LABEL_PATH = MAIN_PATH / "battery_icon/energy_label"
TOTAL_POWER_PATH = MAIN_PATH / "total_power"
BATTERY_ICON_PATH = MAIN_PATH / "battery_icon"
INPUT_SWITCH_PATH = MAIN_PATH / "input_switch"
OUTPUT_SWITCH_PATH = MAIN_PATH / "output_switch"
FRAMES_PATH = MAIN_PATH / "frames_label"
INPUT_RATE_PATH = MAIN_PATH / "input_label"
OUTPUT_RATE_PATH = MAIN_PATH / "output_label"
NET_RATE_PATH = MAIN_PATH / "net_label"
TIP_PATH = MAIN_PATH / "structure_not_finished_tip"
TIP_DESC_PATH = TIP_PATH / "desc_label"

_env = {}


def _env_get():
    if not _env:
        _env["proxy"] = RequireModule(ST_CLIENT_UI_DEFINE).MachinePanelUIProxy
        _env["utils"] = RequireModule(ST_CLIENT_UI_UTILS)
    return _env


def _read_exdata(ui):
    return engine.ReadExData(tuple(ui.pos[1:]))


def _fmt_rate(value):
    # type: (float) -> str
    """功率显示：面板窄，用最短形式（1.2k/t、3.4M/t）。"""
    value = float(value)
    if value < 1:
        return "0/t"
    for unit, scale in (("G", 1e9), ("M", 1e6), ("k", 1e3)):
        if value >= scale:
            return "%.1f%s/t" % (value / scale, unit)
    return "%.0f/t" % value


def _update_stats(ui, data):
    # type: (object, object) -> None
    """控制器面板的四行信息：框架数 / 总输出 / 总输入 / 账目。

    服务端每 5 秒才更新一次采样，所以这里按"文本变了才写"做缓存，
    避免每 tick 四次 SetText（label 重建是有成本的）。
    """
    frames = int(GetValue(data, K_FRAME_COUNT, 0) or 0)
    power_in = float(GetValue(data, K_INPUT_POWER, 0.0) or 0.0)
    power_out = float(GetValue(data, K_OUTPUT_POWER, 0.0) or 0.0)
    net = power_in - power_out
    if abs(net) < 1:
        net_text = "账目 0/t"
        net_color = (0.25, 0.25, 0.25)
    elif net > 0:
        net_text = "账目 +%s" % _fmt_rate(net)
        net_color = (0.05, 0.55, 0.10)   # 绿色：在充能
    else:
        net_text = "账目 -%s" % _fmt_rate(-net)
        net_color = (0.75, 0.08, 0.08)   # 红色：在放电

    # 顺序与界面一致：框架 / 总输出 / 总输入 / 账目。
    # 颜色也进缓存，不然文本没变时 SetColor 不会被执行。
    snapshot = (
        "框架 %d" % frames,
        "总输出 %s" % _fmt_rate(power_out),
        "总输入 %s" % _fmt_rate(power_in),
        net_text,
        net_color,
    )
    if snapshot == getattr(ui, "_last_stats", None):
        return
    ui._last_stats = snapshot
    ui.frames_label.SetText(snapshot[0])
    ui.output_label.SetText(snapshot[1])
    ui.input_label.SetText(snapshot[2])
    ui.net_label.SetText(snapshot[3])
    ui.net_label.SetColor(snapshot[4])


def _panel_tick(ui, store_key, max_key, state_key):
    """三个界面共用的刷新：电量条、百分比、总量、未成型提示。"""
    data = _read_exdata(ui)
    if data is None:
        return
    store_rf = GetValue(data, store_key, 0.0)
    rf_max = GetValue(data, max_key, 0.0) or 0.0
    state = GetValue(data, state_key, STATE_OK)
    if rf_max > 0:
        ratio = max(0.0, min(1.0, float(store_rf) / rf_max))
        ui.energy_label.SetText("%.1f%%" % (ratio * 100))
        ui.total_power.SetText("%s / %s" % (FormatRF(store_rf), FormatRF(rf_max)))
    else:
        ratio = 0.0
        ui.energy_label.SetText("0.0%")
        ui.total_power.SetText("结构未成型")
    _env_get()["utils"].UpdateGenericProgressL2R(ui.battery_icon, ratio)
    if getattr(ui, "_show_stats", False):
        _update_stats(ui, data)
    if state != ui._last_state:
        ui._last_state = state
        ui.tip.SetVisible(state != STATE_OK)
        if state != STATE_OK:
            ui.tip_desc.SetText(STATE_TEXT.get(state, "电容库未成型"))


def RegisterAll():
    # type: () -> None
    env = _env_get()
    Proxy = env["proxy"]

    # ------------------------------------------------ 控制器（只看电量）
    class CapacitorBankUI(Proxy):
        def OnCreate(self):
            self.energy_label = self.GetElement(ENERGY_LABEL_PATH).asLabel()
            self.total_power = self.GetElement(TOTAL_POWER_PATH).asLabel()
            self.battery_icon = self.GetElement(BATTERY_ICON_PATH)
            self.frames_label = self.GetElement(FRAMES_PATH).asLabel()
            self.input_label = self.GetElement(INPUT_RATE_PATH).asLabel()
            self.output_label = self.GetElement(OUTPUT_RATE_PATH).asLabel()
            self.net_label = self.GetElement(NET_RATE_PATH).asLabel()
            self.tip = self.GetElement(TIP_PATH)
            self.tip_desc = self.GetElement(TIP_DESC_PATH).asLabel()
            self.tip.SetVisible(False)
            self._last_state = None
            self._last_stats = None
            self._show_stats = True

        def OnTicking(self):
            _panel_tick(
                self, K_TOTAL_STORE, K_TOTAL_MAX, K_BANK_STATE
            )

    # ------------------------------------------------ 输入接口
    class CapacitorBankInputUI(Proxy):
        def OnCreate(self):
            self.energy_label = self.GetElement(ENERGY_LABEL_PATH).asLabel()
            self.total_power = self.GetElement(TOTAL_POWER_PATH).asLabel()
            self.battery_icon = self.GetElement(BATTERY_ICON_PATH)
            self.tip = self.GetElement(TIP_PATH)
            self.tip_desc = self.GetElement(TIP_DESC_PATH).asLabel()
            self.tip.SetVisible(False)
            self._last_state = None
            self._show_stats = False
            self.input_switch = self.GetElement(INPUT_SWITCH_PATH).asSwitch()
            self.input_switch.SetState(True)

        def OnTicking(self):
            _panel_tick(self, K_IO_TOTAL_STORE, K_IO_TOTAL_MAX, K_IO_STATE)

        @Proxy.Listen(CapacitorBankIOStatesUpdate)
        def onStateUpdate(self, event):
            # type: (CapacitorBankIOStatesUpdate) -> None
            self.input_switch.SetState(event.enabled)

        @Binder.binding(Binder.BF_ToggleChanged, "#%s.input_switch" % UI_NAME_INPUT)
        def onInputSwitchChanged(self, args):
            _, x, y, z = self.pos
            CapacitorBankActionRequest(
                x, y, z,
                CapacitorBankActionRequest.OPERATION_INPUT,
                args["state"],
            ).send()

    # ------------------------------------------------ 输出接口
    class CapacitorBankOutputUI(Proxy):
        def OnCreate(self):
            self.energy_label = self.GetElement(ENERGY_LABEL_PATH).asLabel()
            self.total_power = self.GetElement(TOTAL_POWER_PATH).asLabel()
            self.battery_icon = self.GetElement(BATTERY_ICON_PATH)
            self.tip = self.GetElement(TIP_PATH)
            self.tip_desc = self.GetElement(TIP_DESC_PATH).asLabel()
            self.tip.SetVisible(False)
            self._last_state = None
            self._show_stats = False
            self.output_switch = self.GetElement(OUTPUT_SWITCH_PATH).asSwitch()
            self.output_switch.SetState(True)

        def OnTicking(self):
            _panel_tick(self, K_IO_TOTAL_STORE, K_IO_TOTAL_MAX, K_IO_STATE)

        @Proxy.Listen(CapacitorBankIOStatesUpdate)
        def onStateUpdate(self, event):
            # type: (CapacitorBankIOStatesUpdate) -> None
            self.output_switch.SetState(event.enabled)

        @Binder.binding(Binder.BF_ToggleChanged, "#%s.output_switch" % UI_NAME_OUTPUT)
        def onOutputSwitchChanged(self, args):
            _, x, y, z = self.pos
            CapacitorBankActionRequest(
                x, y, z,
                CapacitorBankActionRequest.OPERATION_OUTPUT,
                args["state"],
            ).send()

    RegistToolDeltaScreen(UI_KEY, is_proxy=True)(CapacitorBankUI)
    RegistToolDeltaScreen(UI_KEY_INPUT, is_proxy=True)(CapacitorBankInputUI)
    RegistToolDeltaScreen(UI_KEY_OUTPUT, is_proxy=True)(CapacitorBankOutputUI)
