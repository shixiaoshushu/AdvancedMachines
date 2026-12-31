# AdvancedMachines

网易《我的世界》中国版 **《蔚蓝科技》附属**工程（AddOn）。

- 前置：蔚蓝科技（`SkyblueTech`，脚本包 `skybluetech_scripts`），**必须同时启用且版本 ≥ 2.0.0**
  版本不达标（未安装 / 版本过低 / 取不到版本号）时本附属**不初始化任何业务**，
  服务端在聊天栏持续播报红色警报（见 `common/version_check.py`）
- 脚本语言：**Python 2**（ModSDK，非 Python 3）
- 框架：ToolDelta（已复制为本工程本地引用，见 `THIRD_PARTY_NOTICES.md`）
- 命名空间：`advmachines`，MiniJEI 分类显示名「高级机器」
- Mod 名 / 脚本包：`AdvancedMachines` / `advmachines_scripts`
- 目标引擎：1.18 及以上（manifest 中 `min_engine_version`）

## 目录结构

```text
AdvancedMachines/
├── behavior_pack/
│   ├── manifest.json              # 行为包清单（uuid 独立生成，勿改）
│   ├── entities/                  # 中国版要求行为包必须有此目录
│   ├── netease_blocks/            # 自定义方块配置
│   ├── netease_items_beh/         # 自定义物品（行为侧）
│   ├── netease_recipes/           # 原版工作台配方
│   ├── netease_tab/ netease_group/ loot_tables/
│   ├── netease_features/ netease_feature_rules/
│   └── advmachines_scripts/
│       ├── modMain.py             # TD 入口：@RegisterMod + 两端 Init 回调
│       ├── entry.py               # 等前置 Loaded，再启动本侧业务
│       ├── tooldelta/             # TD 库本地副本（勿改，除包名引用）
│       └── advmachines/
│           ├── common/            # 两端共用
│           │   ├── const.py       # 名称、命名空间、前置导出路径
│           │   ├── log.py         # 带前缀的日志出口
│           │   ├── events.py      # 跨端事件类（CustomS2CEvent / CustomC2SEvent）
│           │   ├── modules.py     # 跨包 ImportModule 唯一入口
│           │   ├── tiers.py       # 机器清单 / 等级倍率 / 方块 id
│           │   ├── machine_recipes.py  # 各机器的独立配方表与储电容量（两端共用）
│           │   ├── workstation_recipes.py  # 机件加工台配方
│           │   ├── energy_cube_def.py  # 三档能量立方的容量 / 功率
│           │   ├── capacitor_bank_def.py  # 电容库方块 id / 容量 / 状态 / 数据键
│           │   ├── capacitor_bank_events.py  # 电容库输入输出开关事件
│           │   ├── version_check.py  # 前置版本检查（>= 2.0.0）与常驻警报
│           │   └── loaded_events.py  # 监听前置 Loaded 的事件桥
│           ├── server/            # 服务端：逻辑与数据
│           │   ├── __init__.py    # Init()：注册命名空间 → 建配方表 → 注册机器
│           │   ├── machines.py    # 24 台升级机器的类注册（8 种机器 × 3 档）
│           │   ├── line_machines.py  # 5 台产线机器
│           │   ├── energy_cubes.py  # 3 档能量立方（覆盖前置写死的 400 功率上限）
│           │   ├── capacitor_banks.py  # 电容库：结构判定 / 分布式储电 / 电力接口
│           │   ├── capacitor_bank_connections.py  # 电容库外壳六向连接状态
│           │   ├── engine_api.py  # 引擎管理器门面缓存（CreateBlockInfo 等只构造一次）
│           │   └── debug.py       # !am / !am reg 调试指令
│           └── client/            # 客户端：表现与界面
│               ├── __init__.py
│               ├── machine_ui.py  # 机器界面（继承前置界面，按方块换配方表）
│               ├── renderers.py   # MiniJEI 渲染器（决定配方归属哪台机器）
│               ├── energy_cube_ui.py  # 套用前置 EnergyCubeUI，只换电量分母
│               ├── capacitor_bank_ui.py  # 电容库三界面（控制器 / 输入口 / 输出口）
│               └── debug.py
└── resource_pack/
    ├── manifest.json
    ├── texts/                     # zh_CN.lang / en_US.lang
    ├── textures/                  # item_texture.json / terrain_texture.json
    ├── netease_items_res/         # 物品图标（缺这层物品栏里是空白）
    └── ui/                        # AdvMachines*UI.json + _ui_defs.json
```

## 加载顺序（这个附属最容易出问题的地方）

附属与前置谁先加载不确定，`entry.py` 处理了两头：

1. 先订阅 `SkyblueTechServerLoaded` / `SkyblueTechClientLoaded`（事件桥在 `common/loaded_events.py`，命名空间写死成前置的 `SkyblueTech` / `SkyblueTech.TDServer`）。
2. 再检查 `IsServerLoaded()` / `IsClientLoaded()`，覆盖“前置已经广播完、我们才加载”的情况。
3. 两侧各有 `_inited` / `_started` 闸门，重复初始化直接跳过。

**不要**用“能 ImportModule 到模块”来判断前置就绪——前置的配方集合是加载末尾才建的。

## 机器注册：三个必须同时成立的条件

一台方块要让蔚蓝科技（以及其他按蔚蓝标准适配的附属）认成"机器"，下面三件事缺一不可：

1. **服务端注册表**：调用 `skybluetech_scripts.skybluetech.server.export.machinery` 的 `RegisterMachine`。
   `common.export.machinery` 那份只有常量和流体槽类型，**没有** `RegisterMachine`，用错就是整个注册流程抛错、
   一台机器都没注册上（表现：能放下、能开界面，但不动、不接电）。
2. **独立配方表**：每台机器一份 `RecipesCollection`，集合名 = 方块 identifier；配方是等级专属子类，
   `recipe_icon_id` = 方块 identifier。MiniJEI 靠 `recipe_icon_id` 判断配方属于哪台机器。
3. **独立界面**：方块 `netease:block_container.screen_name` 指向本模组自己的界面（`AdvMachines*UI.main`）。
   沿用前置界面会把"查看配方"按钮绑到基础机器的配方表上，表现为"点配方跳到别的机器"。

`common/machine_recipes.py` 是两端共用的唯一真源：服务端拿它结算，客户端拿它渲染 MiniJEI，
容量计算也放在这里，避免界面电量条和实际容量对不上。

## 电容库（多方块储能）

四种方块同族互连，**不要求固定摆位**：

| 方块 | 作用 | 界面 |
|---|---|---|
| `capacitor_bank_controller` | 聚合显示 + 充放电调度，自身不储电 | 只看电量（无开关） |
| `capacitor_bank_frame` | 储电单元，每块 **30,000,000 RF** | 无 |
| `capacitor_bank_io_input` | 把收到的电全部转交控制器 | 电量 + **允许输入**开关 |
| `capacitor_bank_io_output` | 向电网放电 | 电量 + **允许输出**开关 |

