# coding=utf-8
"""15 台升级机器的注册。

做法：继承前置的具体机器类，只改三件事——
    1. block_name 换成 advmachines:<机器>_<等级>
    2. recipes 换成该等级的独立配方集合（见 common/machine_recipes.py）
    3. store_rf_max 换成该等级的储电上限

不重写结算逻辑，槽位、流体、升级卡、动画、进度同步全部沿用前置实现，
这是"UI 表现和基础机器一样"最省事也最不容易出错的做法。

例外：
    红石炉不读配方表（直接查原版熔炉配方），必须覆写结算，
    否则一次只会吃 1 个。
    熔岩炉的升级卡、冷冻机的模式切换会重置 recipes，切换后必须换成放大版。
"""
from advmachines_scripts.advmachines.common.log import log_error, log_info
from advmachines_scripts.advmachines.common.machine_recipes import (
    GetCapacity,
    GetCollection,
    GetCollections,
)
from advmachines_scripts.advmachines.common import machine_slots
from advmachines_scripts.advmachines.common.modules import RequireModule
from advmachines_scripts.advmachines.common.tiers import (
    MACHINES,
    TIER_MULTIPLIER,
    block_name,
)

# 机器注册表在服务端导出里；common.export.machinery 没有 RegisterMachine，
# 那是给两端共用的常量和流体槽类型，不能拿来注册。
ST_SERVER_EXPORT_MACHINERY = (
    "skybluetech_scripts.skybluetech.server.export.machinery"
)
ST_COMMON_EXPORT_MACHINERY = (
    "skybluetech_scripts.skybluetech.common.export.machinery"
)
ST_DEF = "skybluetech_scripts.skybluetech.common.machinery_def."
ST_TD_DEFINE = "skybluetech_scripts.tooldelta.define"
ST_SLOT_READS = (
    "skybluetech_scripts.skybluetech.server.machinery.basic.slot_reads"
)
ST_MINI_JEI_CORE = "skybluetech_scripts.skybluetech.common.mini_jei.core"

# 兜底容量：拿不到物品的 maxStackSize 时按 64 算（加工产物都是材料）
DEFAULT_STACK = 64

_registered = []
_inited = False


def _new_class(base, tier, attrs, extra_name=""):
    # type: (type, str, dict, str) -> type
    name = "%s%s%s" % (base.__name__, tier.capitalize(), extra_name)
    return type(str(name), (base,), attrs)


# ---------------------------------------------------------------- 产物平分
def _stack_limit(Item, item_id):
    # type: (type, str) -> int
    """单个格子的堆叠上限。取不到就按 64。"""
    try:
        info = Item(item_id, 0, 1).GetBasicInfo()
        value = int(getattr(info, "maxStackSize", 0) or 0)
    except Exception:
        value = 0
    return value if value > 0 else DEFAULT_STACK


def _balanced_outputs(machine, recipe, reads, Item, CategoryType):
    """把产物按单格堆叠上限平分到本机的输出槽。

    前置的 ``plan_item_outputs`` 走最大流，本身也能拆，但它依赖
    ``Item(...).GetBasicInfo().maxStackSize``；第三方物品取不到时会被当成 1 格，
    于是"产物 192、槽位够"也判失败（表现为误报输出已满）。
    这里用同一套规则重算一遍，作为前置分配失败时的兜底。

    Returns:
        list[dict[int, int]] 与 ``plan.outputs[ITEM]`` 一一对应；放不下返回 None
    """
    plan = reads.plan_for(recipe)
    entries = plan.outputs.get(CategoryType.ITEM, ())
    if not entries:
        return []

    slots = list(machine.item_output_slots)
    current = reads.outputs()
    free = {}
    owner = {}
    for slot in slots:
        item = current.get(slot)
        if item is None:
            owner[slot] = None
            free[slot] = None          # 空槽容量取决于要放进去的产物
        else:
            owner[slot] = item.id
            free[slot] = max(0, _stack_limit(Item, item.id) - item.count)

    allocations = []
    for _slots, element in entries:
        if getattr(element, "prob", 1) <= 0 or int(element.count) <= 0:
            allocations.append({})
            continue
        need = int(element.count)
        limit = _stack_limit(Item, element.id)
        part = {}
        for slot in slots:
            if need <= 0:
                break
            if owner[slot] not in (None, element.id):
                continue
            cap = free[slot]
            if cap is None:
                cap = limit
            if cap <= 0:
                continue
            take = min(cap, need)
            part[slot] = take
            free[slot] = cap - take
            owner[slot] = element.id
            need -= take
        if need > 0:
            return None
        allocations.append(part)
    return allocations


