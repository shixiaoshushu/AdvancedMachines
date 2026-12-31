# coding=utf-8
"""升级机器 / 产线机器的配方表与储电容量，两端共用。

为什么每台机器要有自己的一套配方表
------------------------------------
MiniJEI 的配方索引是本地数据，一条配方属于哪台机器完全由它的
``recipe_icon_id`` 决定（见 client/ui/recipe_checker/action.py）。如果升级机器
直接沿用前置的配方集合，那么：

    * 点机器界面上的"配方"按钮，弹出的是基础机器的表（所以会"跳到别的机器"）；
    * 其他附属用 ``NamedCollection(<机器 id>)`` 也只会拿到基础机器那一份。

所以这里给每台升级机器建一张独立的 ``RecipesCollection``：

    collection_name == 方块 identifier
    每条配方换成该等级的专属子类，recipe_icon_id == 方块 identifier

配方本体是前置配方对象的深拷贝：数量、耗电按倍率放大，耗时不变，
于是吞吐随等级线性上升。深拷贝保证基础机器那一份永远不会被改到。

两端必须各构造一次：服务端拿它结算，客户端拿它渲染 MiniJEI。
两边的构造逻辑只写在这一处，避免数量对不上。
"""
from copy import deepcopy

from advmachines_scripts.advmachines.common.machine_slots import TiersFor
from advmachines_scripts.advmachines.common.modules import RequireModule
from advmachines_scripts.advmachines.common.tiers import (
    TIER_MULTIPLIER,
    block_name,
)

ST_DEF = "skybluetech_scripts.skybluetech.common.machinery_def."
ST_MINI_JEI_CORE = "skybluetech_scripts.skybluetech.common.mini_jei.core"

# ------------------------------------------------------------------ 机器定义
# 键 = tiers.MACHINES 里的机器键
#   cn       中文名，MiniJEI 分组标题与界面标题用
#   module   前置配方定义模块（相对 ST_DEF）
#   attrs    配方集合属性名；第一条是默认集合。红石炉不走配方表，留空
#   capacity 前置的储电常量名（用来算基础容量）
MACHINE_DEFS = {
    "macerator": {
        "cn": "磨粉机",
        "module": "macerator",
        "attrs": ("recipes",),
        "capacity": "STORE_RF_MAX",
    },
    "alloy_furnace": {
        "cn": "合金炉",
        "module": "alloy_furnace",
        "attrs": ("recipes",),
        "capacity": "RF_MAX",
    },
    "redstone_furnace": {
        "cn": "红石炉",
        "module": "redstone_furnace",
        "attrs": (),  # 直读原版熔炉配方，没有配方表
        "capacity": "STORE_RF_MAX",
    },
    "magma_furnace": {
        "cn": "熔岩炉",
        "module": "magma_furnace",
        # 装了岩浆工厂升级卡会切到第二套表，两套都要放大
        "attrs": ("recipes", "magma_factory_recipes"),
        "capacity": "STORE_RF_MAX",
    },
    "freezer": {
        "cn": "冷冻机",
        "module": "freezer",
        "attrs": ("recipes",),
        "capacity": "STORE_RF_MAX",
    },
    # ---- 补充机器（各只做一个「进阶」档，见 machine_slots.SINGLE_TIER）
    "fluid_condenser": {
        "cn": "流体冷却机",
        "module": "fluid_condenser",
        "attrs": ("recipes",),
        "capacity": "STORE_RF_MAX",
    },
    "compressor": {
        "cn": "压缩机",
        "module": "compressor",
        "attrs": ("recipes",),
        "capacity": "STORE_RF_MAX",
    },
    "magma_centrifuge": {
        "cn": "高热流体离心机",
        "module": "magma_centrifuge",
        "attrs": ("recipes",),
        "capacity": "STORE_RF_MAX",
    },
}

TIER_CN = {
    "advanced": "进阶",
    "elite": "高级",
    "specialized": "专精",
}