- **成型条件**：从控制器沿六面 BFS 连通域，框架 ≥ 2 且控制器恰好 1 个。
  连通域里出现第二个控制器、未加载区块挡在边缘、或方块数超上限时判未成型，界面写明原因。
  除放置/拆除/区块装卸事件外，控制器**每 20 tick 全量重算一次**：事件丢失、区块加载顺序、手动改动都会自愈。
- **电量只在框架里**：存在框架方块实体的 `store_rf` 键（与前置 `BaseMachine` 同键）。
  控制器**不持有框架实例**，按坐标读写——框架只是储电容器，不需要 tick，也不走
  `GetMachineWithoutCls → LoadMachine → transferlib` 那条链（任何一环失败都会让框架从结构里"消失"）。
- **接口不设单口上限**：吞吐只受"框架剩余空间 / 框架现有电量"和电线自身承载能力约束，多放接口即多路吞吐。
- **接口开关独立**：开关存在接口自己的方块实体（`am:cb_io_enable`），只影响该接口这一路；
  控制器把聚合电量同步写进每个接口，接口界面直接读自己那份。
- **供电模型**：与前置一致，是"取电方主动拉"（电线走 `prepareExtract → TakeoutPower → finish → GivebackPower`）。
  输出口**不做**每 tick 主动推电——那会与电线路径并行，还会把电推给同结构的输入口造成自充。
- **接口必须走「外部能量端点」，不能当普通机器端点**（2026-12 修：输出口只能给极少数方块供电）：
  - 前置发现 radium 组件后，会把带 `redstoneflux_provider/accepter` 标签、且
    `is_non_energy_machine` 为假的**已注册机器**登记成 radium 端口；radium 端口是拿
    **接口自己的 `store_rf` 单元格**结算的（`create_cell(read=lambda: int(machine.store_rf))`）。
  - 电容库的电在框架里，接口 `store_rf_max = 1`、`store_rf` 恒 0。于是 radium 侧：
    输出口可用余额 0（抽取恒 0）、输入口单元格容量 1（一次事务最多 1 RF）。
    只有不走 radium 的消费者（少数多方块端口、虚空放电器）走原生 `_MachineHandler`
    才会调到我们重写的 `TakeoutPower`，看起来就是"只给那几样东西供电"。
  - 修法（`server/capacitor_bank_energy_port.py`）：两个接口都标
    `is_non_energy_machine = True`（radium 不再登记它们），改用前置
    `export.energy.RegisterEnergyProvider` 注册外部端点，`canExtract` / `insert`
    直接转发控制器。这样无论 radium 在不在，电线都走同一条原生结算路径。
  - 注册失败（老版本前置没有这个导出）时**不会**切非能源标记，退回机器端点，
    并在日志里打 `外部能量端点不可用`；此时输出口仍可能重现旧问题，换前置版本即可。
  - 成型 / 拆散 / 开关切换后要调 `RefreshEnergyConnections`：电线的接入点是在建立连接时
    按 `canExtract/canReceive` 分类的，成型前输出口不是供端，不刷就得等玩家拆线重接。
  - 端点内部所有方法都吞异常：前置 `_ExternalHandler` 一旦捕获异常会**永久禁用**该 provider。
- **接口类不要用字面多继承写前置基类**（2026-12-28 打包审核 E0241 `duplicate-bases`）：
  `CapacitorBankEnergyInput/Output` 的 `_GUIControl` / `_BaseInterface` / `_BasePowerProvider`
  是运行期从 `RequireModule(...)` 取的，机审解析时会把它们判成同一类（或前置改版后
  `BaseInterface` 本身继承 `GUIControl`），`class X(A, B, C)` 直接报重复基类。
  现在两个接口隐式类只继承 `_CapacitorBankIOBase`，最终类由 `_io_bases()` 去重 + 去掉祖先项后
  用 `type()` 组装（`_compose_io`）；impl 必须排在基类**最前**，否则 `BaseMachine` 默认的
  `block_name=''` 会盖住接口的方块名。新增接口类照此写，别再写字面多继承。
- **结算路径必须 O(1)**（这是最容易把服务端拖死的地方，改之前先读完这段）：
  - 控制器维护电量镜像 `_rf_cache` / `_total_cache`，由 `AddPower` / `TakeoutPower` / `GivebackPower`
    增量维护，`ResyncFrames()` 在结构重算时全量校正（每 20 秒一次）。
    `GetEnergyTransferLimits` 只读镜像 —— 千万不要写成 `sum(_read_frame_rf(pos) for pos in frames)`：
    电线每 5 tick 就会对每个端点拉一次，一次转移要问 4 轮上限/取电/退回，
    O(框架数) 的读放大后就是每 tick 上千次 `GetBlockEntityData`。
  - 聚合值写回 bdata 按 5 tick 节流（`_dirty` + `_SYNC_PERIOD`），不随每次结算写。
  - **结算模型：预留 + 净额结算（2026-12，P0+P1）**。每次输出抽取走
    `TakeoutPower`（从镜像扣掉并记 `_reserved`）→ 票据结算 `SettleExtract(taken, accepted)`
    （退回未用量、整笔释放预留）→ 只按**净变化**落盘：
    - 全退回：净变化 0，**0 次框架写入**（优化前抽写一次 + 退回再写一次 = 2 次）；
    - 部分消费：每个被触及框架 **1 次**（优化前 2 次）；
    - 同一 tick 多路电线填/抽同一框架：tick 末合并为 **1 次**（实测 20 笔同 tick 从 40 次降到 1 次）。
    - 预留的意义：抽取期间这部分电量既不能被别的接口再抽（镜像已扣），也不能被输入口
      占掉空间（`AddPower` 与上限查询都减掉 `_reserved`），否则票据结算时没地方退回、
      只能凭空丢弃。`SettleExtract` 必须释放**整笔** `taken`，只释放退回量会让库容越用越小。
    - 落盘点：`OnTicking`（每 tick）、`RecheckStructure` 开头、`ResyncFrames(flush=True)`、
      `_unbind_ios`（拆散/卸载）。刷新频率不变，有流量时仍然每 tick 都写。
    - `GivebackPower(rf)` 保留为旧签名入口（rf 视为整笔退回）；电容库端点走 `SettleExtract`。
  - **结构截断 / 失效时的电量回写（2026-12）**：控制器是运行期唯一算账的人，框架是持久化真源。
    三类"离开"都在离开前把最新值写回框架，保证电量只在方块之间移动、不会因为记账丢失：
    - 拆掉/切走一帧：`_sync_frames_delta` 先把该帧镜像值写回它自己，再移出结构；
    - 结构重算：先 `FlushFrames`，再把"没有票据来结算"的预留电量退回框架
      （`_settle_orphan_reservation`），并自增 `_epoch` 让旧票据失效，防止二次退款；
    - 控制器销毁/区块卸载：`_unbind_ios` 先回收在途预留、再落盘，然后才清空内存状态。
    结构失效后剩下的框架就是各自带准确电量的惰性储电方块，重新接上控制器时按帧求和恢复。
  - **结构重算的引擎调用（2026-12 优化，只压"每次调用数"，不改频率）**：
    控制器维护 `_known`（pos -> 方块名，空串表示确认非外壳）+ `_known_chunks`（按区块分桶，
    便于整桶失效）。BFS 的每个邻居先查名字缓存：成员与已确认的非外壳都直接命中，
    **结构不变时整次重算 0 次 `GetBlockNew`**（实测 300 框架从 979 → 0、1000 框架从 3139 → 0）。
    - 失效：`_queue_recheck` 对该位置 `ForgetBlock`（放置/拆除事件）、区块加载/卸载
      `ForgetChunk`（整桶丢弃）、`_unbind_ios` 清空。
    - 兜底：每 `_DEEP_SCAN_EVERY = 8` 次重算丢弃缓存完整重扫一次（160 秒一次全量校验，
      重算频率本身仍是事件驱动 + 400 tick），用于兜住"没有事件通知的改动"（其他模组、/setblock）。
    - 电量：成员集合没变就**不读框架**（镜像本来就是结算真源）；成员变了走
      `_sync_frames_delta` 只读新增、只扣移除（300 框架放一块：读 1 次，原 299 次）；
      全量校验时才 `ResyncFrames()` 全读一遍。放置一块的总探测数从 979 降到 ~24
      （其中大半是无缝贴图的邻域刷新，与结构规模无关），拆除一块 ~14 次探测、0 次读框架。
  - 结构重算：事件驱动（放置/拆除/邻居变化/区块加载）为主，兜底 400 tick；
    `_queue_recheck` 只重算 AABB 外扩 1 格覆盖到该位置的控制器；
    连接状态只在成员变化时刷新，且只刷"变化点 + 六邻居"（大面积拆除才退回全量）。
  - 引擎门面（`CreateBlockInfo` / `CreateBlockState` / `CreateChunkSource` / `CreateBlockEntityData`）
    走 `server/engine_api.py` 缓存，不要每次调用都新建。
