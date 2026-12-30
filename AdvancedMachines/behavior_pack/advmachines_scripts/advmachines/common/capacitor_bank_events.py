# coding=utf-8
"""电容库控制器的跨端事件。

C2S 走前置的 MachineryOperationC2S 基类（ForOperation 装饰器按它路由），
S2C 走本模组 TD 的 CustomS2CEvent。
"""
from advmachines_scripts.tooldelta.events.basic import CustomS2CEvent

from advmachines_scripts.advmachines.common.modules import RequireModule

_ST_BASIC_EVENTS = (
    "skybluetech_scripts.skybluetech.common.events.machinery.basic"
)


def _operation_base():
    return RequireModule(_ST_BASIC_EVENTS).MachineryOperationC2S


class CapacitorBankActionRequest(_operation_base()):
    """客户端 -> 服务端：输入/输出开关。"""

    name = "am:CBAR"
    extra_attrs = ("op", "value")

    OPERATION_INPUT = 0
    OPERATION_OUTPUT = 1

    def __init__(self, x, y, z, op, value, player_id=""):
        # type: (int, int, int, int, bool, str) -> None
        self.x = x
        self.y = y
        self.z = z
        self.op = op
        self.value = value
        self.player_id = player_id


class CapacitorBankIOStatesUpdate(CustomS2CEvent):
    """服务端 -> 客户端：打开接口界面时回显该接口的开关状态。

    控制器没有开关（只看电量），这条事件只由输入/输出接口使用。
    """

    name = "am:CBSU"

    def __init__(self, enabled):
        # type: (bool) -> None
        self.enabled = enabled

    def marshal(self):
        return {"e": self.enabled}

    @classmethod
    def unmarshal(cls, data):
        return cls(data["e"])