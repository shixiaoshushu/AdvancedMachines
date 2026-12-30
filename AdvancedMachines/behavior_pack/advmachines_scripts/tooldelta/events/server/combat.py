# coding=utf-8
from ..basic import ServerEvent


class DamageEvent(ServerEvent):
    name = "DamageEvent"

    def __init__(
        self,
        srcId,  # type: str
        projectileId,  # type: str
        entityId,  # type: str
        damage,  # type: float
        absorption,  # type: int
        cause,  # type: str
        knock,  # type: bool
        ignite,  # type: bool
        customTag,  # type: str
        _orig,  # type: dict
    ):
        self.srcId = srcId
        self.projectileId = projectileId
        self.entityId = entityId
        self.damage = damage
        self.absorption = absorption
        self.cause = cause
        self.knock = knock
        self.ignite = ignite
        self.customTag = customTag
        self._orig = _orig

    @classmethod
    def unmarshal(cls, data):
        return cls(
            srcId=data["srcId"],
            projectileId=data["projectileId"],
            entityId=data["entityId"],
            damage=data["damage"],
            absorption=data["absorption"],
            cause=data["cause"],
            knock=data["knock"],
            ignite=data["ignite"],
            customTag=data["customTag"],
            _orig=data,
        )

    def marshal(self):
        return {
            "srcId": self.srcId,
            "projectileId": self.projectileId,
            "entityId": self.entityId,
            "damage": self.damage,
            "absorption": self.absorption,
            "cause": self.cause,
            "knock": self.knock,
            "ignite": self.ignite,
            "customTag": self.customTag,
        }

    def DisableDamage(self):
        # The engine documents that ignite=False alone cannot cancel ignition.
        self.damage = self._orig["damage"] = 0.0
        self.knock = self._orig["knock"] = False
        self.ignite = self._orig["ignite"] = False


class ProjectileDoHitEffectEvent(ServerEvent):
    name = "ProjectileDoHitEffectEvent"

    def __init__(
        self,
        id,  # type: str
        hitTargetType,  # type: str
        targetId,  # type: str | None
        hitFace,  # type: int | None
        x,  # type: float
        y,  # type: float
        z,  # type: float
        blockPosX,  # type: int | None
        blockPosY,  # type: int | None
        blockPosZ,  # type: int | None
        srcId,  # type: str
        _orig,  # type: dict
    ):
        self.id = id
        self.hitTargetType = hitTargetType
        self.targetId = targetId
        self.hitFace = hitFace
        self.x = x
        self.y = y
        self.z = z
        self.blockPosX = blockPosX
        self.blockPosY = blockPosY
        self.blockPosZ = blockPosZ
        self.srcId = srcId
        self.cancelled = _orig.get("cancel", False)
        self._orig = _orig

    @classmethod
    def unmarshal(cls, data):
        return cls(
            id=data["id"],
            hitTargetType=data["hitTargetType"],
            targetId=data.get("targetId"),
            hitFace=data.get("hitFace"),
            x=data["x"],
            y=data["y"],
            z=data["z"],
            blockPosX=data.get("blockPosX"),
            blockPosY=data.get("blockPosY"),
            blockPosZ=data.get("blockPosZ"),
            srcId=data["srcId"],
            _orig=data,
        )

    def marshal(self):
        return {
            "id": self.id,
            "hitTargetType": self.hitTargetType,
            "targetId": self.targetId,
            "hitFace": self.hitFace,
            "x": self.x,
            "y": self.y,
            "z": self.z,
            "blockPosX": self.blockPosX,
            "blockPosY": self.blockPosY,
            "blockPosZ": self.blockPosZ,
            "srcId": self.srcId,
            "cancel": self.cancelled,
        }

    def cancel(self):
        self.cancelled = self._orig["cancel"] = True


class EntityDefinitionsEventServerEvent(ServerEvent):
    name = "EntityDefinitionsEventServerEvent"

    def __init__(
        self,
        entityId,  # type: str
        eventName,  # type: str
    ):
        self.entityId = entityId
        self.eventName = eventName

    @classmethod
    def unmarshal(cls, data):
        return cls(entityId=data["entityId"], eventName=data["eventName"])

    def marshal(self):
        return {"entityId": self.entityId, "eventName": self.eventName}


class WillAddEffectServerEvent(ServerEvent):
    name = "WillAddEffectServerEvent"

    def __init__(
        self,
        entityId,  # type: str
        effectName,  # type: str
        effectDuration,  # type: int
        effectAmplifier,  # type: int
        damage,  # type: float
        _orig,  # type: dict
    ):
        self.entityId = entityId
        self.effectName = effectName
        self.effectDuration = effectDuration
        self.effectAmplifier = effectAmplifier
        self.damage = damage
        self.cancelled = _orig.get("cancel", False)
        self._orig = _orig

    @classmethod
    def unmarshal(cls, data):
        return cls(
            entityId=data["entityId"],
            effectName=data["effectName"],
            effectDuration=data["effectDuration"],
            effectAmplifier=data["effectAmplifier"],
            damage=data["damage"],
            _orig=data,
        )

    def marshal(self):
        return {
            "entityId": self.entityId,
            "effectName": self.effectName,
            "effectDuration": self.effectDuration,
            "effectAmplifier": self.effectAmplifier,
            "damage": self.damage,
            "cancel": self.cancelled,
        }

    def cancel(self):
        self.cancelled = self._orig["cancel"] = True
