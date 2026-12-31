# -*- coding: utf-8 -*-
"""Radium 能量兼容层接入自检。

本模组的电容库输入/输出口通过 `server/radium_energy.py` 注册成 Radium
(`radium:energy`) provider。测试直接加载本地参考的 **真实 Radium 核心**
（`内容参考/Radium/behavior_pack/radium_scripts/radium/core`：TransferService、
TransactionManager、EnergyHandler、ProviderRegistry），只把控制器换成与
`capacitor_banks.py` 同协议的替身，验证：

    1. 探测：Radium 不在时不报错、不注册；出现后先校验 API 版本与事务可用，
       再为输入/输出口各注册一个 provider（同一控制器共用一个 storage）；
    2. 输入口只能 insert、输出口只能 extract，且受开关 / 绑定 / 结构状态约束；
    3. 事务提交后控制器镜像总量、框架缓存、落盘方块实体、输入/输出统计一致；
    4. 事务中止 / 提交守卫失败不留下任何电量变化；
    5. 输入上限扣减在途预留，不会挤占旧端点票据退回的空间；
    6. 同控制器两个接口 storage_ids 相同，Radium 不会自充。

用法：
    python dev_tools/test_radium_bridge.py
"""
from __future__ import print_function

import io
import json
import os
import sys
import types

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
if not os.path.isdir(os.path.join(ROOT, "behavior_pack")):
    _alt = os.path.join(ROOT, "AdvancedMachines")
    if os.path.isdir(os.path.join(_alt, "behavior_pack")):
        ROOT = _alt

RADIUM_PACK = os.path.join(
    os.path.dirname(ROOT), "内容参考", "Radium", "behavior_pack"
)
AM_PACK = os.path.join(ROOT, "behavior_pack")

FAILS = []
LOGS = []


def check(ok, msg):
    if ok:
        print("  PASS %s" % msg)
    else:
        print("  FAIL %s" % msg)
        FAILS.append(msg)


# ---------------------------------------------------------------- 引擎桩
class _AnyEnum(object):
    def __getattr__(self, name):
        return _AnyEnum()


STATE = {"service": None, "pool": None}


def _install_stubs():
    class _Logger(object):
        def info(self, msg, *args):
            LOGS.append(("INFO", msg % args if args else msg))

        def warning(self, msg, *args):
            LOGS.append(("WARN", msg % args if args else msg))

        def error(self, msg, *args):
            LOGS.append(("ERROR", msg % args if args else msg))

        def debug(self, msg, *args):
            LOGS.append(("DEBUG", msg % args if args else msg))

    mod_log = types.ModuleType("mod_log")
    mod_log.logger = _Logger()

    extra_server = types.ModuleType("mod.server.extraServerApi")
    extra_server.GetLevelId = lambda: 1
    extra_server.GetComponent = lambda level_id, namespace, name: (
        STATE["service"]
        if (namespace, name) == ("radium", "transfer")
        else None
    )
    extra_server.ImportModule = lambda name: STATE["pool"]
    extra_server.GetMinecraftEnum = lambda: _AnyEnum()
    extra_server.GetEngineNamespace = lambda: "minecraft"
    extra_server.GetEngineSystemName = lambda: "engine"

    extra_client = types.ModuleType("mod.client.extraClientApi")
    extra_client.GetMinecraftEnum = lambda: _AnyEnum()
    extra_client.GetEngineNamespace = lambda: "minecraft"
    extra_client.GetEngineSystemName = lambda: "engine"

    mod = types.ModuleType("mod")
    server = types.ModuleType("mod.server")
    client = types.ModuleType("mod.client")
    server.extraServerApi = extra_server
    client.extraClientApi = extra_client
    mod.server = server
    mod.client = client

    sys.modules["mod"] = mod
    sys.modules["mod.server"] = server
    sys.modules["mod.server.extraServerApi"] = extra_server
    sys.modules["mod.client"] = client
    sys.modules["mod.client.extraClientApi"] = extra_client
    sys.modules["mod_log"] = mod_log