- 控制器不继承前置 `WorkRenderer`：它写 `skybluetech:active`，而本族方块声明的是 `advmachines:active`。
- `resource_pack/blocks.json` 给四种方块登记了声音与贴图（前置每个自定义方块都有，缺了会影响贴图链接）。
- **数据读写只能下标**：方块实体数据是引擎的 `BlockEntityData`，支持 `data[key]`（缺键返回 `None`），
  **没有 `.get()`**。写成 `.get()` 会 `AttributeError`，而错误发生在 `SetLinked` 这类"绑定接口"的
  环节里，表现是"接口接上了却不生效、电量永远显示 0"。前置 `BaseMachine` 也是 `bdata[K] or 0` 的写法。
- **界面走方块自带的容器**：三种方块都有 `netease:block_container.screen_name`，点击由引擎直接打开，
  所以三个界面类都把 `bound_ui` 设成 `None`（前置 `GUIControl` 的注释就写着"自定义容器此处设 None"）。
  不要再发 `PushUIRequest`——那个事件名前置的 tooldelta 也监听，它没有我们的界面 key，
  会抛 `ValueError("UI not found: ...")` 并打断同一事件的后续派发。界面 key 只在客户端
  `RegisterScreenProxy` 时用（`UI_KEY` / `UI_KEY_INPUT` / `UI_KEY_OUTPUT`）。

## Radium 能量兼容层接入（2027-01）

Radium（`radium_scripts`，关卡组件 `radium:transfer`，能力 `radium:energy`）是可选的
能量 / 流体 / 物品能力库：方块按 identifier 注册 provider，其它模组的 Radium 兼容传输
通过 `api.query("radium:energy", dim, pos, face)` 拿到带事务语义（probe → commit /
abort，Cell 状态 + 守卫）的能量端点。

**哪些有电的方块已经能被 Radium 看到**
- 29 台加工机器 + 3 台能量立方：它们继承前置机器并登记在前置机器注册表里，前置
  `transferlib.discover` 会自动为它们登记 radium 端口（普通机器用 `_radium_rf` Cell，
  能量立方/电池矩阵等有专门处理）；无需本模组重复注册。
- 电容库输入 / 输出口：只是本模组自研、且被标成 `is_non_energy_machine` 的机器，
  前置不登记；新增 `server/radium_energy.py` 直接向 Radium 注册它们（见下）。
- 电容库控制器 / 框架：不是对外端点（控制器 `energy_io_mode` 六面 2，框架不绑接口），
  不注册 Radium provider；电量只能经输入 / 输出口进出。

**`server/radium_energy.py` 的做法**
- 探测：`engine_api.LevelComponent("radium", "transfer")`（`GetComponent`，不创建组件），
  校验 `API_VERSION`（主版本 1、次版本 ≥ 1）并试开一次事务；每 20 tick 轮询一次
  （`OnSimTickServerEvent`），Radium 不在时静默跳过、不产生日志。
- 注册：`api.register_provider(api.ENERGY, advmachines:capacitor_bank_io_input / _output, provider)`。
  同 block 已被别的集成登记时（热重载等）沿用已有 provider，不覆盖、不抛错。
- 存储映射：每个控制器建一个 `api.create_cell`：
  - `read` → `int(controller._total_cache)`；
  - `apply(state)` → 与当前镜像比较，多则 `_fill_frames`、少则 `_drain_frames`，
    同步改 `_total_cache` 并标 `_dirty`（提交失败时 Radium 会用原值回调 `apply` 回滚）；
  - `persist()` → `controller.FlushFrames()`（落盘仍走框架方块实体，tick 末也会兜底 flush）；
  - `valid()` → `controller._is_current()`（控制器被替换/卸载即失效）。
- 输入口 handler：`can_insert = 开关 + CanAccept + 上限>0`，`can_extract=False`，
  `max_insert = controller.GetEnergyTransferLimits(5)[0]`（**扣掉在途 `_reserved`**，
  保证旧端点票据退回时框架有空间，不会丢电），`on_insert` 回写 `_input_sum`。
- 输出口 handler：`can_extract = 开关 + CanSupply + 上限>0`，`can_insert=False`，
  `max_extract = GetEnergyTransferLimits(5)[1]`（当前镜像存量），`on_extract` 回写 `_output_sum`。
  不设单口速率上限，与接口"只受框架容量 / 存量约束"的既有口径一致。
- 接口关闭、结构拆散、未绑定控制器时 provider 返回 `None` —— 与旧端点
  `canExtract/canReceive` 的判定一致，电线会把该口从接入点里摘掉 / 不接入。
- 与旧路径共存：`capacitor_bank_energy_port.py` 注册的前置外部端点保留，老前置 /
  旧消费者仍走它；两条路径改的是同一套控制器镜像和框架缓存，同 tick 交替搬运不会重复扣电。
  输入口上限扣 `_reserved` 就是为了两种票据混用时电既不超容也不丢失。