# 原版加工台组装配方使用的三条产线
# (机器键, 中文名, 输入 [(物品, 数量)], 产出物品, 每次耗电, 加工秒数)
LINE_DEFS = (
    (
        "frame_presser",
        "框架铸压机",
        (("skybluetech:steel_ingot", 6),),
        "advmachines:upgrade_frame",
        300,
        10,
    ),
    (
        "alloy_infuser",
        "合金渗透炉",
        (("advmachines:upgrade_frame", 1), ("skybluetech:bronze_ingot", 6)),
        "advmachines:upgrade_frame_infused",
        600,
        14,
    ),
    (
        "precision_etcher",
        "精密蚀刻机",
        (
            ("advmachines:upgrade_frame_infused", 1),
            ("minecraft:gold_ingot", 4),
            ("minecraft:redstone", 8),
        ),
        "advmachines:upgrade_core_elite",
        1200,
        18,
    ),
    (
        "singularity_compressor",
        "奇点压缩室",
        (
            ("advmachines:upgrade_core_elite", 1),
            ("minecraft:netherite_scrap", 3),
        ),
        "advmachines:upgrade_core_singularity",
        2400,
        24,
    ),
    (
        "quantum_assembler",
        "量子装配台",
        (
            ("advmachines:upgrade_core_singularity", 1),
            ("minecraft:diamond", 4),
            ("skybluetech:light_skyblue_ingot", 3),
        ),
        "advmachines:upgrade_module",
        3600,
        30,
    ),
)

# ------------------------------------------------------------------ 储电容量
# 前置基础机器 8800 RF，电耗是"每 tick 扣 running_power"，
# 也就是容量 ÷ 电耗 = 可续航的 tick 数。只把容量乘倍率，
# 续航 tick 数原地不动（例如熔岩炉 180 RF/t 时只有 48 tick），
# 电网抖动一下就会因为 PowerEnough 失败而停机。所以在倍率之外再留一段缓冲，
# 并把"满负荷续航"作为下限。
CAPACITY_BUFFER = 8
CAPACITY_MIN_TICKS = 200

# 产线机器的电耗是每 tick 几百到几千 RF，按满负荷续航给容量
LINE_CAPACITY_MIN_TICKS = 200
LINE_CAPACITY_FLOOR = 20000

_collections = {}  # type: dict[str, dict[str, object]]
"block_name -> {配方集合属性名: RecipesCollection}"

_recipe_classes = {}  # type: dict[str, dict[str, type]]
"block_name -> {配方集合属性名: 配方子类}"

_capacities = {}  # type: dict[str, int]
"block_name -> 储电上限"

_built = False

_subclass_cache = {}  # type: dict[tuple, type]
"(前置配方类名, 标签, 方块 id) -> 机器专属配方子类"

# 已经同步过的源配方签名：{(block_name, attr): set[sig]}
# 第三方附属（如「更多电力」）会在前置的 recipes 集合里追加配方，
# 那些配方往往出现在我们 BuildAll 之后，需要靠这张表找出"新增的"。
_source_sigs = {}


class UnregisteredCollection(object):
    """只在内存里分组的配方视图，不写 MiniJEI 全局索引。

    冷冻机切模式时要重新取"当前模式的那一条"，而 RecipesCollection 的构造函数
    会把同名集合登记进全局表、把配方塞进全局索引；模式子集既不需要被 MiniJEI
    收录（整张表已经登记过），也不该污染索引，所以单独给一个轻量实现。
    """

    def __init__(self, collection_name, *recipes):
        # type: (str, object) -> None
        self.collection_name = collection_name
        self._recipes = list(recipes)

    def list(self):
        return self._recipes[:]

    def __getitem__(self, index):
        return self._recipes[index]

    def __iter__(self):
        return iter(self._recipes)

    def __len__(self):
        return len(self._recipes)


# ------------------------------------------------------------------ 配方放大
def _scale_slots(slots, mult, seen):
    """{category: {slot: element}}"""
    if not slots:
        return
    for slot_map in slots.values():
        for element in slot_map.values():
            _scale_element(element, mult, seen)


def _scale_groups(groups, mult, seen):
    """{category: {(slot, ...): [element, ...]}}"""
    if not groups:
        return
    for slot_map in groups.values():
        for elements in slot_map.values():
            for element in elements:
                _scale_element(element, mult, seen)


def _scale_element(element, mult, seen):
    if element is None or id(element) in seen:
        return
    seen.add(id(element))
    element.count = element.count * mult


def _canon(node):
    # type: (object) -> object
    """把 Marshal 出来的结构转成可比较的稳定形态（字典按 key 排序）。"""
    if isinstance(node, dict):
        return tuple(
            sorted(
                ((str(k), _canon(v)) for k, v in node.items()),
                key=lambda item: item[0],
            )
        )
    if isinstance(node, (list, tuple)):
        return tuple(_canon(v) for v in node)
    if isinstance(node, (int, float, str, bool)) or node is None:
        return node
    return str(node)