# ---------------------------------------------------------------- 控制器替身
# 下面 _fill_frames / _drain_frames / FlushFrames / AddPower / TakeoutPower /
# SettleExtract / GetEnergyTransferLimits / CanSupply / CanAccept 与
# advmachines/server/capacitor_banks.py 中 CapacitorBankController 的实现逐行同协议。
def _make_controller_module(frame_capacity, state_ok):
    class FakeController(object):
        def __init__(self, frame_count=2):
            self.dim, self.x, self.y, self.z = 0, 0, 0, 0
            self._frame_positions = [(0, i, 0) for i in range(frame_count)]
            self._rf_cache = {}
            self._persisted = {}
            self._dirty_frames = set()
            self._total_cache = 0
            self._reserved = 0
            self._legacy_taken = 0
            self._input_sum = 0
            self._output_sum = 0
            self._dirty = False
            self._state = state_ok
            self._current = True
            self.bdata = {}

        def _is_current(self):
            return self._current

        def _total_max(self):
            return len(self._frame_positions) * frame_capacity

        def _fill_frames(self, amount, frames, cache):
            remaining = amount
            for pos in frames:
                if remaining <= 0:
                    break
                have = cache.get(pos)
                if have is None:
                    have = self.bdata.get(pos, 0)
                    cache[pos] = have
                    self._persisted[pos] = have
                space = frame_capacity - have
                if space <= 0:
                    continue
                add = space if space < remaining else remaining
                cache[pos] = have + add
                self._dirty_frames.add(pos)
                remaining -= add
            return amount - remaining

        def _drain_frames(self, amount, frames, cache):
            taken = 0
            for pos in frames:
                if taken >= amount:
                    break
                have = cache.get(pos)
                if have is None:
                    have = self.bdata.get(pos, 0)
                    cache[pos] = have
                    self._persisted[pos] = have
                if have <= 0:
                    continue
                out = have if have < (amount - taken) else (amount - taken)
                cache[pos] = have - out
                self._dirty_frames.add(pos)
                taken += out
            return taken

        def FlushFrames(self):
            dirty = self._dirty_frames
            if not dirty:
                return
            pending = set()
            for pos in dirty:
                value = self._rf_cache.get(pos)
                if value is None:
                    continue
                if self._persisted.get(pos) == value:
                    continue
                self.bdata[pos] = value
                self._persisted[pos] = value
            self._dirty_frames = pending

        def CanSupply(self):
            return self._state == state_ok and self._total_cache > 0

        def CanAccept(self):
            if self._state != state_ok:
                return False
            return self._total_cache + self._reserved < self._total_max()

        def GetEnergyTransferLimits(self, period_ticks):
            if self._state != state_ok:
                return 0, 0
            incoming = self._total_max() - self._total_cache - self._reserved
            if incoming < 0:
                incoming = 0
            return incoming, self._total_cache

        def AddPower(self, rf):
            if self._state != state_ok:
                return False, rf
            space = self._total_max() - self._total_cache - self._reserved
            if space <= 0:
                return False, rf
            offer = rf if rf < space else space
            accepted = self._fill_frames(offer, self._frame_positions, self._rf_cache)
            self._total_cache += accepted
            leftover = rf - accepted
            self._input_sum += accepted
            if accepted:
                self._dirty = True
            return accepted > 0, leftover

        def TakeoutPower(self, rf):
            if self._state != state_ok:
                return 0
            want = rf if rf < self._total_cache else self._total_cache
            if want <= 0:
                return 0
            taken = self._drain_frames(want, self._frame_positions, self._rf_cache)
            self._total_cache -= taken
            self._reserved += taken
            self._legacy_taken += taken
            self._output_sum += taken
            if taken:
                self._dirty = True
            return taken

        def SettleExtract(self, taken, accepted, epoch=None):
            taken = int(taken)
            accepted = int(accepted)
            if accepted < 0:
                accepted = 0
            elif accepted > taken:
                accepted = taken
            refund = taken - accepted
            if refund > 0:
                space = self._total_max() - self._total_cache
                give = refund if refund < space else space
                if give > 0:
                    returned = self._fill_frames(
                        give, self._frame_positions, self._rf_cache
                    )
                    self._total_cache += returned
                    self._output_sum -= returned
                    if returned:
                        self._dirty = True
            self._reserved -= taken
            if self._reserved < 0:
                self._reserved = 0
            self._legacy_taken -= taken
            if self._legacy_taken < 0:
                self._legacy_taken = 0

    return FakeController