- 同控制器输入口与输出口共享同一个 Cell（`storage_ids` 相同），Radium 的
  `distribute_energy` 会按同 storage 跳过，不会自充。

**自检**：`dev_tools/test_radium_bridge.py` 直接加载本地参考
`内容参考/Radium/behavior_pack/radium_scripts/radium/core` 的真实 `TransferService`
（事务/守卫/provider 注册全是真代码），控制器替身与 `capacitor_banks.py` 同协议，
覆盖探测、注册、输入/输出方向、事务中止与提交失败回滚、开关/绑定/结构失效、
同 storage 不自充、在途预留不被挤占。参考目录不入库，缺少时脚本打印 SKIP 返回 0。

## 自检（不用启动游戏）

```bash
python dev_tools/test_addon_paths.py        # ★ 对着真实前置核验每一处 RequireModule 的路径与导出名
python dev_tools/test_tooldelta_compat.py   # ★ tooldelta 缺失符号：全量 import 静态解析 + 桩引擎运行时校验
python dev_tools/test_radium_bridge.py      # ★ Radium 能量兼容层：真实 TransferService 验证电容库接口接入
python dev_tools/test_version_check.py      # 前置版本判定、持续播报、警报文本逐字核对
python dev_tools/test_energy_cube.py        # 三档能量立方：容量 3 倍递增、功率截断
python dev_tools/test_capacitor_bank.py     # 电容库：结构判定、电量守恒、接口转发、开关、性能回归
python dev_tools/test_recipe_sync.py        # 第三方配方增量同步：差集补入、放大、幂等
python dev_tools/test_balanced_outputs.py   # 产物超堆叠上限时按 64 平分到多槽
python dev_tools/test_capacitor_recipes.py  # 电容库配方：框架含进阶能量立方、控制器/接口框架门槛、容量口径
python dev_tools/test_capacitor_bank_ui.py  # 电容库三界面：不压标题/背包、四行统计、控件路径齐全
python dev_tools/test_workstation_recipes.py  # 加工台配方：9 格、材料可解析、能量立方升级链
python dev_tools/test_machine_slots.py      # 槽位表 / 方块 container_size / 界面槽位 / 方块标签 三者一致
python dev_tools/test_import_whitelist.py   # ★ 脚本包全部 import 必须落在网易 Python 模块白名单内
python dev_tools/test_extra_machines.py     # 补充机器三档：配方倍率 / 流体容量 / 槽位 / 资源一致性
python dev_tools/test_reference_integrity.py # 引用完整性：screen_name/界面/语言/贴图/模型/分组/配方材料
python dev_tools/test_machine_ui_structure.py  # 界面：自引用、ring 继承、格子尺寸、排版重叠、索引、升级槽
python dev_tools/gen_machine_ui.py          # 按槽位表重新生成 24 份升级机器界面 + 1 份产线基础合金炉界面
python dev_tools/gen_extra_machines.py      # 生成三台补充机器（三档）的贴图 / 方块 / 图集 / 语言 / 分组
python dev_tools/migrate_machine_recipes.py # 把机器配方从工作台迁到机件加工台（幂等）
python dev_tools/retune_output_slots.py     # 把槽位表写进 24 个方块的 container_size / screen_name
python dev_tools/gen_capacitor_bank.py      # 重新生成电容库贴图 / 方块 / 模型 / 配方
python dev_tools/gen_upgrade_item_recipes.py  # 重新生成 5 个升级物品的配方
python dev_tools/sync_clone.py              # 同步发布克隆版（--check 只校验）
```

**`test_addon_paths.py` 别省。** 前置的很多目录是**包**（`__init__.py` 只导出部分名字），
子模块里的类从包上取会抛 `AttributeError`。离线自检用的是自己搭的假前置，
会把这类错误盖住：曾经 `interfaces.BaseInterface`（实际在 `interfaces/base_interface.py`）
就让整个电容库没注册、后面的模块也没执行。这个脚本直接读前置源码核对，不依赖假前置。

## 打包审核：Python 模块白名单（违规导入会被直接打回）

网易打包审核扫描脚本包内**全部** `.py` 的 import 语句，不在白名单里的模块一律打回
（错误码 18）。白名单：`__future__ / _md5 / _random / logging / mod_log / traceback /
random / json / math / time / copy / base64 / bisect / calendar / ast`，加上
`mod.server.*` / `mod.client.*` / `Preset.*` 与自定义模块。

本模组曾越界的四处（已全部清掉，vendored tooldelta 里也有）：

| 原依赖 | 处理 |
|---|---|
| `typing` | 全部在 `if 0>1:` 死代码块 / 空 `try` 里，直接删掉（tooldelta 本来就有 `_typing` 假实现） |
| `weakref` | 同步池改普通字典 + 显式移除；`BindLifeToObject` / `ref_method` 改强引用（这两处未被调用） |
| `threading` | `tooldelta/internal.py` 改成借白名单内的 `logging.threading`（logging 内部已导入 threading）拿线程 ident |
| `re` | `richer_text/parser.py` 的参数串解析改成手写扫描（与旧正则行为一致） |

`dev_tools/test_import_whitelist.py` 会扫全部 123 个 .py 的 import；改脚本包后必跑。


## 升级物品与升级链

五个升级物品（升级框架 / 注入升级框架 / 高级升级核心 / 奇点升级核心 / 升级模块）都走工作台合成，
按档位递进：钢 + 青铜 → 钛 + 殷钢 + 高级电路 → 铂 + 轻蔚蓝 + 蔚蓝核心。

24 台升级机器（8 种机器 × 3 档：原有 5 种 + 流体冷却机 / 压缩机 / 高热流体离心机）
全部走**机件加工台**（与前置所有机器同一套体系），
**中心槽 4 放上一级机器**，其余 8 项材料围一圈：

| 档位 | 中心槽 | 外圈 8 项 |
|---|---|---|
| 进阶 | 前置基础机器 | 升级框架 ×2 + 钢块 ×2 + 青铜锭 ×2 + 红石通量核心 ×2 |
| 高级 | 进阶机器 | 高级升级核心 ×2 + 钛锭 ×2 + 换热器 ×2 + 注入升级框架 ×2 |
| 专精 | 高级机器 | 升级模块 ×2 + 轻蔚蓝锭 ×2 + 奇点升级核心 ×2 + 超热合金锭 ×2 |

工具等级 / 加工次数：进阶 IRON/8、高级 INVAR/16、专精 INVAR/24。
`dev_tools/migrate_machine_recipes.py` 完成迁移（幂等），旧的工作台配方已删除。

## 升级机器的输出槽

升级机器在原版机器基础上**增加输出槽**：进阶 +1、高级 +2、专精 +3。
槽位编号沿用前置约定（输入 → 输出 → 升级卡），升级槽整体后移：

