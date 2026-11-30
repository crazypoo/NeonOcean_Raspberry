# NEON-MASTER-012～020 生命节奏、健康、呼吸与儿童陪伴实施台账

本次在双仓库 main 进行。以下是源码实施与运行验收的区分，未发布 OTA；未把测试 fixture 等同于 PASS。

| ID | 本轮实施 | 剩余边界 / 验收 |
|---|---|---|
| 012 | 新 health_history 按实际损伤累计 damage、近期 burden、恢复 recovery、最后损伤 last；热/冷、盐、低氧、水质、饥饿、疾病/寄生、捕食、战斗、空气不足、压力、适应及酸化；致死来源优先实际最后损伤，年龄独立归因；持续环境/呼吸风险不自动回血 | Godot 健康积分、死亡和旧存档回归待运行；衰老是年龄阈值事件而不是人工扣血 |
| 013 | 年龄1～365x与未加速生理/环境时间分开；妊娠和孵育进度最高30x，独立分数 credit 保存；繁殖间隔加入不随365x缩短的生理最短门槛 | 保持模拟步长而非墙钟；设备热降级可能减慢整个模拟，不强行追赶死亡/繁殖；需要真实 1/30/365x 和跨日验收 |
| 014 | 渐进耐温适应分阶段及功能群，幼体/老年0.5系数，珊瑚/藻等0.6系数，能量、营养和小额健康代价；极端失配或回归正常环境时衰减；strict/custom 不获得扩展 | 参数是游戏近似，不代表实测生理温度；阶段/种属级真实校准仍待补 |
| 015 | 原24个 shape fallback 固定为物种ID选择的既有参数；功能群及代表种标识；保留120种年龄表、科普与模型独立。下方为实际源代码审计 | 保守保留原数值，不声称24个独立实测耐温、体型、寿命均已科学验证；部分完成 |
| 016 | 派生幼体/亚成体/成熟/衰老阶段；维持原有内部 juvenile/adult/elder 和体型成长；iOS 显示实际模拟年龄、倍速及年龄相关剩余寿命范围（0.85～1.15倍模型参考值减当前年龄）；幼体绿海龟虚拟食物池混合食性 | 年龄估计不是寿命保证；仅完成一个明确阶段食性例子，未全面实现120种幼体食谱/可见捕猎边变化 |
| 017 | owner-scoped population_companion 使用现有 worldId/epoch/revision/UUID 事务及回执；昵称最多32码点、收藏、显式保护；收藏不免死，保护需主动开启并在取消前禁止人工移除；累计未加速陪伴运行时间；成长里程碑事件；每世界收藏最多100条并固定保留谱系 | 不设置强迫性亲密度评分/签到奖励；已离世收藏的取消功能未提供，达到100条需维护后续；保护不是科学模式默认 |
| 018 | iOS 健康损伤来源、累计恢复、近期主要风险与可关闭照护建议，无自动推送/重复喂食压力 | 模拟诊断而非真实海洋动物疾病诊断；严重度、提示节流与真机UX待验收 |
| 019 | 人工移除记录单独事件及年龄；死亡记录年龄和健康账本；迁徙保留UUID与原世界迁出/新世界迁入字段；收藏纪念册从生物页打开，已离世跳转家族树，离世/迁徙/移除区分 | 已收藏的记录不被常规谱系归档修剪；非收藏历史仍可按UUID查档；世界级归档不等于个体死亡 |
| 020 | Python 独立生命数据校验、Device 纪念册回归；Godot 生命周期、1/30/365x、分数妊娠限制、健康、显式保护、迁移/停机时钟边界、存档回归；Swift wire/model fixtures；软件发布原生门禁增加 life_test | 实际仅独立 Python 8/8 PASS；Godot、完整 Python、Swift/Xcode、真实多日连续运行和设备断电未确认；未闭环 |

