# coding=utf-8

from ..basic import ClientEvent


class PlaySoundClientEvent(ClientEvent):
    name = "PlaySoundClientEvent"

    def __init__(
        self,
        soundName,  # type: str
        pos,  # type: tuple[float, float, float]
        volume,  # type: float
        pitch,  # type: float
        _orig,  # type: dict
    ):
        self.soundName = soundName
        """ 资源包 sounds/sound_definitions.json 中的 key """
        self.pos = pos
        """ 音效播放的位置，UI 音效为 (0.0, 0.0, 0.0) """
        self.volume = volume
        """ 音量，范围为 0-1 """
        self.pitch = pitch
        """ 播放速度，正常速度为 1 """
        self._orig = _orig
        """ 原始事件数据 """

    @classmethod
    def unmarshal(cls, data):
        pos = data.get("pos")
        return cls(
            soundName=data["name"],
            pos=tuple(float(v) for v in pos) if pos is not None else (0.0, 0.0, 0.0),
            volume=float(data.get("volume", 1.0)),
            pitch=float(data.get("pitch", 1.0)),
            _orig=data,
        )

    def marshal(self):
        # type: () -> dict
        return {
            "name": self.soundName,
            "pos": self.pos,
            "volume": self.volume,
            "pitch": self.pitch,
        }

    def cancel(self):
        # type: () -> None
        """ 屏蔽该次音效播放 """
        self._orig["cancel"] = True