| 机器 | 输入 | 输出（进阶 / 高级 / 专精） | 升级槽起点 | 容器大小 |
|---|---|---|---|---|
| 磨粉机 / 红石炉 | 0 | 1,2 / 1,2,3 / 1,2,3,4 | 3 / 4 / 5 | 7 / 8 / 9 |
| 合金炉 | 0-3 | 4,5,6 / 4-7 / 4-8 | 7 / 8 / 9 | 11 / 12 / 13 |
| 熔岩炉 | 0 | 1,2 / 1,2,3 / 1,2,3,4 | 3 / 4 / 5 | 7 / 8 / 9 |
| 冷冻机 | —（只有物品输出） | 0,1 / 0,1,2 / 0,1,2,3 | 2 / 3 / 4 | 6 / 7 / 8 |
| 流体冷却机 | —（只有物品输出） | 0,1 / 0,1,2 / 0,1,2,3 | 2 / 3 / 4 | 6 / 7 / 8 |
| 压缩机 | 0-2 | 3,4 / 3,4,5 / 3,4,5,6 | 5 / 6 / 7 | 9 / 10 / 11 |
| 高热流体离心机 | 无物品槽 | 无 | 0 | 4（三档不变） |

- 唯一真源是 `common/machine_slots.py`：服务端注入槽位、生成器写方块与界面，
  都从它取数。改槽位只改这一处，然后跑 `retune_output_slots.py` + `gen_machine_ui.py`。
- **补充机器（流体冷却机 / 压缩机 / 高热流体离心机）** 与原有 5 种一样三档：
  倍率 2x / 3x / 4x，`machine_slots.TiersFor(machine)` 是唯一取档位入口，
  `SINGLE_TIER` 开关保留（当前为空），后续若要加单档机器只改它。
  三台走与现有机器相同的配方流水线：`machine_recipes.BuildAll` 深拷贝前置配方、
  按档位倍率放大元素数量与配方类镜像字段（`input_fluid_volume` /
  `output_item_count` / `input_volume` 等，`power_cost` ×倍率、耗时不变），
  `SyncExternal` 能把第三方后补的配方复制进这三台的独立配方集合。
  流体容量：流体冷却机输入槽 ×档位倍率（如专精 4x 熔岩配方需要 4000 容量），
  高热流体离心机 7 个流体槽（0 输入 + 1~6 输出）全部 ×档位倍率、物品槽与容器保持 4，
  压缩机无流体。**冷冻机输入流体槽同样 ×档位倍率**（1000 → 2000 / 3000 / 4000）：
  前置把容量写在类属性 `fluid_slot_max_volumes = {0: MAX_FLUID_VOLUME}`，
  而冷冻机走 `_build_mode` 构建分支、之前没注入这份属性，导致三档容量都是 1000，
  4x 配方（输入 4000）根本放不下。现在流体容量统一在注册循环里按
  `_fluid_slot_volumes(machine, module, tier)` 注入，各构建分支不再各自处理。
  熔岩炉是唯一例外：出口固定 2x（8000），由 `_build_upgrader` 自己设定。
  客户端界面：流体冷却机（左侧流体罐 + 2/3/4 个输出格）、
  压缩机（3 竖排输入 + 2/3/4 输出格）、高热流体离心机（原版纯流体界面，容量显示随倍率变）。
- **流体管道的接入只认方块标签 `tag:skybluetech_fluid_container`**（前置
  `fluid_pipe/logic.py:isFluidContainer` 只读 `GetBlockTags`，不看 `fluid_io_mode`）。
  冷冻机 / 熔岩炉系列 6 个方块之前漏了这条标签 → 管道判定"不是流体容器"、根本连不上，
  表现为冷冻机接不到水、熔岩炉产出的岩浆/熔融金属抽不出来。现在 6 个方块都补上了，
  `test_machine_slots.py` 已加断言：升级机器的标签集合必须等于
  「前置同名方块标签 ∪ `tag:advmachines_machine`」，以后新增机器照抄标签即可。
- 前置的熔岩炉把输出槽 1 和升级槽起点 1 写重了（输出物品实际显示在"升级格"里）；
  升级版输出变多，升级槽必须后移，这里顺带修正成不重叠。
- **每个档位一份界面**（`AdvMachines*UI_<tier>.json`），因为输出格数不同；
  资源包里旧的 5 份非档位界面留作生成模板，不再登记。
- 输出格统一 **18x18**，与前置的输入槽、物品栏格一致。**步进 18、格子紧贴**
  （前置的 input_slot_0 在 32、input_slot_1 在 50，也是 18 步进）。
  步进 20 会留 2px 缝，看着松；这是"产物栏太松散"的来源。
  排版：2~3 个一行、4 个 2x2、5 个 3+2，全部在面板内、互不重叠。
  content 统一 164x72、panel 178x184；熔岩炉因流体罐占位，content 190、panel 204。
- **不要用 26x26**。前置的主输出槽是 26，但升级机器输出格一多，26 会让输出区
  比输入区大一圈、挤在一起——这就是"格子过大"的观感来源。
- 界面模板放在 `dev_tools/ui_templates/`，`resource_pack/ui/` 放最终 28 份界面
  （24 台档位机器 + 1 份产线机器共用的基础合金炉界面 `AdvMachinesAlloyFurnaceUI` + 3 份电容库）。
  不要让资源包里出现未登记的同名界面。
- **产线机器（`advmachines:line_*`，5 台）没有档位**，方块 `screen_name` 写的是
  `AdvMachinesAlloyFurnaceUI.main`（无 `_<tier>` 后缀），槽位与基础合金炉相同
  （0-3 输入 / 4-5 输出 / 6-9 升级）。客户端 `machine_ui.RegisterAll()` 除了按档位注册
  24 个界面类，还要注册这个基础名（`LINE_UI_BASE`）；只生成带后缀的界面文件会让
  产线机器界面变成悬空引用（打不开）。
- **改 namespace 必须同时改文件内的自引用**。前置界面用
  `$cell_overlay_ref|default: "AlloyFurnaceUI.slot_ingot_img"` 指向同文件的遮罩定义；
  只改顶层 namespace 不改这些引用，引擎会报
  `Type not specified (or @-base not found) for control: item_cell_overlay_ref`，
  槽位遮罩整个丢失。`gen_machine_ui.py` 的 `_rewrite_namespace` 负责这件事。
- **`ring_` 开头的控件必须继承 `SkybluePanelLib.status_ring`**。前置面板框架会把它们
  当图片用（`asImage` / `SetSpriteColor` / `PlayLoop`），写成裸 panel 会让界面创建时
  反复失败——表现是"一打开就卡死"，而且日志来不及落盘。`test_machine_ui_structure.py`
  专门断言这一条。
- 客户端读方块实体必须**现取引擎组件工厂**（`client/engine.py`）。
  模块级缓存 `CF = GetEngineCompFactory()` 会在客户端初始化早期拿到未就绪的工厂，
  之后每 tick 抛 `'NoneType' object has no attribute 'GetBlockEntityData'`。
- 熔岩炉的**流体输出上限翻倍**（4000 → 8000）：`fluid_slot_max_volumes` 覆盖，
  容量在 `MultiFluidContainer.__init__` 按这个属性建立（三档固定 8000，不随档位再放大）。
  冷冻机的流体**输入**容量按档位倍率放大（2000/3000/4000），客户端 `_prepare_ui`
  把 freezer 与流体冷却机/离心机归入同一类"按档位倍率缩放"的机器。
