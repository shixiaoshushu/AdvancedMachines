# coding=utf-8
"""监听“蔚蓝科技加载完成”的事件桥。

蔚蓝科技在服务端/客户端初始化末尾广播 `SkyblueTechServerLoaded` /
`SkyblueTechClientLoaded`。它的命名空间是它自己的 (SkyblueTech, SkyblueTech.TDServer)，
**不能用本模组 TD 的默认命名空间去听**，所以这里重新声明同名事件类，
把 namespace / systemName 写死成前置的值。

等价于前置的：
    class SkyblueTechServerLoaded(ServerEvent):
        @classmethod
        def GetNamespace(cls): return GetModName()
        @classmethod
        def GetSystemName(cls): return GetModServerEngineName()
"""
from advmachines_scripts.tooldelta.events.basic import ServerEvent, ClientEvent

from advmachines_scripts.advmachines.common.const import (
    SKYBLUETECH_MOD_NAME,
    SKYBLUETECH_SERVER_SYSTEM,
    SKYBLUETECH_CLIENT_SYSTEM,
)


class SkyblueTechServerLoaded(ServerEvent):
    name = "SkyblueTechServerLoaded"

    def __init__(self, mod_version=None):
        self.MOD_VERSION = mod_version

    @classmethod
    def GetNamespace(cls):
        return SKYBLUETECH_MOD_NAME

    @classmethod
    def GetSystemName(cls):
        return SKYBLUETECH_SERVER_SYSTEM

    def marshal(self):
        return {}

    @classmethod
    def unmarshal(cls, data):
        return cls(data.get("MOD_VERSION"))


class SkyblueTechClientLoaded(ClientEvent):
    name = "SkyblueTechClientLoaded"

    def __init__(self, mod_version=None):
        self.MOD_VERSION = mod_version

    @classmethod
    def GetNamespace(cls):
        return SKYBLUETECH_MOD_NAME

    @classmethod
    def GetSystemName(cls):
        return SKYBLUETECH_CLIENT_SYSTEM

    def marshal(self):
        return {}

    @classmethod
    def unmarshal(cls, data):
        return cls(data.get("MOD_VERSION"))