def _recipe_sig(recipe):
    # type: (object) -> tuple
    """配方签名：类名 + Marshal 结果。

    Marshal 是前置配方的标准序列化（数量、槽位、耗电都在里面），
    比逐字段猜属性名可靠 —— 各机器配方类的字段名并不统一
    （AlloyFurnaceRecipe 用 item_inputs，MaceratorRecipe 用别的）。
    """
    try:
        data = _canon(recipe.Marshal())
    except Exception:
        data = _canon(getattr(recipe, "__dict__", {}))
    return (recipe.__class__.__name__, data)


def _remember_source(block_id, attr, recipe):
    # type: (str, str, object) -> None
    _source_sigs.setdefault((block_id, attr), set()).add(_recipe_sig(recipe))


def _scale_recipe(recipe, mult):
    """深拷贝一条配方并放大消耗 / 产出 / 耗电。"""
    scaled = deepcopy(recipe)
    seen = set()
    _scale_slots(getattr(scaled, "inputs", None), mult, seen)
    _scale_slots(getattr(scaled, "outputs", None), mult, seen)
    _scale_groups(getattr(scaled, "inputs_unordered", None), mult, seen)
    _scale_groups(getattr(scaled, "outputs_unordered", None), mult, seen)
    # 处理 N 份自然要付 N 份电；耗时不放大，所以吞吐是 N 倍。
    if hasattr(scaled, "power_cost"):
        scaled.power_cost = int(scaled.power_cost) * mult
    # 部分配方类把数量另存成字段（Marshal / 界面用），一并同步，
    # 免得界面显示的还是 1 份。
    # 各配方类把数量/体积另存成标量字段并在 Marshal 里直接输出（例如
    # 流体冷却机的 input_fluid_volume / output_item_count、高热流体离心机的
    # input_volume）。只放大 inputs/outputs 里的元素不够，这里一并乘倍率；
    # 少数配方类是对象共享（dict/list 镜像），元素已在上面被放大，这里跳过。
    # 2026-12 新版前置把这些字段改成了只读 @property（从 inputs/outputs 推导），
    # 已经随上面的元素一起放大；若还 setattr 会直接抛 AttributeError:
    # "property 'output_count' has no setter"，让 BuildAll 在第一条配方就失败。
    # 因此只处理仍然真实存成实例属性的旧式配方类（attr in __dict__ 且不是 property）。
    for attr in (
        "output_count",
        "output_volume",
        "input_volume",
        "input_count",
        "input_fluid_volume",
        "output_fluid_volume",
        "output_item_count",
    ):
        if isinstance(getattr(type(scaled), attr, None), property):
            continue
        values = getattr(scaled, "__dict__", None)
        if not values or attr not in values:
            continue
        value = values[attr]
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            setattr(scaled, attr, value * mult)
    return scaled


def _peak_power(recipes):
    peak = 0
    for recipe in recipes or ():
        peak = max(peak, int(getattr(recipe, "power_cost", 0) or 0))
    return peak


def _tier_capacity(machine_key, mult, recipes):
    # type: (str, int, object) -> int
    base_module = RequireModule(ST_DEF + MACHINE_DEFS[machine_key]["module"])
    base_cap = int(getattr(base_module, MACHINE_DEFS[machine_key]["capacity"], 0) or 0)
    cap = base_cap * mult * CAPACITY_BUFFER
    peak = _peak_power(recipes)
    if peak:
        cap = max(cap, peak * CAPACITY_MIN_TICKS)
    return cap


def _line_capacity(power):
    return max(LINE_CAPACITY_FLOOR, int(power) * LINE_CAPACITY_MIN_TICKS)


# ------------------------------------------------------------------ 配方子类
def _recipe_subclass(base_cls, label, block_id):
    """机器专属配方子类：只改 recipe_icon_id。

    同一台机器的整张表共用一个子类（MiniJEI 的渲染器挂在类上），
    所以按 (前置类, 标签, 方块) 缓存，避免每条配方都造一个新类型。
    """
    key = (base_cls.__name__, label, block_id)
    cached = _subclass_cache.get(key)
    if cached is not None:
        return cached
    name = "Adv%s%sRecipe" % (
        base_cls.__name__.replace("Recipe", ""),
        label.title().replace("_", ""),
    )
    cls = type(str(name), (base_cls,), {"recipe_icon_id": block_id})
    _subclass_cache[key] = cls
    return cls