- 红石炉原本写死只往槽 1 输出，多出来的输出槽会白加；已改成"优先堆同类槽，
  否则第一个空槽"，并在启动前检查容量，避免产物挤出上限。
- **产物超过单格上限时自动平分**（`server/machines.py` 的 `_balanced_outputs`）。
  前置的 `plan_item_outputs` 里，每条产物的候选槽是**配方声明的那个槽**
  （合金炉恒为 4），`_requirements` 只过滤、不会扩展到其他输出槽。
  所以 maxStack=1 的产物（如「更多电力」的无瑕紫水晶）×3 全挤槽 4、容量 1
  → 最大流无解 → 误报"输出已满"。实测：需求 3、槽 (4,5,6,7)、上限 1，
  传 `slots=(4,)` 返回 None，传 `slots=(4,5,6,7)` 才返回 `{4:1,5:1,6:1}`。
  现在覆盖 `can_output` + `_apply_recipe`：前置分配失败时，按每个产物自己的
  `maxStackSize` 平分到任意可用输出槽（优先同类未满槽，再开空槽），
  并把结果写进 `SlotReads._item_outputs` 缓存交给前置落地。

## 电容库控制器界面

- **`content` 面板铺满面板（`size: ["100%", "100%"]`），但所有子控件必须用
  `top_left` 绝对坐标。** 这是本轮踩的坑：`content` 100% 的参照物是**整块面板**
  （180x224），不是 `$content_size` 那块 166x112 的内容区。子控件却按
  `anchor_from: center` 定位，中心就变成面板中心 112 —— 整组元素比预期低了
  44~46px，信息框正好压在背包格上（截图里"框架 2"下面直接被物品栏切掉）。
  前置自己的 `AlloyFurnaceUI` / `BatteryMatrixUI` 就是这么写的：内容区铺满，
  子控件绝对定位。坐标口径固定为：**标题栏 6~16、内容区从 17 起、
  背包顶 = 面板高 − 93**。
- 控制器（面板 180x224）实际位置：电池 20~56、电量总量 58~70、信息框 72~126、
  四行文字 76/88/100/112 起（每行 12）；未成型遮罩 17~127（正好盖住信息框，
  不会漏出 1px 底边）。
- 两个接口（面板 180x202，背包顶 109）：电池 20~53、电量总量 55~67、
  开关 21~46（右侧 x 143~168）、「允许输入/输出」文字 27 起、未成型遮罩 17~105。
- **四行信息**（`info_bg@SkybluePanelLib.info_panel` 做背景）：
  `框架 N` / `总输出 x/t` / `总输入 x/t` / `账目 ±x/t`。
  账目正数绿色、负数红色、零灰色，**用 `ULabel.SetColor()` 动态设**，不用 `§` 码。
- **`info_panel` 自带 `layer: 1`**，label 不设 layer（默认 0）会被背景图整个盖住
  —— 表现就是"信息框里明明有字却看不见"。四个 label 必须 `layer: 2`。
- `test_capacitor_bank_ui.py` 现在按几何验收：任何控件 `top >= 17`、
  `bottom <= 面板高 − 93`、左右不出面板；四行统计必须落在信息框内且行距 12。
  以后再有人把控件往下挪进背包区，测试会直接报出来。

## 第三方附属的配方同步

前置的配方集合是**全局共享对象**，别的附属可以直接往里追加：

```python
ImportModule("...machinery_def.alloy_furnace").recipes.add_recipe(...)
```

「更多电力」就是这么做的，而且是在**它自己的模块导入时**执行。两个附属
谁先初始化不确定 —— 如果它比我们晚，`BuildAll()` 深拷贝时那条配方还不存在，
升级机器就会永远缺这一条（例如它的无瑕紫水晶）。

`common/recipe_sync.py` 在启动后 2s / 5s / 10s / 20s / 40s / 90s 各跑一次
`machine_recipes.SyncExternal()`：

- 用配方的 `Marshal()` 结果做签名（各机器配方类字段名不统一，逐字段猜属性不可靠）；
- 只补签名没见过的，deepcopy 后按档位放大、换成机器专属子类，`add_recipe` 进集合；
- 原地追加，机器实例持有的集合引用立即生效；
- 客户端同步后调 `renderers.EnsureAll()` 给新配方类补渲染器
  （第三方用同一个 `AlloyFurnaceRecipe`，通常会命中已有子类，直接跳过）；
- 两端各跑一次（各自进程内的集合）。

`!am resync` 可手动触发，排查时不用重启。

## 能量设备与产线的造价

**能量立方是链式升级，中心槽放上一级**（不是机体框架）：

```
前置 energy_cube_junior -> 进阶 -> 高级 -> 专精
```

| 机器 | 中心槽 | 其余加价点 |
|---|---|---|
| 进阶能量立方 | 前置 Junior | 4 个钢板（原 2 钢 + 2 锡） |
| 高级能量立方 | 进阶能量立方 | 共振核心 ×1、电容单元 ×2、导管 ×2 |
| 专精能量立方 | 高级能量立方 | 通量稳定器 ×1、共振核心 ×2、专业电路 |

产线机器统一按"**把自己的核心件翻倍**"提价（顶掉同位置的普通板材）：

| 机器 | 原核心件 | 现核心件 |
|---|---|---|
| 框架铸压机 | 活塞 / 铁块 | 电动机 ×2 + 钢块 |
| 合金渗透炉 | 换热器 ×2 + 高炉 | 换热器 ×4 |
| 精密蚀刻机 | 激光探头 ×1 | 激光探头 ×3 |
| 奇点压缩室 | 空气压缩单元 ×2 | 空气压缩单元 ×4 |
| 量子装配台 | 蔚蓝核心 ×1 + 电动机 ×2 | 蔚蓝核心 ×2 + 电动机 ×3 |

电容库（对照前置满级电池仓：核心 27 槽 × 10 万 = **270 万 RF**，
单块电池只要 2 锡板 + 1 铜板 + 1 绝缘锡线 + 1 失活红石）：

- **单框架 1200 万 RF**（原 3000 万）；
- **框架单价（第三版，最贵）**：3×3 中心槽必须放 **1 台进阶能量立方**，一次出 **2 块**框架。
  折合每块框架 = 2 钛板 + 2 电容单元 + 半台进阶能量立方。
  进阶能量立方自身要机体框架级材料（4 钢板 + 2 电容单元 + 2 导管 + 初级能量立方 + 基础电路），
  所以"多铺一块框架"的门槛从板材级直接抬到能量设备级。
- **控制器 / 输入口 / 输出口各强制含 2 个电容库框架**（控制器压 3 块）——
  一套可用结构（控制器 + 2 框架 + 2 接口）最少 6 个框架。
  控制器另含 2 个蔚蓝核心 + 2 个专业电路；输入口 1 个高级电路 + 1 个红石通量核心；
  输出口 1 个专业电路 + 1 个共振核心（输出端承受全部放电电流，比输入端贵一档）。