def _wrap_can_output(base_can_output, plan_outputs, SlotReads):
    def can_output(self, recipe, slot_reads=None):
        if base_can_output(self, recipe, slot_reads):
            return True
        if not getattr(self, "process_item", False):
            return False
        # 流体那侧仍以前置为准，别把"流体出口满了"误判成物品问题
        if getattr(self, "process_fluid", False) and getattr(
            self, "fluid_output_slots", ()
        ):
            reads = slot_reads or SlotReads(self)
            if reads.allocate_fluid_outputs(recipe) is None:
                return False
        reads = slot_reads or SlotReads(self)
        return plan_outputs(self, recipe, reads) is not None

    return can_output


def _wrap_apply_recipe(base_apply, plan_outputs, SlotReads):
    def _apply_recipe(
        self, recipe, consume_inputs=True, produce_outputs=True, slot_reads=None
    ):
        if not produce_outputs or not getattr(self, "process_item", False):
            return base_apply(
                self, recipe,
                consume_inputs=consume_inputs,
                produce_outputs=produce_outputs,
                slot_reads=slot_reads,
            )
        reads = slot_reads or SlotReads(self)
        if reads.allocate_outputs(recipe) is None:
            custom = plan_outputs(self, recipe, reads)
            if custom is not None:
                # 前置 _apply_recipe 会复用这份缓存，于是走我们的平分结果
                reads._item_outputs = custom
        return base_apply(
            self, recipe,
            consume_inputs=consume_inputs,
            produce_outputs=produce_outputs,
            slot_reads=reads,
        )

    return _apply_recipe


# ---------------------------------------------------------------- 各类构建
# 流体槽容量按档位倍率放大（进阶 2x / 高级 3x / 专精 4x）：输入侧要放得下放大后的
# 配方输入量，输出侧同理（如流体冷却机 2x 熔岩配方需要 2000 容量；离心机 7 个槽全放大）。
# 前置单流体槽（容量写在模块常量 MAX_FLUID_VOLUME 上）的机器。
#   freezer —— 只有 1 个输入流体槽（槽位 0），原版 1000
# 以及多流体槽（容量表写在 FLUID_SLOT_MAX_VOLUMES 上）的机器：
#   magma_centrifuge —— 1 进 6 共 7 个槽
# 这些机器的流体槽容量都要随档位倍率放大，否则三档容量相同（冷冻机曾经的缺陷）。
_SINGLE_FLUID_TANK = ("fluid_condenser", "freezer")
_MULTI_FLUID_TANK = ("magma_centrifuge",)


def _fluid_slot_volumes(machine, module, tier):
    # type: (str, object, str) -> dict | None
    """按档位倍率放大的流体槽容量表；非流体机器返回 None（不改前置继承的默认值）。"""
    if machine in _SINGLE_FLUID_TANK:
        base = {0: getattr(module, "MAX_FLUID_VOLUME", 0)}
    elif machine in _MULTI_FLUID_TANK:
        base = dict(getattr(module, "FLUID_SLOT_MAX_VOLUMES", {}) or {})
    else:
        return None
    base = dict((slot, vol) for slot, vol in base.items() if vol)
    if not base:
        return None
    scale = float(TIER_MULTIPLIER[tier])
    return dict(
        (slot, float(vol) * scale) for slot, vol in base.items()
    )


def _build_plain(base, machine, tier, module):
    """磨粉机 / 合金炉 / 压缩机 / 流体冷却机 / 高热流体离心机：
    类属性 recipes 换成独立集合；流体机器同时翻倍流体槽容量。"""
    block_id = block_name(machine, tier)
    attrs = {
        "block_name": block_id,
        "tier_multiplier": TIER_MULTIPLIER[tier],
        "store_rf_max": GetCapacity(block_id),
        "recipes": GetCollection(block_id),
    }
    volumes = _fluid_slot_volumes(machine, module, tier)
    if volumes is not None:
        attrs["fluid_slot_max_volumes"] = volumes
    return _new_class(base, tier, attrs)


def _build_upgrader(base, machine, tier):
    """熔岩炉：UpdateUpgraders 会切成另一套配方，切完要换成放大版那一套。"""
    block_id = block_name(machine, tier)
    collections = GetCollections(block_id)
    magma_factory = RequireModule(ST_COMMON_EXPORT_MACHINERY).Upgraders.SPEC_MAGMA_FACTORY

    def UpdateUpgraders(self, upgraders):
        base.UpdateUpgraders(self, upgraders)
        self.recipes = (
            collections["magma_factory_recipes"]
            if self.HasUpgrader(magma_factory)
            else collections["recipes"]
        )
        self.recheck_recipe()

    # 熔岩炉是唯一有**流体输出**槽的机器：出口容量翻倍（4000 -> 8000）。
    # 容量在 MultiFluidContainer.__init__ 里按 fluid_slot_max_volumes 建立，
    # 覆盖类属性即可；存档里超过旧上限的存量不会被截断。
    max_fluid = RequireModule(ST_DEF + "magma_furnace").MAX_FLUID_VOLUME

    attrs = {
        "block_name": block_id,
        "tier_multiplier": TIER_MULTIPLIER[tier],
        "store_rf_max": GetCapacity(block_id),
        "recipes": collections["recipes"],
        "UpdateUpgraders": UpdateUpgraders,
        "fluid_slot_max_volumes": {0: float(max_fluid) * 2.0},
    }
    return _new_class(base, tier, attrs)