def _build_freezer_collection(core, name, mapping):
    """冷冻机的集合带 recipes_mapping，界面靠它取各模式的产物图标。"""
    collection = core.RecipesCollection(name, *mapping.values())
    collection.recipes_mapping = mapping
    return collection


def BuildAll():
    # type: () -> None
    """两端各调用一次：构造全部升级机器 / 产线机器的配方表与容量。"""
    global _built
    if _built:
        return
    _built = True

    core = RequireModule(ST_MINI_JEI_CORE)
    # gen_preset_recipe 产出的就是合金炉配方类实例（自带 MiniJEI 渲染器），
    # 裸 MachineRecipe 没有渲染器，配方页会直接报错。
    gen_alloy_recipe = RequireModule(ST_DEF + "alloy_furnace").gen_preset_recipe

    for machine_key, defs in MACHINE_DEFS.items():
        if not defs["attrs"]:
            # 红石炉没有配方表，只需要容量
            for tier in TiersFor(machine_key):
                mult = TIER_MULTIPLIER[tier]
                _capacities[block_name(machine_key, tier)] = _tier_capacity(
                    machine_key, mult, None
                )
            continue

        module = RequireModule(ST_DEF + defs["module"])
        for tier in TiersFor(machine_key):
            mult = TIER_MULTIPLIER[tier]
            block_id = block_name(machine_key, tier)
            per_attr = {}
            classes = {}
            main_recipes = None

            for attr_index, attr in enumerate(defs["attrs"]):
                source = getattr(module, attr)
                # 一台机器可能有第二套表（熔岩炉的岩浆工厂），集合名加后缀，
                # 否则后建的那套会把主表在同名登记里顶掉。
                collection_name = block_id if attr_index == 0 else block_id + "." + attr
                if machine_key == "freezer":
                    mapping = {}
                    for index, recipe in source.recipes_mapping.items():
                        _remember_source(block_id, attr, recipe)
                        scaled = _scale_recipe(recipe, mult)
                        scaled.__class__ = _recipe_subclass(
                            recipe.__class__, tier, block_id
                        )
                        mapping[index] = scaled
                    collection = _build_freezer_collection(core, block_id, mapping)
                    classes[attr] = list(mapping.values())[0].__class__
                    per_attr[attr] = collection
                    if main_recipes is None:
                        main_recipes = list(mapping.values())
                else:
                    scaled_recipes = []
                    for recipe in source:
                        _remember_source(block_id, attr, recipe)
                        scaled = _scale_recipe(recipe, mult)
                        scaled.__class__ = _recipe_subclass(
                            recipe.__class__, tier, block_id
                        )
                        scaled_recipes.append(scaled)
                    per_attr[attr] = core.RecipesCollection(
                        collection_name, *scaled_recipes
                    )
                    classes[attr] = (
                        scaled_recipes[0].__class__ if scaled_recipes else None
                    )
                    if main_recipes is None:
                        main_recipes = scaled_recipes

            _collections[block_id] = per_attr
            _recipe_classes[block_id] = classes
            _capacities[block_id] = _tier_capacity(machine_key, mult, main_recipes)

    # 产线机器：一个方块一套配方，同样独立成集。
    # 用合金炉的配方类（无序四格输入 + 槽 4 产出），产线机器的槽位就是这一套，
    # 而且它自带 MiniJEI 渲染器，裸 MachineRecipe 没有渲染器会被配方页拒收。
    for machine_key, cn, inputs, output_id, power, seconds in LINE_DEFS:
        block_id = "advmachines:line_%s" % machine_key
        item_inputs = {}
        for slot, pair in enumerate(inputs):
            item_inputs[slot] = core.Input(pair[0], pair[1])
        make_recipe = gen_alloy_recipe(power, int(20 * seconds))
        recipe = make_recipe(item_inputs, {4: core.Output(output_id, 1)})
        # 换成产线机器自己的配方子类，MiniJEI 才会把这张表归到它名下，
        # 而不是并进基础合金炉
        recipe.__class__ = _recipe_subclass(recipe.__class__, machine_key, block_id)
        collection = core.RecipesCollection(block_id, recipe)
        _collections[block_id] = {"recipes": collection}
        _recipe_classes[block_id] = {"recipes": recipe.__class__}
        _capacities[block_id] = _line_capacity(power)