- 材料链：1 个电容单元 = 3 导管 + 红石块 + 钢板，1 个导管 = 2 钢锭 + 2 铜锭 + 金板；
  6 框架的原材料量级已明显高于 27 块电池。
  `test_capacitor_recipes.py` 把"框架含钛板不含钢锭 / 中心是进阶能量立方 / 一次出 2 块 /
  控制器与接口各含 ≥2 框架 / 控制器与接口含对应电路 / 单框架 1200 万"钉成断言。

## 克隆版同步（多平台发布）

`../AdvancedMachines-Clone` 是发布用克隆版：**除两个 `manifest.json` 里的 4 个 UUID 外，必须与本目录逐字节一致**。

```bash
python dev_tools/sync_clone.py           # 同步（保留克隆版已有 UUID，删除源已无的文件）
python dev_tools/sync_clone.py --check   # 只校验
```

每次改动本目录后都要跑一次；不要手动编辑克隆版里的文件。

## 在 MC Studio 中跑起来

1. 启动器 → 新建 → 基岩版组件 → 空白附加包，起个名字后进一次编辑器，让 Studio 生成作品配置。
2. 关闭作品，用本工程的 `behavior_pack`、`resource_pack` 覆盖 Studio 生成的两个同名目录（uuid 已单独生成，不会冲突）。
3. 测试世界里**同时启用蔚蓝科技与本附属**，进游戏后：
   - 聊天栏 `!am` → 回显本附属版本与前置加载状态；
   - `!am reg` → 打印加工机器 / 能量立方 / 电容库的注册情况、配方条数、储电上限（排查"不工作"先看这个）；
   - `!am ping` → 服务端发 S2C 事件，客户端在「脚本测试日志」里打出 `S2C ping received`。

日志按 `[AdvancedMachines]` 前缀过滤。

## 文档

- `docs/架构约定.md` —— 分层、事件、内容新增流程、性能与联机约束（如未随工程分发，以本 README 为准）
- `dev_tools/` —— 贴图、方块、配方、界面的生成脚本与离线自检

## 开发约定（摘要）

- 只用 **ModSDK（网易）** 接口；**不使用基岩版 Script API**（`@minecraft/server`、`sapi`），中国版不加载。
- 服务端与客户端代码互不 import；跨端只用 `CustomS2CEvent` / `CustomC2SEvent`。
- 跨包访问前置只走 `common/modules.py` 的 `ImportModule` / `RequireModule`，禁止直接 `import skybluetech_scripts...`。
- `manifest.json` 里两个 uuid 生成后不再改动；发版只升 `version`（联机校验用）。


## 2026-12 前置（蔚蓝科技）更新适配

参考前置 `内容参考/SkyblueTech-Mod-dev` 已更新到 GitHub `DoyenStudio/SkyblueTech-Mod` 的
`dev` 分支最新提交（2026-12-26，`89c73bf6`，包内文件逐一比对一致；参考目录不入库）。
本次更新前置内部改动很大（239 个脚本改动 / 79 新增），本附录记录与本附属"嫁接"直接相关的结论。

### 1. tooldelta 子模块完整性（重要）

压缩包来自分支导出，`behavior_pack/skybluetech_scripts/tooldelta/` 是**空的**（git submodule
不含在 archive 里）。已按 `.gitmodules` 从 `SuperScript-PRC/ToolDeltaMod` 的 `skybluetech` 分支
（`8e502107`，2026-11-15，87 个文件）补全：其余文件与上游逐字节一致、85 个 py 全部可编译；
`tooldelta/srv.py` 与 `tooldelta/events/client/` 随后按下文补进了缺失符号与两个新事件文件。

但**新版前置代码依赖的 tooldelta 比公开分支更新**：`SkyblueTech-Mod@dev` 指向的子模块提交是
`1b00ff28f58696072ad4a18814ef58dff0846af5`，在公开的 ToolDeltaMod 仓库（含 main / skybluetech /
lite / endernet）里**不存在**。新版前置有 7 个符号在公开的 tooldelta 中没有定义：

| 缺失符号 | 被谁引用（节选） |
|---|---|
| `tooldelta.srv.GetItemComp` | `server/container_items.py`、`server/transmitters/item_pipe/logic.py` |
| `tooldelta.srv.GetBlockInfoComp` | `server/export/energy.py`、`server/transmitters/{base,fluid_pipe,item_pipe}/logic.py` |
| `tooldelta.srv.GetBlockStateComp` | `server/machinery/basic/base_machine.py`、`server/transmitters/*/logic.py` |
| `tooldelta.srv.GetBlockEntityDataComp` | `server/transmitters/base/{define,logic}.py`、`fluid_pipe/define.py` |
| `tooldelta.srv.GetChunkSourceComp` | `server/export/energy.py` |
| `tooldelta.events.client.PhysXPostSimulateClientEvent` | `client/machinery/electromagnet.py` |
| `tooldelta.events.client.PlaySoundClientEvent` | `client/tools/armor_sound.py` |

**已在本地 tooldelta 副本补齐（2026-12-31）**，按网易 ModAPI 文档实现，调用方不改：

- `tooldelta/srv.py`：新增 5 个组件获取器，**每次调用现取** `GetEngineCompFactory()` 与
  `GetLevelId()`（不用模块级 `CF` / `LEVEL_ID`，避免退出重进存档后拿到失效组件）：
  `GetItemComp → CreateItem`、`GetBlockInfoComp → CreateBlockInfo`（`GetBlockNew` / `GetBlockTags`）、
  `GetBlockStateComp → CreateBlockState`（`GetBlockStates` / `SetBlockStates`）、
  `GetBlockEntityDataComp → CreateBlockEntityData`（可变代理，`bdata[k] = v` 直接落盘）、
  `GetChunkSourceComp → CreateChunkSource`（`CheckChunkState`）。
- `tooldelta/events/client/sound.py`（新）：`PlaySoundClientEvent`，引擎参数 `name / pos / volume /
  pitch / cancel` 映射为 `soundName / pos / volume / pitch`（`armor_sound.py` 读 `event.soundName`），
  `cancel()` 写回原始 `cancel=True`。
- `tooldelta/events/client/physx.py`（新）：`PhysXPostSimulateClientEvent`，暴露 `dimensionId` /
  `deltaTime`（缺省 0.05）；事件名保留文档要求的大写 `PhysX`（`electromagnet.py` 的每个物理步回调）。
- `tooldelta/events/client/__init__.py`：导出上面两个事件类。

补丁同时写进两份 vendored 副本：`内容参考/SkyblueTech-Mod-dev` 与 `AdvancedMachines` 自带的
`tooldelta`（保持一致；本附属自身不依赖这 7 个符号，新增文件无白名单外 import）。