def _build_mode(base, machine, tier):
    """冷冻机：set_mode 会按模式重建配方集合，重建时用放大版的对应模式。"""
    block_id = block_name(machine, tier)
    full = GetCollection(block_id)
    mapping = getattr(full, "recipes_mapping", {})

    def set_mode(self, new_mode):
        # type: (int) -> None
        mode_count = len(mapping) or 1
        if new_mode >= mode_count:
            new_mode %= mode_count
        # 只取当前模式那一条，语义与前置一致；但用不写全局索引的视图，
        # 免得每次开关模式都把 MiniJEI 的同名集合顶掉。
        self.recipes = _mode_view(block_id, mapping[new_mode])
        self.recipe_mode = new_mode
        self.start_next()

    attrs = {
        "block_name": block_id,
        "tier_multiplier": TIER_MULTIPLIER[tier],
        "store_rf_max": GetCapacity(block_id),
        "recipes": full,
        "set_mode": set_mode,
    }
    return _new_class(base, tier, attrs)


class _mode_view(object):
    """当前模式的单条配方视图（不注册进 MiniJEI 索引）。"""

    def __init__(self, name, recipe):
        self.collection_name = name
        self._recipes = [recipe]

    def list(self):
        return self._recipes[:]

    def __getitem__(self, index):
        return self._recipes[index]

    def __iter__(self):
        return iter(self._recipes)

    def __len__(self):
        return 1


def _build_redstone(module, base, machine, tier, mult):
    """红石炉：没有配方表，直接按原版熔炉配方结算，这里自己按 N 份加减。

    2026-12 新版前置把红石炉换成了 BatchWorkControl（全局慢速 tick + FinishBatch），
    调用约定变成：
        FinishBatch() -> run_once(recipes) -> 若成功 try_start_next(recipes)
    旧版前置则是每 tick `_redstone_furnace_on_ticking` 里直接调
    `ProcessOnce/run_once/try_start_next`（都不带参数）。
    这里的覆写全部用"可选参数"写法，两版前置都能跑。
    """
    Item = module.Item
    SlotReads = module.SlotReads
    flags = module.flags
    get_output = module.get_furnace_output_by_input

    def ProcessOnce(self):
        item = self.GetSlotItem(0)
        if item is None or item.count < mult:
            # 料不够一整批就不推进，否则会空转耗电
            return False
        return base.ProcessOnce(self)

    # 原版熔炉产物每次固定 1 种，前置只有 1 个输出槽所以写死了槽 1。
    # 本附属输出槽变多，必须自己挑槽：优先堆到同类未满的槽，否则用第一个空槽，
    # 否则不同产物会全部挤在槽 1（多出来的槽就白加了）。
    MAX_STACK = 64  # 作为类属性注入，见 attrs

    def _output_slot_for(self, item_id, count):
        # type: (str, int) -> int | None
        for slot in self.item_output_slots:
            current = self.GetSlotItem(slot)
            if current is None:
                return slot
            if (
                current.newItemName == item_id
                and current.newAuxValue == 0
                and current.count + count <= self.MAX_STACK
            ):
                return slot
        return None

    def _base_try_start_next(self, recipes=None):
        # 新版 base.try_start_next(self, recipes=None)；旧版只有 self 一个参数。
        if recipes is None:
            return base.try_start_next(self)
        try:
            return base.try_start_next(self, recipes)
        except TypeError:
            return base.try_start_next(self)

    def try_start_next(self, recipes=None):
        _base_try_start_next(self, recipes)
        if not self.IsActive():
            return
        input_item = self.GetSlotItem(0)
        if input_item is None or input_item.count < mult:
            self.SetDeactiveFlag(flags.DEACTIVE_FLAG_NO_INPUT)
            return
        expected_output = get_output(input_item.newItemName)
        if expected_output is None:
            return
        if self._output_slot_for(expected_output, mult) is None:
            # 种类数够但容量不够（前置的 CanOutputItems 只判种类）
            self.SetDeactiveFlag(flags.DEACTIVE_FLAG_OUTPUT_FULL)

    def run_once(self, recipes=None):
        # 返回 bool：新版 FinishBatch 只有拿到 True 才会 try_start_next，
        # 旧版调用方不看返回值（默认 None 也不影响旧路径，但这里统一返回）。
        input_item = self.GetSlotItem(0)
        if input_item is None or input_item.count < mult:
            return False
        expected_output = get_output(input_item.newItemName)
        if expected_output is None:
            return False
        slot = self._output_slot_for(expected_output, mult)
        if slot is None:
            return False
        current = self.GetSlotItem(slot)
        reads = SlotReads(self)
        if not reads.call(self.CanOutputItems, [Item(expected_output, 0, mult)]):
            return False
        self.finish_once(input_item, current, expected_output, slot)
        return True

    def finish_once(self, input, output, expected_output, slot=1):
        # 新版基类签名是 finish_once(input, output, expected_output)（固定槽 1）；
        # 本覆写多一个 slot 参数并带默认值，由上面的 run_once 传入自己挑的槽。
        if input is None or input.count < mult:
            return
        input.count -= mult
        self.SetSlotItem(0, input)
        if output is not None:
            output.count += mult
            self.SetSlotItem(slot, output)
        else:
            self.SetSlotItem(slot, Item(expected_output, 0, mult))
        self.FlushOutputSlots([slot])

    attrs = {
        "block_name": block_name(machine, tier),
        "tier_multiplier": mult,
        "store_rf_max": GetCapacity(block_name(machine, tier)),
        "MAX_STACK": MAX_STACK,
        "_output_slot_for": _output_slot_for,
        "_base_try_start_next": _base_try_start_next,
        "ProcessOnce": ProcessOnce,
        "try_start_next": try_start_next,
        "run_once": run_once,
        "finish_once": finish_once,
    }
    return _new_class(base, tier, attrs)


