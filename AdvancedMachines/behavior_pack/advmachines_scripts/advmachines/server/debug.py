# coding=utf-8
"""调试指令（仅 DEBUG=True 生效）。

!am         回显本附属版本与前置加载状态
!am ping    让服务端向该玩家发一条 S2C 事件，验证跨端通路
"""
from advmachines_scripts.tooldelta.events.basic import ServerEvent

from advmachines_scripts.advmachines.server import engine_api as _engine

from advmachines_scripts.advmachines.common.const import (
    DEBUG,
    MOD_NAME,
    MOD_VERSION,
    ST_EXPORT_EVENTS,
)
from advmachines_scripts.advmachines.common.events import PingS2C
from advmachines_scripts.advmachines.common.modules import ImportModule

ST_SERVER_EXPORT_MACHINERY = (
    "skybluetech_scripts.skybluetech.server.export.machinery"
)


class ServerChatEvent(ServerEvent):
    """TD 没有封装 ServerChatEvent，这里按引擎事件名自己声明一个。"""

    name = "ServerChatEvent"

    @classmethod
    def unmarshal(cls, data):
        event = cls()
        event.playerId = data["playerId"]
        event.username = data.get("username", "")
        event.message = data.get("message", "")
        event.data = data
        return event

    def cancel(self):
        self.data["cancel"] = True


def _notify(player_id, text, color="§b"):
    _engine.Msg(player_id).NotifyOneMessage(player_id, text, color)


@ServerChatEvent.Listen()
def on_server_chat(event):
    if not DEBUG:
        return
    msg = (event.message or "").strip()
    if msg == "!am":
        events = ImportModule(ST_EXPORT_EVENTS)
        loaded = bool(events is not None and events.IsServerLoaded())
        _notify(
            event.playerId,
            "%s v%s | SkyblueTech loaded: %s" % (MOD_NAME, MOD_VERSION, loaded),
        )
        event.cancel()
    elif msg == "!am ping":
        PingS2C("hello from server").send(event.playerId)
        event.cancel()
    elif msg == "!am reg":
        _report_registry(event.playerId)
        event.cancel()
    elif msg == "!am resync":
        # 手动补一次第三方配方（排查"附属配方没同步"时不用重启）
        from advmachines_scripts.advmachines.common import recipe_sync

        added = recipe_sync.Sync("manual")
        _notify(event.playerId, "第三方配方同步：新增 %d 条" % added)
        event.cancel()


def _report_registry(player_id):
    """把机器注册状态打给玩家，排查"接电不工作"这类问题时先看这里。"""
    from advmachines_scripts.advmachines.common.machine_recipes import (
        AllBlockIds,
        GetCapacity,
        GetCollection,
    )

    api = ImportModule(ST_SERVER_EXPORT_MACHINERY)
    if api is None:
        _notify(player_id, "前置蔚蓝科技未加载，注册表取不到", "§c")
        return
    block_ids = AllBlockIds()
    missing = [
        block_id for block_id in block_ids
        if api.TryGetMachineCls(block_id) is None
    ]
    _notify(
        player_id,
        "方块 %d 台，已注册 %d 台，缺失 %d 台"
        % (len(block_ids), len(block_ids) - len(missing), len(missing)),
        "§b" if not missing else "§c",
    )
    for block_id in missing:
        _notify(player_id, "缺失: " + block_id, "§c")
    for block_id in block_ids[:6]:
        collection = GetCollection(block_id)
        _notify(
            player_id,
            "%s | 配方 %s 条 | 储电 %d"
            % (
                block_id,
                len(collection) if collection is not None else "无",
                GetCapacity(block_id),
            ),
            "§7",
        )

    # 能量立方不走配方表，单独报一遍：容量和界面 key 是它最容易出错的两处
    from advmachines_scripts.advmachines.common.energy_cube_def import (
        TIERS,
        BlockId,
    )

    for tier, cn, capacity, power in TIERS:
        block_id = BlockId(tier)
        cls = api.TryGetMachineCls(block_id)
        if cls is None:
            _notify(player_id, "%s 缺失: %s" % (cn, block_id), "§c")
            continue
        _notify(
            player_id,
            "%s | 容量 %s RF | %d RF/t | ui=%s"
            % (cn, format(cls.store_rf_max, ","), cls.max_output_power,
               cls.bound_ui),
            "§7",
        )

    # 电容库：4 种方块的注册情况 + 当前已加载控制器的结构状态
    from advmachines_scripts.advmachines.common.capacitor_bank_def import (
        BLOCK_CN,
        BLOCK_IDS,
        FRAME_CAPACITY,
    )

    for block_id in BLOCK_IDS:
        cls = api.TryGetMachineCls(block_id)
        if cls is None:
            _notify(player_id, "电容库缺失: %s" % block_id, "§c")
            continue
        _notify(
            player_id,
            "%s | 已注册 | 框架容量 %s RF | 接口不限速"
            % (BLOCK_CN[block_id], format(FRAME_CAPACITY, ",")),
            "§7",
        )
    from advmachines_scripts.advmachines.server import capacitor_banks

    for key, ctrl in tuple(capacitor_banks._controllers.items()):
        _notify(
            player_id,
            "电容库@(%d,%d,%d) 状态=%d 框架=%d 输入口=%d 输出口=%d 电量=%s/%s"
            % (key[1], key[2], key[3], ctrl._state,
               len(ctrl._frame_positions), len(ctrl._ios_in),
               len(ctrl._ios_out),
               format(ctrl._total_store(), ","), format(ctrl._total_max(), ",")),
            "§7",
        )
