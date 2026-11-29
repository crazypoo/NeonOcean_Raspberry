# NeonOcean 海洋馆全系统缺陷审计及下一阶段重构总计划

> 文档：NEON_OCEAN_MASTER_GAP_PLAN.md  
> 审计日期：2026-11-29（新加坡时间）  
> 专项编号：NEON-MASTER-001～080  
> 状态：计划与源码审计，尚未实施本计划中的业务修复  
> 目标：从功能丰富的数字海洋馆升级为可长期陪伴、可解释、可恢复、可持续演进的家庭海洋生态模拟产品。

## 0. 审计范围、证据和边界

| 项目 | 基线 |
|---|---|
| Raspberry 主线 | [e305f437](https://github.com/crazypoo/NeonOcean_Raspberry/commit/e305f437f29330efbb2fabeb697a44164b6b6900) |
| iOS 主线 | [a0ca2902](https://github.com/crazypoo/NeonOcean_iOS/commit/a0ca2902f3be25ece14f83ddba27f4dbc05e57a9) |
| OTA 发布请求 | software-v1.8.0-b8；审计时可读取该 Tag 下的文件，未独立核实 Release 资产、签名与运行结果 |
| 资源引擎 | 1.5.0 |
| 数据库 | SQLite schema 2；世界快照 schema 1 |
| 生物及区域 | 120 内置物种 ID、5 大洋、15 区域预设 |
| 食物网 | 1,813 条 diet 有向边；是游戏模型，不是逐条经过科学核验的自然摄食事实 |
| 温度模型 | 94 个区域专用 profile、2 个独立功能群 profile、24 个 shape fallback |
| 审计方式 | 通过 GitHub 读取相关核心源码、协议、数据、测试与发布流程，进行交叉静态检查及数据计算 |
| 验证限制 | 未完整克隆仓库、未运行本轮 Godot/Python/Xcode/硬件测试；未获取所有 CI check run；不声称全量逐文件审计或真机复现 |

分类：**D** = 源码中可直接确认的缺口/行为差异；**R** = 具有具体触发条件的风险，需复现；**G** = 明确的模型能力边界或待补充功能；**V** = 缺少最新可执行验收证据。P0 = 发布/数据安全或基础生命逻辑阻断；P1 = 核心体验/生态质量；P2 = 扩展、科普和工程改进。P0 不表示已有真实事故。

本计划继承 ECO-BALANCE、OCEAN-WORLD、NEON-LIFE、NEON-HABITAT 的成果，不重写已正确实现的功能，不因增加新功能而删除旧存档。既有专项中的 pending runtime acceptance 仍有效。

## 1. 已具备的基础能力

- Godot 2D 生物渲染、动作/捕食/合作/领地/繁殖、原生运动加速、纹理缓存、动态分辨率与热/内存降级。
- 观赏、宠物、自然三种生命模式；严格、自由、幻想三种独立生境策略。区域温度、海冰、光照、海洋雪、营养盐分层、上浮呼吸、有限适应与生态事件已有实现。
- 五池物质账本（食物资源、碎屑、消化储备、肠道废物、无机营养盐）、排泄/分解/死亡、虚拟寄生负荷；不等同于完整活体生物量守恒。
- 多世界独立 SQLite、首次配对初始化、检查点与校验摘要、备份及软件试运行回滚、离线迁徙有限路线。
- iOS owner/member 授权、BLE 喂食、BLE 授权 TLS LAN 通道、种群管理、设备状态、教育资料、NeonPack 签名与创作者信任。
- 内置食物网与区域目录数据同步、教育数据双端同步、协议及模拟回归脚本。签名 OTA 流程已包含区域环境及存档测试。

本轮静态数据计算：15 个预设的 seedPopulation 在预设初始水温中点、当前温度 profile 与 shape 呼吸规则下未发现冲突。此结果不证明所有出生位置、昼夜事件、环境变动、繁殖生境或长期生态均适合。

## 2. 核心发现与证据矩阵

下列链接固定至审计基线；行号为当时源码位置，未来修改后应以函数名定位。

| 证据 ID | 优先级/类型 | 发现、影响与源码依据 |
|---|---|---|
| E01 | P0/R | 种群写入只有世界内 population_revision、request UUID、speciesId，未显式携带 activeWorldId/epoch；不同世界 revision 可相同。Supervisor 会重启 radio/engine，连接隔离降低风险，但不能代替服务端世界身份 CAS。旧弹窗、延迟 LAN 请求及重新绑定必须验证。[population_mutate / population_set_policy](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ocean_simulation.gd#L327-L345)、[Scene 参数](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/services/scenes.py#L59-L102)、[supervisor](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/deployment/supervisor.py#L151-L175)。 |
| E02 | P0/D+R | 种群修改先改内存再 flush，失败回 save_uncertain；没有在该分支回滚内存。断电、磁盘满时提交状态不确定，后续自动保存可能提交已报错的操作；客户端需区分 pending、committed、failed，而不是重发。保留现有幂等语义。[feeding_ipc](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/feeding_ipc.gd#L72-L90)、[persistence](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/persistence.gd#L96-L136)。 |
| E03 | P0/D | 自然模式上浮呼吸超时的 air_step 将健康限制在 min(1, 当前健康) 以上；仅由该机制造成的窒息不能让健康从正数降至 0；death_reason 无专门空气不足/温度死亡原因。不是所有缺氧死亡都被禁止，水体低氧是另一机制。[regional_environment](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/regional_environment.gd#L123-L146)、[life_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/life_engine.gd#L632-L690)。 |
| E04 | P1/D | 当前 stress 每生物模拟秒自然下降 0.35，水体伤害/适应每 10 环境秒计算，健康在饱食时恢复（自然 0.015/秒）。多个伤害/恢复来源未由统一伤害归因处理，轻微持续压力可能被恢复掩盖；极端暴露与适应速度失衡需要曲线和长期测试。[life_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/life_engine.gd#L655-L690)、[ecosystem_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ecosystem_engine.gd#L599-L613)。 |
| E05 | P1/D | 现有五池不包含活体结构生物量：digest 将 20% 转为矿物、80% 计为呼吸输出；捕食及尸体通过 bodyInput/externalInput 注入五池。五池账本本身可以守恒，但不能据此宣称整个封闭海洋质量守恒；出生、生长、代谢、捕食与死亡缺少统一活体库。[ecobalance](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ecobalance.gd#L363-L465)、[material_ledger](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/material_ledger.gd)、[life_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/life_engine.gd#L614-L630)。 |
| E06 | P1/D | 可见生产者与虚拟资源池未统一：资源增长按 stock 自身数量、光照与矿物计算，而可见生物的 passive nutrition 按 food.is_empty() 固定增加饱食。可见生产者数量、死亡和虚拟资源产量不形成严格对应；需定义“视觉代理”与真实模拟生物，避免双计。[ecobalance](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ecobalance.gd#L473-L514)、[life_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/life_engine.gd#L664-L676)。 |
| E07 | P1/D+R | 生境入场主要看全局温度，生存/适应使用局部深度温度；内置生物多数仅有温度/shape profile，未统一检查盐度、深度、氧气、压力和有效活动空间。recommendations 目前优先基于区域与结构，不是全部实际生理校验。[habitat_reason](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ocean_simulation.gd#L235-L325)、[regional_environment](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/regional_environment.gd#L52-L91)。 |
| E08 | P1/D | 混养繁殖资源闸门仅作用于 natural，pet 直接 return room；混养的配对使用局部温度和全局氧气/水质，custom signed constraints 在不同调用层不完全统一。对于儿童宠物模式，应明确是有意简化还是规则遗漏。[regional_birth_room](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ecobalance.gd#L705-L751)、[breeding_habitat](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/life_engine.gd#L382-L399)。 |
| E09 | P1/D+R | 已受孕 brood 在海冰/岸边条件不满足或 spawn_child 持续失败时保留预约，没有统一等待上限、失败结果或主动救援；资源/生境改变后可能长期占据有限槽位。应尊重已经怀孕的个体，不能简单清空。[life_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/life_engine.gd#L718-L776)、[spawn_child](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ocean_simulation.gd#L153-L164)。 |
| E10 | P1/D | 食物网公开查询按静态 biome 成员过滤；runtime 在 free/fantasy 中可让跨区域内置种参与，individual_scope 返回当前 resident 集却没有 habitatPolicy/允许关系边，iOS 无法精确区分 strict 下区域外残留动物及 mixed 关系。模型 revision 1 与当前安装图 blob 不保证等于历史快照生成时的图。[food_web.py](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/services/food_web.py#L52-L112)、[runtime_region_spec](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ecosystem_engine.gd#L242-L259)。 |
| E11 | P1/G | 食物网自己声明 seasonal_migration、deep_chemosynthesis、physical_reef_construction、taxon_specific_parasite_calibration 未支持；有限季节窗口与离线三种鲸类路线不能等同于完整迁徙。深海依靠海洋雪与底栖转移，尚无独立热液喷口化能合成体系。[food_web_v1.json](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/data/food_web_v1.json)、[world_migration.py](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/services/world_migration.py#L23-L95)。 |
| E12 | P1/D | Device 查询只有 snapshotId、savedAt、recovered，无 worldId/epoch；缓存 2 秒属于既有设计。每个世界 SQLite ID 可重复，旧读响应/分页/离线展示必须有身份及时间戳。Supervisor 重启使缓存跨世界风险降低，不能直接断言跨世界泄漏已发生。[device.py](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/services/device.py#L57-L73)。 |
| E13 | P1/D | iOS 个体详情 attempted 后仅手动刷新，viewDidAppear 只开动画；返回详情、设备状态更新不自动刷新生物死亡/健康/关系范围。种群页 catalogPage 替换当前页而非合并，成功写入返回第一页；120 物种查找体验低。[NOIndividualViewController](https://github.com/crazypoo/NeonOcean_iOS/blob/a0ca2902f3be25ece14f83ddba27f4dbc05e57a9/NeonOcean_iOS/Features/MarineLife/NOIndividualViewController.swift#L42-L89)、[NOEcologyViewController](https://github.com/crazypoo/NeonOcean_iOS/blob/a0ca2902f3be25ece14f83ddba27f4dbc05e57a9/NeonOcean_iOS/Features/Ecology/NOEcologyViewController.swift#L338-L365)。 |
| E14 | P1/D | 区域世界 Scene.refresh 在更新 active/visual 后提前 return，跳过其后的 preview 到期/设置逻辑；区域世界的 scene 预览与“仅视觉”的约定存在缺口。历史场景规则仍不应重置区域种群/水质。[scene_engine](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/scene_engine.gd#L95-L133)。 |
| E15 | P1/D+R | 多世界 LIMIT=8，当前命令只有创建/切换，失败创建保留条目；缺少安全归档/删除/重试/恢复流程，长期使用可能耗尽名额。legacy 不能直接删除，需产品化管理。[worlds.py](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/services/worlds.py#L16-L80)。 |
| E16 | P1/D+R | 资源已安装后，iOS guidedInstall 遍历 catalog（最多100页）尝试添加；若引擎尚未刷新资源、容量不足或生境不合，最终仅 creator.installedCheck，缺少精准诊断及独立继续添加操作。legacy 无 habitat 的自定义 pack 可能由引擎自动生成，随后 guided add 再加一个，需复现并统一语义。[NOResourceOTAViewController](https://github.com/crazypoo/NeonOcean_iOS/blob/a0ca2902f3be25ece14f83ddba27f4dbc05e57a9/NeonOcean_iOS/Features/OTA/NOResourceOTAViewController.swift#L220-L260)、[apply_installed_species](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ocean_simulation.gd#L165-L184)。 |
| E17 | P0/R | Snapshot.restore 先 apply_fields 再验证 receipts、balance、regionalEnvironment；部分失败可留下已改内存状态。现有 persistence.start 失败即停止，降低实际损坏风险；任何未来热恢复/回退必须使用候选对象并原子交换，禁止继续用半恢复对象。[world_snapshot](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/world_snapshot.gd#L184-L266)、[persistence.start](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/persistence.gd#L19-L57)。 |
| E18 | P0/R+V | LAN 请求有 5 秒超时；GLib 回调若已开始执行，HTTP 超时不意味着业务未提交。TLS、owner 检查、现有写回执必须保留；补世界身份、跨通道幂等、pending/activating 状态统一冻结、撤销授权的竞态测试。不宣称发现认证绕过。[bluez_server](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/services/bluez_server.py#L398-L481)。 |
| E19 | P1/R+V | ocean_view 有 droppedSimSeconds、FPS、热降级、保存时间等指标，但缺少低配真机 72h+ 的明确生态时间推进和温控验收证据。低帧率不能默默改变生命节奏；100 生物与大图集必须有质量/资源预算。[ocean_view](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/render/ocean_view.gd#L185-L247)。 |
| E20 | P0/V | 本次签名 release workflow 含 Python、ARM64、Godot 区域及持久化测试，但不涵盖全部实体硬件验收；iOS Foundation-only + UIKit 局部 typecheck 不等于完整 Xcode/PTools 编译。跨仓库工作流 checkout Raspberry main 是浮动基线，历史重跑无法保证固定版本。[software-release.yml](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/.github/workflows/software-release.yml)、[neon-life-regression.yml](https://github.com/crazypoo/NeonOcean_iOS/blob/a0ca2902f3be25ece14f83ddba27f4dbc05e57a9/.github/workflows/neon-life-regression.yml)、[validate_protocols.sh](https://github.com/crazypoo/NeonOcean_iOS/blob/a0ca2902f3be25ece14f83ddba27f4dbc05e57a9/Scripts/validate_protocols.sh)。 |
| E21 | P1/G+R | 既有教育资料已区分 species/group，当前食物网有 1813 条游戏关系，94 区域专用 profile 不能当作每种生物精确生理资料；shape fallback 仍覆盖鲸、海龟等24种 ID。需要逐项 evidence grade、分类学 ID、来源日期及模型参数与科学事实分离，不直接为儿童把游戏关系当真。[ecobalance.gd](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/core/ecobalance.gd#L256-L310)、[species_education_v1.json](https://github.com/crazypoo/NeonOcean_Raspberry/blob/e305f437f29330efbb2fabeb697a44164b6b6900/godot/data/species_education_v1.json)。 |

## 3. 目标架构

不要求拆为大量进程，也不引入不必要的云服务。Pi 继续为权威模拟与持久化节点，iOS 负责操作、离线科普、监控与安全引导；所有写操作必须经过设备端统一授权、状态及身份验证。

```mermaid
flowchart TD
  I[iOS 管理与儿童学习] --> T[BLE / 已授权 TLS LAN]
  T --> A[授权、世界身份、幂等与命令回执]
  A --> W[世界事务与持久化]
  W --> S[权威模拟状态]
  S --> H[生境与局部水柱]
  S --> L[生命与繁殖]
  S --> F[食物网及物质/能量循环]
  H --> L
  F --> L
  L --> F
  S --> R[不可变渲染快照]
  W --> Q[版本化读模型/事件]
  Q --> T
  D[科学事实库及模型配置] --> H
  D --> F
  D --> I
  O[签名资源/软件 OTA] --> W
```

分层原则：
1. 世界身份 = deviceStableId + worldId + worldEpoch；状态版本区分 worldManifestRevision、populationRevision、snapshotId、catalogRevision；禁止互相替代。
2. 生态时间、年龄加速、动画时间、真实墙钟分开；暂停世界默认冻结，恢复不会补做不受控出生/死亡。
3. 科学事实、游戏参数、实际发生的模拟事件为三种数据，不能混用；内置与自定义 ID/版本清晰分离。
4. 增量快照/事件有边界和 schema 兼容；旧客户端不能写入未声明支持的能力。
5. 模拟不依赖 iOS 持续在线；不因渲染降级改变必要的生存/繁殖语义。
6. 家庭无网仍能喂食和使用本地生态；不上传孩子身份、位置或创作内容作为默认功能。

## 4. NEON-MASTER-001～080 实施任务

列说明：R = Raspberry，I = iOS，B = 双端。每项均须提交实现、自动化测试或明确测试限制、变更说明、兼容边界及验收记录。验收列中的阈值是建议工程目标，不是已测结果，也不是生态学公认阈值。

### 001～010：世界身份、事务、存档与高风险缺陷（优先 P0）

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 001 | P0 | B | 定义 worldId/worldEpoch/device ID 与各类 revision 的协议契约；两世界相同 populationRevision 仍拒绝错误目标写入。E01/E12。 |
| 002 | P0 | B | 所有种群/策略/场景/设置/喂食/资源关联世界写入建立身份和 capability fence；旧固件按显式兼容方案处理，旧请求不能自动改投新世界。 |
| 003 | P0 | R | 统一 pending/activating/ready/failed 状态机；切换期间所有非白名单业务写入冻结，覆盖 BLE 与 LAN 和本地 IPC。E18。 |
| 004 | P0 | R | 将内存种群修改、回执及数据库提交建成原子事务或可恢复 journal；磁盘满/超时/断电注入，避免返回成功却未保存、错误后重复生成。E02。 |
| 005 | P0 | B | request UUID 与命令 fingerprint、owner、worldEpoch 一起持久化；新增查询回执接口；重连只查询不重发，不得跨世界重放。 |
| 006 | P0 | R | 快照两阶段恢复：候选校验、资源/账本校验、原子替换；错误候选无副作用，覆盖无效 RNG、NaN、类型、循环/悬空引用。E17。 |
| 007 | P0 | R | 统一 Python/Godot 双层 schema/边界校验，明确可恢复/不可恢复版本；坏快照不覆盖旧有效快照；旧版导入与 downgrade 策略。 |
| 008 | P1 | B | 世界列表支持改名、归档、明确删除、备份恢复、失败创建清理；owner 二次确认，保留 legacy 与最后一个有效世界，避免 8 名额耗尽。E15。 |
| 009 | P0 | R | 全世界备份包含 DB、scene/ecology 设置、资源引用与 manifest；原子恢复，磁盘空间预检，恢复后验证 UUID 与独立策略。 |
| 010 | P0 | B | 建立统一 world-switch integration 测试：双端跨世界切换、旧连接、断电、恢复、无快照/损坏快照、不同策略和授权切换；零错误世界写入。 |

### 011～020：生命节奏、健康、呼吸与儿童陪伴

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 011 | P0 | R | 统一伤害系统：自然模式无保护个体在持续空气不足时能够正确死亡；宠物/保护策略保留健康下限。区分水中溶氧与空气呼吸。E03。 |
| 012 | P1 | R | 为热应激、冷应激、盐度、低氧、水质、饥饿、病害、捕食、衰老建立伤害/恢复原因累计；死亡原因选择可解释。 |
| 013 | P1 | R | 校准年龄倍速和实际生理/环境时间；避免加速年龄导致瞬间妊娠或因热降级导致年龄异常；实际 1/30/365x 对照。 |
| 014 | P1 | R | 有限耐温适应分物种/阶段、渐进暴露、健康与营养代价；极端偏离不增加能力、恢复适宜环境后衰减，严格/自定义约束不变。E04/E07。 |
| 015 | P1 | R | 24 个 shape fallback 温度及寿命/体型参数审计，保留不确定等级；功能群、代表种和物种不同模型；科学引用与游戏调参分开。 |
| 016 | P1 | B | 幼体—亚成体—成熟—衰老阶段、体型成长与食性切换；iOS 显示实际模拟年龄、倍速及预计剩余寿命范围，注明非保证。 |
| 017 | P1 | B | 陪伴模式/保护个体增强：命名、收藏、成长里程碑、亲密度与保留机制；自然模式保持真实死亡而不是无条件不死。 |
| 018 | P1 | B | 可解释健康预警与照护建议：环境风险、饥饿、缺氧、疾病、恢复；避免制造强迫性喂食，提示可关闭。 |
| 019 | P1 | B | 自然死亡、迁徙、人工移除和归档事件区分；纪念册/家庭树保留 UUID、出生/死亡及原因；儿童默认柔和呈现。 |
| 020 | P1 | R | 长期陪伴模型验收：跨日重启、停机、时钟回拨、快速年龄模式、保护/自然切换；正常默认环境不发生不合理开局大批死亡。 |

### 021～030：生境物理、局部环境与三种混养策略

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 021 | P1 | R | 建立内置物种 habitat profile：温度、盐度、深度、空气/光照、活动层、繁殖生境及 evidence grade；缺资料用明确标记的近似。E07。 |
| 022 | P1 | R | 入场、建议区域、出生/迁入和生存状态共享单一判定接口；区分基础硬限制、最佳环境、可耐受范围、风险警告。 |
| 023 | P1 | R | 使用局部水柱温度、氧、盐度、深度与物种活动范围交集进行判定；避免全局适配但随机出生在不可用层。 |
| 024 | P1 | R | 上浮、换气、深潜、返回安全层与可达路径；海冰开口及风暴条件实测，呼吸需求不被追逐/休息卡死。 |
| 025 | P1 | R | 主动趋温、趋氧、避险和迁层行为；有限适应不是永久变异，禁止幻想模式自动赋予不合理繁殖能力。 |
| 026 | P1 | B | 策略切换前预览已有生物受影响清单；strict 切回不删生物、清楚显示残留风险及可迁移/照护建议。 |
| 027 | P1 | B | 多原因诊断和建议环境排序，显示当前值、适宜/可耐受范围、风险等级；旧 reason 字段兼容，不因未来未知枚举整页失败。 |
| 028 | P1 | R | 增强水柱混合、局部营养、光衰减、盐度、气体交换、pH proxy；先明确模型单位和边界，不伪造真实传感器数据。 |
| 029 | P1 | B | 日夜/季节/热浪/低氧/海冰/风暴有开始、结束、恢复和历史；自然/宠物/观赏各自语义，明确儿童模式舒缓策略。 |
| 030 | P1 | R | 全 120 ID × 15 生境 × 3 策略的矩阵（5400 种组合），追加局部层、温度边界与 signed custom 测试；入场及推荐一致。 |

### 031～040：食物网、六池生物量和营养循环

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 031 | P1 | R | 审计 1813 diet 边，分类为物种证据、功能群、游戏近似、未支持；删除明显冲突前增加测试，不能把无证据等同于不存在。E21。 |
| 032 | P1 | R | 统一 diet graph、stock_options、手动饲料、过滤/刮食/捕食/清洁行为；不能将 shape 当作实际摄食依据。 |
| 033 | P1 | R | 建立活体结构生物量池，先以影子账本并行校准，再升级五池为六池；出生、增长、死亡、移除、迁入/迁出必须有对应通量。E05。 |
| 034 | P1 | R | 消化/同化/呼吸/生长/排泄物质分配，统一捕食后的 prey biomass 与残骸、捕食者实际摄入，防止重复注入或漏记。 |
| 035 | P1 | R | 区分可见生物与虚拟资源代理：生产者、浮游生物、磷虾等的可见实例和 stock 数量不能双计；光照/营养决定真实产量。E06。 |
| 036 | P1 | R | 氮/营养盐、碎屑、分解者、氧耗/产氧及外界输入输出守恒；深海雪、底栖食物与局部沉积通量。 |
| 037 | P1 | R | 密度依赖、资源限制、个体体型与能量需求、猎物避难所及低密度捕食效率；避免顶级捕食者瞬间清空低层生物。 |
| 038 | P1 | R | 开放/半开放/封闭系统的边界策略：有限资源补充和迁入、有界恢复；无隐性无限食物、无偷偷重生，灭绝仍为有效状态。 |
| 039 | P1 | B | 当前世界可用食物网 V3：policy + epoch + snapshotId + graph revision/blob，区分实际同居、可发生关系、已观察事件；兼容 V1/V2。E10。 |
| 040 | P1 | B | 账本与生态监控：每池开存、当前、输入/输出、残差、饥饿压力及营养趋势；误差阈值经单位/精度校准，测试不得靠自动归零掩盖偏差。 |

### 041～050：繁殖、种群、迁徙、共生及生态韧性

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 041 | P1 | R | 物种繁殖策略完善：卵生、胎生、卵胎生/代表模型、雄性育幼、出芽、变性、季节，缺证据不强行模拟。 |
| 042 | P1 | R | 配对/妊娠/育幼/产卵平台统一资格及资源预约；两亲本与局部水质都校验，pet 与 natural 差异明确。E08。 |
| 043 | P1 | R | brood 状态机处理等待、条件恢复、终止/损失与占位释放；禁止永久预约或凭空丢失后代。E09。 |
| 044 | P1 | R | 性别比、多代谱系、近亲风险和遗传多样性；不把游戏 genome 当作真实遗传模型，变异可解释且有界。 |
| 045 | P1 | R | 按生态位、体型、资源和繁殖能力计算动态承载量，保留硬 100 可见上限与 lineage 资源限制；可见与逻辑种群扩展另行设计。 |
| 046 | P1 | R | 灭绝、恢复与开放迁入闭环；用户手动移除尊重 managed 状态；自然迁入不能偷偷补回，濒危事件有统计。 |
| 047 | P1 | B | 自主季节行为与跨区域迁徙路线/停留/回归，先单世界行为后跨存档事务；保留现有离线迁徙安全约束。E11。 |
| 048 | P1 | R | 清洁、共生、竞争、寄生、群体防御及大型动物攻防；加入阶段、相对体型、动机及回避；非致死交互优先于无意义追杀。 |
| 049 | P2 | R | 珊瑚/海草/海藻生境构建、底栖栖所及深海热液化能合成扩展；新增能量/物质边界，独立预设和可选资源。E11。 |
| 050 | P1 | B | 生态韧性与多场景 soak：正常、少量掠食者、过密、无投食、封闭、低氧、气候事件、资源损失；统计恢复、灭绝、非预期死亡及趋势。 |

### 051～060：通信、资源、权限及软件 OTA

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 051 | P0 | B | BLE/LAN 共享 capability/version 协商、世界身份、请求去重、大小和超时规则；禁止失败后不安全自动 fallback 重发写入。E18。 |
| 052 | P0 | B | 切换世界/账号/家庭成员/绑定代数时取消旧请求、失效缓存与凭据，双端并发/重放/授权撤销测试。 |
| 053 | P0 | B | TLS 指纹与设备身份验证、票据到期/撤销、BLE proximity 喂食有效性与防抖；不把 RSSI 当精确距离；离线 BLE 保留。 |
| 054 | P1 | B | 统一可重试读、不可自动重试写、结果不确定/已提交/冲突/容量不足错误；回执查询、用户提示与状态恢复。 |
| 055 | P1 | B | NeonPack 资源安装与生物入场彻底分离：installed、engineLoaded、eligible、added；直接 species 查询替代遍历 100 页；legacy 自动生成语义统一。E16。 |
| 056 | P0 | R | 资源版本固定至个体与世界，升级/回滚/撤销创作者信任有明确语义；旧生物保留、缺依赖有降级，禁止旧资源绕过新签名限制。 |
| 057 | P1 | B | 创作者/家长授权、审阅、排队上传、断点、存储容量与兼容版本提示；已安装不可添加时给出准确原因及独立添加操作。 |
| 058 | P0 | R | 软件 OTA 完整预检：架构、磁盘、电源建议、当前世界状态、依赖、签名、版本单调；试运行验证存档及生态完整性，不仅检查进程 alive。 |
| 059 | P0 | B | OTA 发布固定 Pi/iOS/图资源 SHA，签名校验、全世界回滚、旧 app/新固件与新 app/旧固件兼容矩阵；渠道区分候选/稳定。E20。 |
| 060 | P0 | B | 统一安全回归：owner/member/unbound 权限、签名错误、重放、断电、损坏包、并发操作、容量和恢复，所有异常可观测且不泄露密钥。 |

### 061～070：iOS 用户体验、儿童科学教育及家庭使用

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 061 | P1 | I | 种群目录改为可分页追加、搜索、按大洋/种类/当前可添加过滤与收藏；支持 120+ 项，保持滚动和选中状态。E13。 |
| 062 | P1 | I | 详情刷新与缓存：viewDidAppear、有限可见期订阅、手动刷新；以 device/world/epoch/snapshot 作为键，过期明确标注。E12/E13。 |
| 063 | P1 | B | 统一当前世界状态卡：生境/生命策略/水温/氧气/容量及风险，设置前显示影响，切换成功后所有相关页同步更新。 |
| 064 | P1 | I | 生物添加向导：适宜环境建议、多原因诊断、数量、预期风险、繁殖/空间说明；幻想风险须清晰但不恐吓儿童。 |
| 065 | P1 | B | 修复区域世界场景视觉 preview 及到期；明确视觉场景和真实生境的区别，资源场景不意外生成或删除生物。E14。 |
| 066 | P1 | I | 完善连接状态、权限、OTA、首次向导及断线错误；统一 Loading/Empty/Error/Pending/Retry UI，减少不可解释的灰按钮。 |
| 067 | P1 | B | 科学资料证据管理：学名/分类/来源链接/更新时间/范围/证据等级，NOAA/OBIS/WoRMS 等来源逐条复核，不能使用未核实链接；自定义生物明确幻想。 |
| 068 | P2 | I | 儿童学习功能：观察任务、食物网探索、科学小卡、对比真实与模拟、离线资源；不声称模拟事件就是野外事实。 |
| 069 | P1 | I | 家长控制/儿童模式：删除世界、永久移除、OTA/授权等重要操作有确认；可关闭敏感死亡画面/提醒，不依赖生物识别作为设备端授权替代。 |
| 070 | P1 | I | UIKit Swift 6、VoiceOver、Dynamic Type、简/繁/英、iPhone/iPad 布局、后台恢复与低内存；真实渲染预览与 Pi 风格对齐；不大范围改 PTools API。 |

### 071～080：性能、可观测性、自动化及正式发布

| ID | 优先级 | 端 | 实施及验收 |
|---|---|---|---|
| 071 | P1 | R | 低配硬件基线（Pi Zero 2 W/Pi 3/Pi 4/Pi 5 或实际可用板卡），分辨率/内存/温控/功耗/SD 卡写入测量；不提前承诺支持所有机型。 |
| 072 | P1 | R | 模拟/渲染/存储时间解耦，热降级不任意改变生态秒；丢失模拟时间计数与原因、有限追赶、明确暂停语义。E19。 |
| 073 | P1 | R | 优化食物网/邻域/stock pressure 的重复扫描，按生态 tick 预计算或索引；保持确定性与 Native/纯 GDScript parity。 |
| 074 | P1 | R | 动态画质、纹理图集、分辨率、温度与低内存策略回归，100 生物和自定义资源压力下无无界增长或线程死锁。 |
| 075 | P1 | B | 本地诊断：结构化有限滚动日志、世界 epoch、软件/图/资源版本、帧耗时、生态 tick、保存/OTA 健康；可导出脱敏报告。 |
| 076 | P0 | B | 固定跨仓库 commit/fingerprint，建立 Python 全套、Godot 全套、ARM64 native、Swift Foundation、完整 Xcode Debug/Release 与 XCTest CI。E20。 |
| 077 | P0 | R | 15 生境确定性多种子测试和 72h/7d 真机 soak；比较物质残差、出生/死亡、资源耗尽、时钟、内存及恢复；不强制闭环生态永不灭绝。 |
| 078 | P0 | B | 实体 iPhone + Pi 验收：首次安装、配对、家庭成员、两通道、切世界、喂食、创作、断网、断电、OTA、低电/热降级、回滚。 |
| 079 | P0 | B | 发布门禁及分阶段试运行：合格构建/签名、至少一台实体设备、备份恢复、兼容声明、安装说明、回滚阈值；失败自动阻止稳定发布。 |
| 080 | P0 | B | 总验收台账与证据归档：记录 SHA、测试命令/环境/日志、真实设备、剩余限制、回归对照；未执行不标 PASS，未解决不标完整闭环。 |

## 5. 执行顺序与合并策略

建议分批，不要一次同时重写生态模型、协议和 UI；现有 1.8.0 作为基线，不因本计划自动发布新 OTA。

| 批次 | ID | 主要产出 | 进入下一批的条件 |
|---|---|---|---|
| A：安全与基线 | 001～010、011、051～054、076 | 世界身份、原子写入、自然呼吸死亡修复、固定构建与回执 | 数据安全负向测试、旧版快照/协议 fixture 通过 |
| B：生命及生境 | 012～030 | 生命时间轴、适应、生境判定及三策略 | 5400 组合、时钟/死亡/适应边界回归通过 |
| C：物质循环 | 031～040 | 六池影子账本、摄食和生产者统一 | 可复现守恒报告及新旧模型对照 |
| D：长期生态 | 041～050 | 繁殖、种群、迁徙和韧性 | 多种子长周期仿真，失败案例有解释 |
| E：产品及 OTA | 055～070 | 家庭体验、创作/资源、兼容、科普及安全 | 双端协议、完整 Xcode 和恢复测试通过 |
| F：性能及正式验收 | 071～075、077～080 | 最低可支持硬件、真机、稳定发布 | 所有 P0 实际运行证据齐全 |

协议迁移建议采用 reader-first：先增加可选读取字段及能力发现，再实现设备写端，最后启用新 UI；安全相关写入用显式版本/能力，不让旧客户端假装支持。数据结构变更通过迁移 fixture 和备份，不直接改生产 DB。高风险生态重构优先小范围分支/PR、合并后固定 SHA；若负责人指定直接 main，也必须小提交、可回滚、保持门禁，不允许跳过验证。

## 6. 验收矩阵与建议指标

| 维度 | 必须执行的验收 |
|---|---|
| 数据身份 | 同设备两个世界相同 revision/snapshotId；延迟旧请求、新连接、旧弹窗和跨通道重放均不能修改错误世界。 |
| 原子性 | 注入保存失败、磁盘满、进程被杀、重复请求；结果可查询且不重复添加/扣减，成功 ACK 必须对应可恢复的持久状态。 |
| 生态物理 | 15 生境、三种策略、三种生命模式，温度/氧/盐度/深度边界；允许进入≠适合繁殖。 |
| 生命 | 默认健康正常环境的陪伴寿命目标由产品先确定（例如数周至数月的可见成长）；自然年龄/捕食/病害可死亡，不自动替换同一 UUID。 |
| 数值 | 所有数值有限且有界；每个守恒池可追踪；残差阈值按数值单位和累计误差校准（现有五池参考 0.005 或按外界输入比例），禁止伪造平衡。 |
| 长期模拟 | 每生境至少3个固定种子；重点混养/极地/深海用 7 模拟日及更长周期；物理 Pi 72h/7d 分段实测。模拟加速与真实时间明确区分。 |
| 容量 | 100 可见个体及保留槽位、4096 lineage 等当前限制都不可越界；所有灭绝、休眠、归档均是有效状态。 |
| 性能 | 基准板卡/系统/显示分辨率明确；建议最低支持配置可持续目标 25～30 FPS（极端温控允许降低并报告）、无持续内存增长、无静默生态时间跳变。数值待硬件实测后定版。 |
| 通信 | BLE-only、同 Wi-Fi、Wi-Fi 切换、LAN 超时、BLE 断线、授权撤销、后台恢复、双端并发；无越权、无无意重复喂食或创建。 |
| 安装 | 旧 DB、旧资源、新旧客户端/固件、软件升级/回滚、资源升级/回滚、签名失败、损坏备份、断电；不破坏其他世界。 |
| UX/教育 | 搜索/筛选、生境原因、保护/自然说明、失败可恢复、VoiceOver/多语言；真实科学与游戏模型清楚区分，不把缺资料写成确定事实。 |
| 发布 | 固定 SHA、正式资产可下载及签名验证、完整 CI 日志、设备记录、备份/回滚演练；记录未支持项目而不是虚假 PASS。 |

## 7. 现有验证入口（应在仓库实机/CI 中实际运行）

Raspberry：

```sh
python3 -m unittest discover -s tests -v
# 从仓库根目录，使用项目支持的 Godot 4.3 版本
godot --headless --path godot --script res://tests/regional_environment_test.gd
godot --headless --path godot --script res://tests/persistence_test.gd
godot --headless --path godot --script res://tests/ecobalance_test.gd
godot --headless --path godot --script res://tests/ecobalance_soak.gd
```

iOS（在 Mac 安装相应 Xcode，设置实际模拟器 UUID）：

```sh
bash Scripts/validate_protocols.sh
xcodebuild -project NeonOcean_iOS.xcodeproj -scheme NeonOcean_iOS -showdestinations
NEONEOCEAN_TEST_DESTINATION='platform=iOS Simulator,id=<实际模拟器UUID>' bash Scripts/validate_preflight.sh
```

上述命令是现有测试入口，不代表本次已经执行。Native 编译和签名以现有 .github/workflows/software-release.yml 为准；不能在没有 ARM64 签名验证的情况下制造正式包。新增六池与世界 epoch 测试须接入相应 CI。

## 8. 验收台账格式（后续实施时复制，每项独立维护）

| ID | 状态 | 实现提交 | 运行环境/命令 | 证据链接 | 剩余阻断 |
|---|---|---|---|---|---|
| NEON-MASTER-001 | planned | — | — | E01/E12 | 待实施 |

允许状态：planned / implementing / code_complete / static_verified / ci_verified / hardware_verified / closed / blocked。静态通过、CI 通过、真机通过分别记录；涉及真机的验收没有真机证据不能 closed。若实现有明确的长期校准限制，状态不得用总体完成比例掩盖。

## 9. 范围控制与下一步

第一阶段不建议增加更多动物，也不建议为了“真实”把所有生物寿命统一缩短或让孩子必须频繁投食。优先保住已有世界、孩子熟悉的生物和原有操作；自然模式仍可发生自然死亡，宠物模式明确其简化规则。后续科学扩展需逐物种审阅可靠来源与游戏参数，不承诺还原真实海洋的全部物理和生物过程。

建议下一次实施：NEON-MASTER-001～010 + 011，先处理世界身份、原子性、存档安全和呼吸死亡缺口。并行建立 076 固定 CI 基线，避免后续生态大改无法确定回归源。六池模型、繁殖与迁徙分别推进，不以增加动物数量作为闭环指标。

本文件为审计与计划，所有 80 项初始为 planned；已存在部分能力作为实施基线。当前只写文档，不修改业务代码、签名配置、版本发布请求或 OTA 资产。