# ---------------------------------------------------------------- 入口
def RegisterAll():
    # type: () -> None
    global _inited
    if _inited:
        return
    _inited = True

    # 注册表在前置机器模块里，必须等前置加载完成后才能取
    machinery_api = RequireModule(ST_SERVER_EXPORT_MACHINERY)
    RegisterMachine = machinery_api.RegisterMachine

    # 产物平分用到的前置对象（只取一次）
    Item = RequireModule(ST_TD_DEFINE).Item
    SlotReads = RequireModule(ST_SLOT_READS).SlotReads
    CategoryType = RequireModule(ST_MINI_JEI_CORE).CategoryType

    def _plan_outputs(machine_obj, recipe, reads):
        return _balanced_outputs(machine_obj, recipe, reads, Item, CategoryType)

    for machine, module_path, cls_name, kind in MACHINES:
        module = RequireModule(module_path)
        base = getattr(module, cls_name)
        for tier in machine_slots.TiersFor(machine):
            mult = TIER_MULTIPLIER[tier]
            try:
                if kind == "recipes":
                    cls = _build_plain(base, machine, tier, module)
                elif kind == "upgrader":
                    cls = _build_upgrader(base, machine, tier)
                elif kind == "mode":
                    cls = _build_mode(base, machine, tier)
                else:
                    cls = _build_redstone(module, base, machine, tier, mult)

                # 输出槽扩容：进阶 +1、高级 +2、专精 +3；升级槽整体后移。
                # 输入槽沿用前置定义（各机器不同），这里只动输出与升级槽起点。
                # 流体槽容量随档位倍率放大（单点注入，各构建分支不必各自处理）。
                # _build_upgrader 的岩浆炉出口 2x 由它自己设定，这里不覆盖它。
                if kind != "redstone":
                    volumes = _fluid_slot_volumes(machine, module, tier)
                    if volumes is not None:
                        cls.fluid_slot_max_volumes = volumes

                slots = machine_slots.SlotsFor(machine, tier)
                cls.item_output_slots = slots["outputs"]
                cls.upgrade_slot_start = slots["upgrade_start"]
                cls.upgrade_slots = slots["upgrade_slots"]

                # 产物总量超过单格上限时按 64 平分到多个输出槽。
                # 红石炉自研结算（ProcessOnce/run_once），不走这里。
                if kind != "redstone":
                    cls.can_output = _wrap_can_output(
                        base.can_output, _plan_outputs, SlotReads
                    )
                    cls._apply_recipe = _wrap_apply_recipe(
                        base._apply_recipe, _plan_outputs, SlotReads
                    )

                RegisterMachine(cls)
            except Exception as error:
                # 单台失败不能拖垮其余机器：注册表里缺一个，其他机器还要能用
                log_error(
                    "machine register failed: %s_%s: %r"
                    % (machine, tier, error)
                )
                continue
            _registered.append(cls)
            log_info(
                "machine registered: %s (x%d, store_rf=%d)",
                cls.block_name,
                mult,
                cls.store_rf_max,
            )

    log_info("machines registered: %d", len(_registered))