**2027-01-01 打包审核 E0611 修复**：`_typing/_void.py` 与 `extensions/typing/_fake.py`
新增模块级 `Generic = FakeGeneric` / `TypeVar = FakeTypeVar`。审核的静态检查
（pylint `no-name-in-module`）要求 `from ._fake import Generic, TypeVar` 能静态解析，
而上游是在 `if 0>1: import typing` 死代码里赋值 + 运行时 `setattr` 挂载 ——
`import typing` 违反错误码 18 的模块白名单，所以改成直接绑到假实现上，
运行时语义与上游 `setattr` 完全一致（`test_tooldelta_compat` 的运行时桩已验证）。**注意**：
`内容参考/` 不入库；若单独部署上游版蔚蓝科技，其 `skybluetech_scripts/tooldelta` 也必须带这份
补丁（或等前置作者发布 `1b00ff28`），否则 `base_machine.py` 在模块顶层就 `ImportError`，整个前置
加载失败 —— 能同时解释"MC Studio 本地能跑、真实游戏不能用"、"版本检测一直卡"、"引擎接入有问题"。

### 2. 本附属已修复的新前置不兼容点

1. **配方缩放崩溃（致命）**：新版前置把 `MaceratorRecipe.output_count` / `MagmaFurnaceRecipe.output_volume`
   / `MagmaCentrifugeRecipe.input_volume` 等镜像字段改成了只读 `@property`（由 `inputs/outputs` 推导）。
   我们的 `_scale_recipe` 之前对这些字段 `setattr` 会直接抛 `AttributeError: property has no setter`，
   导致 `BuildAll()` 在第一条配方（磨粉机）就失败 → 配方表/容量全空 → 所有机器不可用。
   现在只对仍真实存在实例属性（`__dict__` 且非 property）的旧式类做镜像缩放；新类由元素缩放自动带出。
2. **能量立方慢速 tick**：新版 `EnergyCubeJunior` 改为 `use_global_tick` + `SubscribeOnSlowTicking`，
   回调会传 `elapsed_ticks`（通常 5）。原来的 `_energy_cube_junior_on_ticking(self)` 不接受参数，
   每 5 刻抛一次 TypeError；且缺少按刻数放大输出与 `AddPower` 前的在途刻结清。
   现在 `_on_ticking(self, elapsed_ticks=1)` 兼容新旧两版（无参=1 刻；5 刻则按 5 倍输出并推进采样），
   `_add_power` 在前置暴露 `slow_ticking` 模块时先 `FlushSlowTicks()`。
3. **红石炉新版 BatchWorkControl**：新版红石炉基类改成 `BatchWorkControl`：
   `AdvanceWorkTicks` → `FinishBatch()` → `run_once(recipes)` → 成功再 `try_start_next(recipes)`。
   原来覆写的 `run_once(self)` / `try_start_next(self)` 不接参数且不返回布尔值，会 TypeError 且不续批。
   现在两个方法都改为 `(self, recipes=None)`，`run_once` 返回 `True/False`，`base.try_start_next`
   调用做了新旧签名兼容（旧版只有 `self` 的签名会 TypeError 时退回无参调用）。
4. **版本检测卡死**：`version_check` 把"读不到前置模块"（加载顺序导致 `ImportModule` 返回 None）
   也永久缓存成失败，且 `entry.init_server` 失败时直接 return —— 真实游戏里本附属先初始化就会
   永远刷版本警报、绝不启动，且不再订阅前置 Loaded 事件。现在：
   - 版本状态三态 `ok / low / unknown`，只有 `ok`、`low` 才缓存，`unknown` 每次重读；
   - `entry` 无论版本状态如何都先订阅 `SkyblueTech{Server,Client}Loaded`；
   - `unknown` 时按 0.5s 间隔有限重试（20 次 ≈ 10s），期间前置就绪（或 Loaded 事件到达后
     `Recheck`）立即通过并启动；确认 `low` 或重试耗尽才进入常驻警报；
   - 新增 `ServerVersionState/ClientVersionState/Recheck` 供排查与热恢复。
5. **引擎接入缓存失效**：`server/engine_api.py` 不再从 `tooldelta.srv` 导入模块级的
   `CF = GetEngineCompFactory()` / `LEVEL_ID = GetLevelId()`（脚本包 import 时固定，真实游戏
   退出存档重进/切关卡后失效，MC Studio 新进程看不出来）。改为每次现取工厂与关卡 id、
   缓存按 level id 分桶自动清空；`capacitor_banks` / `debug` / `capacitor_bank_connections`
   不再直接 import `tooldelta.srv`。
6. **其它已核对兼容项**：`export.energy` 的 `RegisterEnergyProvider / CAPABILITIES` 协议未变，
   外部端点仍需 `storageIdentity/acceptsActivePush`（本模组已有）；8 台基础机器的配方类
   （`FreezerRecipe` 等）与客户端 UI 基类/工具函数签名未变；`SkybluePanelLib.json` 只新增了一个
   控件，`status_ring/info_panel/structure_not_finished_tip` 未变；加工台/枚举常量仍存在。

### 3. 已知但未改动（不影响运行）

- 新版前置的熔岩炉 `item_output_slots = ()`（改为纯流体产出），本附属仍按旧版给它分档加了物品
  输出槽与对应界面格子（产物只有流体，槽位闲置）。改它需要重生成方块容器与界面并调整槽位表断言。
- 新版前置的机器方块统一 `netease:block_entity: {"tick": false}`（走全局 tick）。本附属机器方块
  仍是 `tick: true`：新前置的 `on_block_entity_tick` 会按 `use_global_tick` 跳过我们（不会双 tick），
  只是每台每 tick 多一次引擎事件派发；保留 `tick: true` 是为了同时兼容旧版前置。
- tooldelta 缺失的 7 个符号已按 ModAPI 文档补齐（见第 1 节）：参考目录与 AdvancedMachines 副本的
  `srv.py` / `events/client/{__init__,sound,physx}.py` 一致，由 `test_tooldelta_compat.py` 守护。

### 4. 自检

- 新增/加强回归：`test_extra_machines`（只读 `@property` 配方缩放、红石炉参数签名）、
  `test_energy_cube`（无参 1 刻、`elapsed_ticks=5` 输出放大、20 刻采样、`AddPower` 结清在途刻）、
  `test_version_check`（`unknown` 不缓存、稍后可导入转 `ok`、`Recheck`）、
  `test_capacitor_bank`（引擎桩改为 `mod.server.extraServerApi` 现取工厂/关卡 id）。
- 新增 `test_tooldelta_compat`：静态解析两个脚本包对 tooldelta 的全部 import（含相对导入、星号
  重导出、包再导出），桩引擎导入后逐个调用 5 个组件获取器（校验工厂方法名与"每次现取当前关卡
  id"）、两个客户端事件的字段映射 / `cancel()` / 事件总线派发、两份副本逐字节一致。
- 新增 `test_radium_bridge`（真实 Radium 核心）见"Radium 能量兼容层接入"一节。
- 16 项自检全部通过；全脚本 `py_compile` 通过。
