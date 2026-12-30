# coding=utf-8
"""三档能量立方：直接套用蔚蓝科技的 EnergyCubeUI。

不再复制界面定义、不再注册自己的界面类。三个方块的 bind_ui 就是前置的
`EnergyCubeUI`，资源包里用的也是前置原版 EnergyCubeUI.json，
所以控件树、六面 I/O 按钮、输入/输出开关、Binder 绑定全部原样生效。

唯一要处理的差异是电量百分比：前置 OnTicking 把模块常量 STORE_RF_MAX（40 万）
当分母，我们最大的一档是 1080 万，直接套用会显示 2700%。这里在客户端初始化
阶段（早于 UiInitFinished）把前置类的 OnTicking 换成按方块 id 反查容量的版本。
查不到容量时退回原常量，前置自己的能量立方行为不变。

之所以选择替换方法而不是继承注册：Binder 绑定写在资源定义里的控件 id 上
（#EnergyCubeUI.input_switch），只有用前置的界面名才匹配得上。
"""
from advmachines_scripts.tooldelta.utils.nbt import GetValueWithDefault as GetValue

from advmachines_scripts.advmachines.common.energy_cube_def import CapacityOf
from advmachines_scripts.advmachines.common.log import log_info
from advmachines_scripts.advmachines.client import engine
from advmachines_scripts.advmachines.common.modules import RequireModule

ST_CLIENT_UI = "skybluetech_scripts.skybluetech.client.ui.machinery."
ST_DEF_BASIC = "skybluetech_scripts.skybluetech.common.machinery_def.basic"
ST_DEF_ENERGY_CUBE = (
    "skybluetech_scripts.skybluetech.common.machinery_def.energy_cube"
)

_patched = []


def _current_capacity(ui, fallback):
    # type: (object, int) -> int
    """按方块 id 查本档容量；不是我们的方块就用前置的原分母。"""
    block_id = engine.BlockId((ui.x, ui.y, ui.z))
    return CapacityOf(block_id) or fallback


def _make_on_ticking(env):
    """等价于前置 OnTicking，只把两处 STORE_RF_MAX 换成本档容量。"""

    def OnTicking(self):
        if not self.inited:
            return
        data = engine.ReadExData((self.x, self.y, self.z))
        if data is None:
            return
        store_rf = GetValue(data, env["k_store_rf"], 0)
        input_power = GetValue(data, env["k_in"], 0)
        output_power = GetValue(data, env["k_out"], 0)
        capacity = float(_current_capacity(self, env["store_rf_max"]))
        if capacity <= 0:
            capacity = float(env["store_rf_max"])
        ratio = float(store_rf) / capacity

        self.input_power_label.SetText(
            "输入 %s/t" % env["format_rf"](input_power)
        )
        self.output_power_label.SetText(
            "输出 %s/t" % env["format_rf"](output_power)
        )
        self.energy_label.SetText("{:.1f}%%".format(ratio * 100))
        self.total_power.SetText(
            "%s / %s" % (env["format_rf"](store_rf), env["format_rf"](capacity))
        )
        env["progress"](self.battery_icon, ratio)

    return OnTicking


def Install():
    # type: () -> None
    """把前置 EnergyCubeUI 的 OnTicking 换成本档版本。

    必须在客户端 UI 初始化事件之前调用；UiInitFinished 时才用这个类
    生成包装类，方法查找走 MRO，所以换父类属性即可生效。

    失败不能往外抛：界面本身是前置的，patch 没打上顶多是百分比不准，
    不应该连带阻断后面机件加工台配方的客户端注册。
    """
    if _patched:
        return
    try:
        cube_ui = RequireModule(ST_CLIENT_UI + "energy_cube")
        defn = RequireModule(ST_DEF_ENERGY_CUBE)
        utils = RequireModule(ST_CLIENT_UI + "utils")
    except Exception as error:
        log_info("energy cube ui patch skipped: unable to import base (%r)", error)
        return

    env = {
        "format_rf": utils.FormatRF,
        "progress": utils.UpdateGenericProgressL2R,
        "k_store_rf": RequireModule(ST_DEF_BASIC).K_STORE_RF,
        "k_in": defn.K_INPUT_POWER,
        "k_out": defn.K_OUTPUT_POWER,
        "store_rf_max": defn.STORE_RF_MAX,
    }
    cls = cube_ui.EnergyCubeUI
    cls.OnTicking = _make_on_ticking(env)
    _patched.append(cls)
    log_info(
        "energy cube ui patched on SkyblueTech EnergyCubeUI (base capacity %d)",
        env["store_rf_max"],
    )