class FakePort(object):
    def __init__(self, block_name, pos, controller):
        self.block_name = block_name
        self.dim = pos[0]
        self.x, self.y, self.z = pos[1], pos[2], pos[3]
        self.pos = pos
        self._controller = controller
        self.io_enabled = True

    def getMachineRef(self):
        return self._controller


class FakePool(object):
    def __init__(self):
        self.machines = {}

    def GetLoadedMachine(self, dim, x, y, z):
        return self.machines.get((dim, (x, y, z)))


def _attach_stack():
    for p in (AM_PACK, RADIUM_PACK):
        if p not in sys.path:
            sys.path.insert(0, p)
    _install_stubs()

    from advmachines_scripts.tooldelta import internal
    internal.SetServer(object())

    from radium_scripts.radium.core.service import TransferService
    from advmachines_scripts.advmachines.common.capacitor_bank_def import (
        FRAME_CAPACITY, IO_INPUT, IO_OUTPUT,
    )
    from advmachines_scripts.advmachines.server import radium_energy as bridge

    return TransferService, FRAME_CAPACITY, IO_INPUT, IO_OUTPUT, bridge


def main():
    print("== 1. 静态配置：机器 / 能量立方由前置自动接 Radium，电容库接口由本桥接接管")
    blocks_dir = os.path.join(ROOT, "behavior_pack", "netease_blocks")
    tags = {}
    for dp, dn, fn in os.walk(blocks_dir):
        for f in fn:
            if not f.endswith(".json"):
                continue
            j = json.loads(io.open(os.path.join(dp, f), encoding="utf-8").read())
            b = j["minecraft:block"]
            comp = b.get("components", {})
            tags[b["description"]["identifier"]] = set(
                k[4:] for k in comp if k.startswith("tag:")
            )
    cubes = [k for k in tags if "energy_cube" in k]
    machines = [
        k for k in tags
        if "energy_cube" not in k and (
            "_advanced" in k or "_elite" in k or "_specialized" in k or ":line_" in k)
    ]
    cube_ok = len(cubes) == 3 and all(
        "redstoneflux_provider" in tags[k] and "redstoneflux_accepter" in tags[k]
        for k in cubes
    )
    machine_ok = len(machines) == 29 and all(
        "redstoneflux_accepter" in tags[k] for k in machines
    )
    check(cube_ok, "3 台能量立方带 redstoneflux_provider/accepter（前置自动注册 radium 端口）")
    check(machine_ok, "29 台加工机器带 redstoneflux_accepter（前置自动注册 radium 端口）")

    print()
    print("== 2. 探测与注册（真实 Radium TransferService）")
    if not os.path.isdir(RADIUM_PACK):
        print("  SKIP 缺少参考目录 %s" % RADIUM_PACK)
        return 0
    TransferService, FRAME_CAPACITY, IO_INPUT, IO_OUTPUT, bridge = _attach_stack()
    STATE_OK = 1

    pool = FakePool()
    STATE["pool"] = pool
    STATE["service"] = None
    check(bridge.TryAttach() is False, "Radium 不存在时 TryAttach 返回 False 且不抛错")

    world_names = {}
    loaded = lambda dim, pos: (dim, tuple(pos)) in world_names
    block_name = lambda dim, pos: world_names.get((dim, tuple(pos)))
    service = TransferService(loaded, block_name)
    STATE["service"] = service

    Controller = _make_controller_module(FRAME_CAPACITY, STATE_OK)
    in_pos = (0, 1, 0, 0)
    out_pos = (0, 2, 0, 0)
    world_names[(0, in_pos[1:])] = IO_INPUT
    world_names[(0, out_pos[1:])] = IO_OUTPUT

    controller = Controller(3)
    in_machine = FakePort(IO_INPUT, in_pos, controller)
    out_machine = FakePort(IO_OUTPUT, out_pos, controller)
    pool.machines[(0, in_pos[1:])] = in_machine
    pool.machines[(0, out_pos[1:])] = out_machine

    check(bridge.TryAttach() is True, "Radium 就绪后 TryAttach 成功")
    check(bridge._api is service, "bridge 持有的 api 即 Radium transfer 组件")
    rev = service.get_provider_revision(service.ENERGY)
    check(rev >= 2, "radium:energy provider 版本已推进（%s）" % rev)

    in_port = service.query(service.ENERGY, 0, in_pos[1:], 2)
    out_port = service.query(service.ENERGY, 0, out_pos[1:], 2)
    check(in_port is not None and out_port is not None, "两个接口都能被 radium 查询到")
    if in_port is None or out_port is None:
        return 1
    check(in_port.storage_ids == out_port.storage_ids,
          "输入口与输出口共享同一 storage（Radium 不会自充）")
    check(in_port.get_capacity() == 3 * FRAME_CAPACITY, "容量 = 框架数 × 单框架容量")
    check(in_port.get_amount() == 0, "初始电量 0")

    print()
    print("== 3. 输入口：只能进电，提交后镜像/框架/落盘/统计一致")
    source = service.create_energy_storage(1000, 1000)
    with service.open_transaction() as tx:
        moved = service.distribute_energy(source, (in_port,), 400, tx)
        tx.commit()
    check(moved == 400, "distribute_energy 送入 400（实际 %s）" % moved)
    check(source.get_amount() == 600, "源端扣减 400")
    check(controller._total_cache == 400, "控制器镜像总量 +400")
    check(sum(controller._rf_cache.values()) == 400, "框架缓存合计 400")
    check(sum(controller.bdata.values()) == 400, "已落盘到框架方块实体")
    check(controller._input_sum == 400, "输入统计 +400")
    check(controller._dirty, "标记聚合值待同步")

    # 同控制器输出口抽给输入口（自己充自己）必须不搬运
    with service.open_transaction() as tx:
        moved_self = service.distribute_energy(out_port, (in_port,), 100, tx)
        tx.commit()
    check(moved_self == 0 and controller._total_cache == 400, "输出口不会给同控制器输入口充电")

    print()
    print("== 4. 输出口：只能出电；输入口不能出电")
    target = service.create_energy_storage(1000, 0)
    with service.open_transaction() as tx:
        moved_out = service.distribute_energy(out_port, (target,), 150, tx)
        tx.commit()
    check(moved_out == 150, "输出口放出 150")
    check(target.get_amount() == 150, "目标端收到 150")
    check(controller._total_cache == 250, "控制器镜像总量 -150")
    check(sum(controller._rf_cache.values()) == 250, "框架缓存合计 250")
    check(sum(controller.bdata.values()) == 250, "落盘合计 250")
    check(controller._output_sum == 150, "输出统计 +150")

    # 输入口不能作为 extract 源、输出口不能作为 insert 目标
    with service.open_transaction() as tx:
        from_input = service.distribute_energy(in_port, (target,), 50, tx)
        tx.commit()
    check(from_input == 0 and controller._total_cache == 250, "输入口不能抽电")
    with service.open_transaction() as tx:
        to_output = service.distribute_energy(target, (out_port,), 50, tx)
        tx.commit()
    check(to_output == 0 and controller._total_cache == 250 and target.get_amount() == 150,
          "输出口不能进电")

    print()
    print("== 5. 事务中止 / 提交守卫失败不留下变化")
    with service.open_transaction() as tx:
        staged = service.distribute_energy(out_port, (target,), 100, tx)
    check(staged == 100, "未提交事务内暂存 100")
    check(controller._total_cache == 250 and target.get_amount() == 150
          and sum(controller._rf_cache.values()) == 250,
          "abort 后控制器/框架/目标端均未变化")

    failed = False
    try:
        with service.open_transaction() as tx:
            service.distribute_energy(out_port, (target,), 50, tx)
            # 事务内用旧端点路径改了控制器总量 -> 提交时 Cell 校验失败
            controller.AddPower(7)
            tx.commit()
    except service.TransactionError:
        failed = True
    check(failed, "提交守卫检测到并发改动并抛 TransactionError")
    check(controller._total_cache == 257 and sum(controller._rf_cache.values()) == 257,
          "提交失败后控制器/框架镜像保持旧端点写入后的 257（未被事务改写）")
    controller.FlushFrames()
    check(sum(controller.bdata.values()) == 257, "旧端点改动随 tick 落盘后为 257")
    check(target.get_amount() == 150, "提交失败后目标端未收到电")

    print()
    print("== 6. 开关 / 绑定 / 结构状态失效时不再是端点")
    in_machine.io_enabled = False
    check(service.query(service.ENERGY, 0, in_pos[1:], 2) is None, "输入口关闭后 query 返回 None")
    in_machine.io_enabled = True
    check(service.query(service.ENERGY, 0, in_pos[1:], 2) is not None, "重新开启后恢复端点")
    out_machine._controller = None
    check(service.query(service.ENERGY, 0, out_pos[1:], 2) is None, "未绑定控制器时返回 None")
    out_machine._controller = controller
    controller._current = False
    check(service.query(service.ENERGY, 0, out_pos[1:], 2) is None, "控制器不是当前实例时返回 None")
    controller._current = True
    controller._state = 0  # 结构失效
    with service.open_transaction() as tx:
        dead = service.distribute_energy(out_port, (target,), 50, tx)
        tx.commit()
    check(dead == 0, "结构失效时输出口为空操作")
    controller._state = STATE_OK

    print()
    print("== 7. 输入上限扣减在途预留，不挤占旧端点退回空间")
    c2 = Controller(1)
    in2 = FakePort(IO_INPUT, (0, 5, 0, 0), c2)
    pool.machines[(0, (5, 0, 0))] = in2
    world_names[(0, (5, 0, 0))] = IO_INPUT
    # 几乎装满：单框架只余 500，另有 300 在途预留
    c2._fill_frames(FRAME_CAPACITY - 500, c2._frame_positions, c2._rf_cache)
    c2._total_cache = FRAME_CAPACITY - 500
    c2._reserved = 300
    in2_port = service.query(service.ENERGY, 0, (5, 0, 0), 0)
    check(in2_port is not None, "新控制器输入口可查询")
    src2 = service.create_energy_storage(1000, 1000)
    with service.open_transaction() as tx:
        moved2 = service.distribute_energy(src2, (in2_port,), 1000, tx)
        tx.commit()
    check(moved2 == 200, "只接受 500-300=200（实际 %s）" % moved2)
    check(c2._total_cache == FRAME_CAPACITY - 300, "总量停在容量 - 预留")
    check(c2._reserved == 300, "在途预留未被挤占")
    c2._reserved = 0
    c2.SettleExtract(300, 0)
    check(c2._total_cache == FRAME_CAPACITY, "旧端点退回 300 后正好装满（无丢失）")

    print()
    if FAILS:
        print("FAILED: %d 项" % len(FAILS))
        for line in FAILS:
            print("  - %s" % line)
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