## 原24个形态回退模型审计（既有数值，非新的科学测量）
全部温度为现有游戏模型适宜区间（°C），寿命为已有参考表的雄/雌年数，scale为渲染缩放单位不是米或真实体长。科普链接来自仓库已有编辑资料，不是这些温度/scale参数的证明，本轮未重新访问或验证其来源。物种教育 kind 与模型可信度独立。功能群 phytoplankton / zooplankton 原本已有显式模型，不计入24个回退；自定义包继续遵守申报约束。
| ID | 已有教育分类 | 温度游戏区间 | 雄/雌参考寿命年 | 渲染 scale | 已有教育引用 |
|---|---|---:|---:|---:|---|
| neon_fish | group | 18～29 | 5.0/5.0 | 0.48 | 暂无物种寿命引用 |
| shark | group | 10～30 | 15.0/15.0 | 1.08 | 暂无物种寿命引用 |
| orca | species | -2～28 | 30.0/50.0 | 1.15 | [已有科普来源](https://www.fisheries.noaa.gov/species/killer-whale) |
| blue_whale | species | -2～27 | 85.0/85.0 | 1.65 | [已有科普来源](https://www.fisheries.noaa.gov/species/blue-whale) |
| dolphin | group | 8～30 | 40.0/40.0 | 0.8 | 暂无物种寿命引用 |
| seal | group | -2～25 | 25.0/30.0 | 0.72 | 暂无物种寿命引用 |
| squid | group | 3～29 | 1.0/1.0 | 0.75 | 暂无物种寿命引用 |
| shrimp | group | 15～30 | 2.0/2.0 | 0.45 | 暂无物种寿命引用 |
| jellyfish | group | 5～29 | 0.83/0.83 | 0.68 | 暂无物种寿命引用 |
| clownfish | group | 22～31 | 10.0/10.0 | 0.54 | 暂无物种寿命引用 |
| seahorse | group | 15～29 | 4.0/4.0 | 0.58 | 暂无物种寿命引用 |
| octopus | group | 5～29 | 1.25/1.25 | 0.75 | 暂无物种寿命引用 |
| krill | group | -2～24 | 6.0/6.0 | 0.22 | 暂无物种寿命引用 |
| crab | group | 8～30 | 5.0/5.0 | 0.63 | 暂无物种寿命引用 |
| hermit_crab | group | 15～30 | 5.0/5.0 | 0.58 | 暂无物种寿命引用 |
| sea_turtle | group | 18～30 | 80.0/80.0 | 0.92 | 暂无物种寿命引用 |
| coral | group | 22～30 | 30.0/30.0 | 0.8 | 暂无物种寿命引用 |
| sea_anemone | group | 18～30 | 20.0/20.0 | 0.72 | 暂无物种寿命引用 |
| starfish | group | 5～28 | 10.0/10.0 | 0.58 | 暂无物种寿命引用 |
| sea_snail | group | 10～30 | 3.0/3.0 | 0.49 | 暂无物种寿命引用 |
| seaweed | group | 4～29 | 2.0/2.0 | 0.85 | 暂无物种寿命引用 |
| humpback_whale | species | -2～28 | 85.0/85.0 | 1.48 | [已有科普来源](https://www.fisheries.noaa.gov/species/humpback-whale) |
| pilot_whale | group | 5～28 | 40.0/60.0 | 0.89 | 暂无物种寿命引用 |
| sperm_whale | species | 2～28 | 60.0/60.0 | 1.52 | [已有科普来源](https://www.fisheries.noaa.gov/species/sperm-whale) |

静态统计：内置物种 120，显式温度ID覆盖 120，原 shape fallback 24，年龄表条目 120。该统计是源码审计，不是模型实际运行验证。

## 实际测试
隔离 Linux 原样复制 services/life_contract.py（Git Blob 0b8ea2b5f2a881f632fe662bb01e719863b71189）和 tests/test_life_contract.py（Git Blob 307801f5a95e32018816e92ab80cd314e008c280），核对一致后执行 python3 -m unittest discover -s tests -v，仅包含该独立套件，8 tests OK。覆盖兼容旧字段、现代数据、纪念年龄、非法昵称、非法布尔、超界/非有限数字、未知原因和非法账本。GitHub git ls-remote 仍报 Could not resolve host；没有 Godot 或 Xcode，其他新增 fixture 未执行。不要把独立数据校验通过当成全部生命周期验收。

## 兼容与部署
- 不提升 lifeProfileVersion 或 SQLite schema，不重映射历史年龄；可选字段缺失时使用旧兼容默认。
- 新版客户端仅在能力协商支持时开放 companion 写入和纪念册；所有写入经过现有 owner 及 world scope。
- 保护状态可以阻止自然死亡，收藏状态不可以。年龄范围仅考虑模型年龄，不代表未来环境风险、寿命保证或实时时间倒计时。
- 30x 生理进度上限、100条收藏和健康/适应系数为本轮设计选择，尚需实际运行校准。
- 无 OTA 发布、无设备实测。必须先完成完整回归与稳定 Launcher 验证再发布。


## 2026-11-30：MASTER-015 / 016 / 020 剩余缺口第二轮

### 015 — 物种模型审计
- 双端新增同字节 `life_model_audit_v1.json`（Raspberry `godot/data/`，iOS `NeonOcean_iOS/Resources/`），包含 120 个内置 ID、全部 24 个原形态回退模型的温度游戏区间、雄/雌成熟与寿命参考年数、渲染 scale、教育分类、分字段证据及阶段食性策略。静态统计：79 个已识别物种、33 个代表/待明确模型、8 个功能群；寿命参考本轮重新核对 4 个 NOAA 页面，其余不冒充实测。温度全部标 game_approximation，渲染 scale 全部标 art_direction，不能解释为真实摄氏适宜范围或米/公斤。
- NOAA 蓝鲸 80–90 年平均估计、座头鲸约80–90年、虎鲸雄/雌约30/50年、抹香鲸公开资料上限约60年。抹香鲸60年在游戏中仍是参考值，不宣称野生平均寿命。保留现有年龄参数和存档；不将一般科普引用当成每个参数的实测证据。
- 双端 audit Blob SHA-1 `5e039703721a240673517778bfffb932744b3cb4`。用实际线上文件独立静态检查120行、24个基础ID、寿命与温度表/scale、一致性、阶段猎物子集、分类标识及4个证据标识，全部通过；没有运行 Godot 来验证模型行为。

### 016 — 四阶段与阶段食性
- 新增 `godot/core/life_stage_diet.gd`：绿海龟、太平洋蓝鳍金枪鱼、大西洋蓝鳍金枪鱼、大西洋鳕鱼的幼体与亚成体具有独立的虚拟食物池和可见猎物子集。资料见 audit JSON（NOAA green turtle/Atlantic bluefin、DFO Atlantic cod、PubMed 23331149）。四个物种的阶段规则是保守游戏代理，不表示精确的野生年龄/体长转换界限。29个幼体及亚成体新增许可条目均是现有成年图的子集，20个阶段食物池条目均属于既有6池。未新增成年捕食边或无来源自定义猎物；剩余116个物种明确标为 adult_proxy，继续沿用成年虚拟池、禁止未成熟时的可见捕食。
- `growth_phase` 从年龄派生，在出生、运行、离线年龄变化及恢复时更新，兼容旧 stage 值；捕食计划、逃避/追踪、捕食执行、虚拟池补给压力和繁殖竞争使用同一阶段规则。抹香鲸以约30年（雌）/50年（雄）作为物理成长参考，不在性成熟时瞬间变成最终渲染体型；出生比例仍是艺术近似。体型不作为实测生物质量，现有物质账本不在本专项重算。
- iOS 显示当前阶段食物池、阶段允许的可见捕食/啃食、寿命/温度/食性的证据分类，兼容旧字段缺失，不改变原始年龄、UUID、存档 schema；与 Python summary 校验一致。
- 015 的审计与标记、016 的阶段引擎和协议已完成代码；独立实测耐温校准、剩余116个物种的真实阶段食谱、哺乳/幼体生态等不是已经完成的工作，后续有可靠资料才能继续细化。

### 020 — 验收门禁
- `godot/tests/life_clock_soak_test.gd`：每个1/30/365倍率推进24个模拟小时，分两段 JSON snapshot 恢复，检验 UUID/昵称/收藏、时钟回拨/停机、年龄与未加速陪伴时间、保护/自然死亡、幼体/亚成体/成年食性和抹香鲸生长。加入 Godot CI 及 software-release 门禁；这是 life clock 隔离测试，不是完整生态连续24小时。
- `tools/life_soak.py`：实际墙钟运行 supervisor + headless Godot + SQLite，独立新目录、隔离 XDG、端口和 NEONOCEAN 配置，无 BLE；记录样本与报告，检查年龄差、时钟/快照递增、宠物 UUID 保留、容量、健康和启动阶段非捕食死亡比例。阈值为项目测试选择，非科学阈值。新增 `.github/workflows/life-soak.yml`，四组 pet 1/30/365x + natural 1x、实际3分钟、途中重启；保留报告和日志。真机可按下方命令执行24～168小时。新增跨仓库审计文件 cmp 及 Python/Swift fixtures。
- 本轮实际执行：原样复制 `services/life_contract.py`（868db855718754035793911373d06d1a61d9f690）与 `tests/test_life_contract.py`（775f93b0efebf12863d1ae66968b5d095a0c30c8），git hash-object 核对一致，Python 13/13 PASS。Linux Swift 6.2.1 单独提取 NOLifeSummary（文件片段 SHA256 bd5ded2141196a23c290cc6979ccbb31933ac8cdd26391c71d67c94782466feb），使用 Swift 6/MainActor 默认隔离编译和运行11项，11/11 PASS；仅模型片段，不是完整 Swift/Xcode 工程。线上静态审计120/120 PASS。当前容器仍不能 DNS 解析 GitHub 且无 Godot、Xcode；没有确认上述 CI 结果、实际24小时/7天、多区域真机、断电、蓝牙与显示验收。020 仍未运行验收闭环。

### 真机隔离测试（需明确在维护窗口执行，输出目录不得已存在）
```bash
# 已审核最新 main、安装 Godot 4.3；仓库根目录。避免与日常海洋馆同时高负载运行。
python3 -m tools.life_soak --output /tmp/neon-pet-24h --hours 24 --restart-hours 12 --mode pet --rate 1
python3 -m tools.life_soak --output /tmp/neon-natural-24h --hours 24 --restart-hours 12 --mode natural --rate 1
# 可通过 --godot 指定真实可执行文件，通过 --biome 选择15个生境之一，通过 --rate 选择1/30/365。
```
上面是待执行的验收命令，不是本轮已执行结果。先备份正常设备数据，测试目录必须是新的；不会写入生产世界。结果查阅新目录的 report.json、samples.jsonl、engine.log；真实断电与图形/BLE需要另行设备验收。本轮未发布 OTA。