# ------------------------------------------------------------------ 增量同步
def SyncExternal():
    # type: () -> list[tuple[str, str, type]]
    """把前置集合里"BuildAll 之后新增"的配方补进各档集合。

    场景：其他附属（「更多电力」等）在前置的 ``machinery_def.<机器>.recipes``
    里 add_recipe。如果它比我们晚初始化，BuildAll 深拷贝时那条配方还不存在。
    这里按 Marshal 签名做差集，只补没见过的，幂等。

    Returns:
        [(block_id, attr, recipe_cls)] —— 新补进来的配方类（客户端要补渲染器）
    """
    BuildAll()

    added = []
    for machine_key, defs in MACHINE_DEFS.items():
        attrs = defs["attrs"]
        if not attrs:
            continue
        module = RequireModule(ST_DEF + defs["module"])
        for tier in TiersFor(machine_key):
            mult = TIER_MULTIPLIER[tier]
            block_id = block_name(machine_key, tier)
            per_attr = _collections.get(block_id)
            if not per_attr:
                continue
            for attr in attrs:
                source = getattr(module, attr, None)
                collection = per_attr.get(attr)
                if source is None or collection is None:
                    continue
                known = _source_sigs.setdefault((block_id, attr), set())
                if machine_key == "freezer":
                    entries = list(
                        getattr(source, "recipes_mapping", {}).items()
                    )
                else:
                    try:
                        entries = [(None, recipe) for recipe in source]
                    except TypeError:
                        continue
                for index, recipe in entries:
                    sig = _recipe_sig(recipe)
                    if sig in known:
                        continue
                    scaled = _scale_recipe(recipe, mult)
                    cls = _recipe_subclass(recipe.__class__, tier, block_id)
                    if cls is None:
                        continue
                    scaled.__class__ = cls
                    if machine_key == "freezer" and index is not None:
                        mapping = getattr(collection, "recipes_mapping", None)
                        if mapping is not None:
                            mapping[index] = scaled
                    collection.add_recipe(scaled)
                    _recipe_classes[block_id][attr] = cls
                    known.add(sig)
                    added.append((block_id, attr, cls))
    return added


# ------------------------------------------------------------------ 查询接口
def GetCollections(block_id):
    # type: (str) -> dict[str, object]
    """该方块的配方集合（键为前置属性名，第一条是默认集合）。"""
    BuildAll()
    return _collections.get(block_id) or {}


def GetCollection(block_id, attr="recipes"):
    # type: (str, str) -> object | None
    return GetCollections(block_id).get(attr)


def GetRecipeClasses(block_id):
    # type: (str) -> dict[str, type]
    BuildAll()
    return _recipe_classes.get(block_id) or {}


def GetCapacity(block_id):
    # type: (str) -> int
    BuildAll()
    return _capacities.get(block_id, 0)


def AllBlockIds():
    # type: () -> list[str]
    """本模组所有受管理的方块（含红石炉这种没有配方表的）。"""
    BuildAll()
    ids = set(_collections) | set(_capacities)
    return sorted(ids)


def IsManagedBlock(block_id):
    # type: (str) -> bool
    BuildAll()
    return block_id in _collections or block_id in _capacities


def DisplayName(block_id):
    # type: (str) -> str
    """进阶磨粉机 这样的中文名，供 MiniJEI 分组标题用。"""
    for machine_key, defs in MACHINE_DEFS.items():
        for tier in TiersFor(machine_key):
            if block_name(machine_key, tier) == block_id:
                return TIER_CN[tier] + defs["cn"]
    for machine_key, cn, _inputs, _output, _power, _seconds in LINE_DEFS:
        if "advmachines:line_%s" % machine_key == block_id:
            return cn
    return block_id


def TierOf(block_id):
    # type: (str) -> tuple[str, str] | tuple[None, None]
    """(机器键, 等级)，产线机器等级返回 None。"""
    for machine_key in MACHINE_DEFS:
        for tier in TiersFor(machine_key):
            if block_name(machine_key, tier) == block_id:
                return machine_key, tier
    return None, None
