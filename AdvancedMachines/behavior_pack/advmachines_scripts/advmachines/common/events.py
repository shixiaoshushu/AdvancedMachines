# coding=utf-8
"""两端自定义事件。

服务端发往客户端的事件继承 `CustomS2CEvent`，客户端发往服务端继承 `CustomC2SEvent`；
两者都由 TD 按本模组的 namespace / systemName 收发，不要手写 NotifyToClient。

用法：
    服务端：PingS2C("hi").send(player_id)
    客户端：@PingS2C.Listen()
            def on_ping(event): ...
"""
from advmachines_scripts.tooldelta.events.basic import CustomC2SEvent, CustomS2CEvent

# 载荷键
KEY_PAYLOAD = "payload"


class PingS2C(CustomS2CEvent):
    """服务端 -> 客户端：冒烟测试用。"""

    name = "AdvancedMachinesPingS2C"

    def __init__(self, payload=""):
        self.payload = payload

    def marshal(self):
        return {KEY_PAYLOAD: self.payload}

    @classmethod
    def unmarshal(cls, data):
        return cls(data.get(KEY_PAYLOAD, ""))


class PingC2S(CustomC2SEvent):
    """客户端 -> 服务端：冒烟测试用。"""

    name = "AdvancedMachinesPingC2S"

    def __init__(self, payload=""):
        self.payload = payload

    def marshal(self):
        return {KEY_PAYLOAD: self.payload}

    @classmethod
    def unmarshal(cls, data):
        return cls(data.get(KEY_PAYLOAD, ""))
