# coding=utf-8

from ..basic import ClientEvent


class PhysXPostSimulateClientEvent(ClientEvent):
    name = "PhysXPostSimulateClientEvent"

    def __init__(
        self,
        dimensionId,  # type: int
        deltaTime,  # type: float
        _orig=None,  # type: dict
    ):
        self.dimensionId = dimensionId
        """ 当前完成物理模拟的维度 id """
        self.deltaTime = deltaTime
        """ 本次物理模拟的固定时间步长（秒），固定为 0.05 """
        self._orig = _orig
        """ 原始事件数据 """

    @classmethod
    def unmarshal(cls, data):
        return cls(
            dimensionId=data.get("dimensionId"),
            deltaTime=float(data.get("deltaTime", 0.05)),
            _orig=data,
        )

    def marshal(self):
        # type: () -> dict
        return {
            "dimensionId": self.dimensionId,
            "deltaTime": self.deltaTime,
        }
