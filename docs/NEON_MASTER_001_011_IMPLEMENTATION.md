# NEON-MASTER-001–010 + 011 实施与验收台账

本轮在双仓库 main 实施世界身份、写入保护、恢复和自然呼吸死亡修复。以下状态是源码实施状态，不代表运行验收通过。

| ID | 实施 | 剩余验收/缺口 |
|---|---|---|
| 001 | Scene 种群目录/列表和 Device 快照返回 worldId/worldEpoch；epoch 使用持久化 manifest revision；iOS 种群写入携带原始上下文，个体/分页 stamp 纳入 world identity | deviceStableId 仍依赖既有绑定/连接；独立恢复 epoch 与所有页面缓存键未统一；需真机 |
| 002 | 种群新增/移除/生境策略强制 worldId+epoch CAS，Pi 服务与本地 IPC 双层校验；NeonPack guided add 同步 | 旧二进制喂食/设置、其他 scene 和资源关联写入尚未全面迁移到显式世界身份；部分完成 |
| 003 | pending/activating 双阶段冻结 Scene 写入、BLE/LAN 设置与资源写入、IPC 种群/喂食；旧 session 不能冒用活动世界 | 本地 UI 与全部控制路径的竞态集成验证待执行 |
| 004 | 种群修改仍由 SQLite 事务保存；ACK 仅在 flush 成功后发出；flush 不确定则禁止再次保存、停止引擎，重启以 DB 为准 | 完整候选事务/journal 和故障注入未实现/运行；部分完成 |
| 005 | ownerHash、worldId、worldEpoch、request UUID 和 payload fingerprint 持久化；从原世界已提交快照查询 receipt，拒绝其他 owner，iOS 未确认请求不自动重发，可显式核对解除 | 32 条回执窗口，过期=unknown；UI 意图目前仅页面内存，非 app 重启持久化；绑定代际与跨通道实测待补 |
| 006 | 递归检查 vector/非有限值，先在 detached simulation 验证，再应用到 live；晚期失败候选不改变原对象；修正生境恢复后再 reconcile | 不是严格的一次原子对象交换；所有异常数据及失败路径尚未运行验证 |
| 007 | Python/Godot 增加 RNG、有限数值、嵌套/vector、revision 与回执边界检查；保留 schema1/schema2 和旧字段默认值 | 全字段双层 schema parity、所有损坏候选的跨层 fallback、降级验收待补 |
| 008 | world_rename/archive/restore，8 个可使用世界、24 个归档；只变更 manifest，保留文件；legacy/活动世界禁止归档；iOS 家长认证及确认，失败创建可归档 | 不提供物理永久删除，归档满需后续离线处理；损坏存档修复仍需维护流程；真机验证待执行 |
| 009 | OTA trial_roots 与已有离线 export/recover 纳入 archived，恢复到新目录、manifest revision 前进；可选外部 legacy 场景/生态配置及 resource registry references，引用仅供核对 | 既有稳定 launcher 需单独更新方能采用新 trial_roots；签名资源重装/恢复不自动授信；真实断电/备份恢复与所有外部根配置待验收 |
| 010 | 增加 Python world/owner/backup、Godot snapshot/air、Swift wire/stamp/archive fixtures | 本轮无法执行完整测试和实体跨世界通信/断电；未闭环 |
| 011 | 自然模式且 natural_death 且非 protected 时，空气不足可将健康降至 0；air_deprivation 归因；保护/禁死策略不受影响 | Godot 自然死亡与保护条件 fixture 已加，尚未运行；真实连续模拟需验收 |

## 兼容约束

- 新固件受管理世界的种群 mutation 必须携带 worldId/worldEpoch。旧客户端能读，但不能修改受管理世界种群；需同时更新 iOS。新版 iOS 遇旧固件时可用旧协议（缺 context）。不降低 owner 授权。
- worldEpoch 当前取 manifest revision，世界切换/归档/重命名使旧种群请求失效；原始回执读取可跨活动世界，但须原始 worldId/epoch/request/owner 匹配。
- 归档仅释放使用名额，不删除 DB，不改变活跃世界。归档不等同于异地备份。未完成创建的归档可以保留，但无有效快照不能恢复为可用世界。
- 离线工具原有命令：python3 -m services.world_backup export --source <world-master> --destination <new-backup> --confirm-stopped；可选 --legacy-scene-root、--legacy-ecology-root、--ota-root。recover 使用同一模块，将备份恢复到全新目录。恢复的 legacy-settings 与 resource-references.json 不自动覆盖外部运行设置或授权，需要人工核对并通过签名资源流程恢复。
- 不修改软件 release 请求、不发布 OTA；需要完成运行门禁及确认稳定 launcher 更新后才能发新版本。

## 实际验证

通过 GitHub 内容 API 读取并提交代码/测试。当前本地 git ls-remote 报 Could not resolve host: github.com，未找到 Godot 可执行程序；未运行完整 Python、Godot、Xcode 或实体设备回归。不得标记 11 项全部 closed。请以实际 CI/设备日志更新此表。


## 2026-11-30 剩余缺口补丁（001、002、004～007、009～010）

本节更新上表的实现状态，原记录保留作为审计历史。源码提交与运行验收分开，不以 fixture 存在代替 PASS。

| ID | 本轮补齐 | 剩余验收/边界 |
|---|---|---|
| 001 | 独立持久化 activationEpoch，supervisor 每次激活更新；manifest revision 保留独立 CAS；恢复时推进 epoch；设备快照缓存加入 world context | 全部页面缓存及设备重新绑定/恢复的真机验收待完成 |
| 002 | 种群、普通场景、生态活跃度/战斗/生命模式/平衡策略/寿命倍速写入均校验原始 worldId/epoch；BLE 喂食 BEGIN 扩展 epoch，后续流绑定 session，IPC 再校验；引导安装生物绑定用户确认时的原世界 | 设备全局图形参数及资源安装不属于单世界写入；旧 App 受管理世界的无身份写入被拒绝；双端联动与跨世界竞态待真机 |
| 004 | 独立模拟候选执行种群 mutation，SQLite 同一快照事务保存新状态和 receipt，成功后发布候选；保存不确定则冻结并退出，避免旧状态覆盖提交 | 持久化失败注入 fixture 已增加，尚未运行；喂食高频数据仍采用现有内存回执机制，不是每次投食都进行 SQLite 事务 |
| 005 | iOS Application Support 原子文件保存未确认种群意图，绑定 device UUID/owner slot/request UUID/world context；启动后通过原世界 receipt 查询，禁止自动重放；设备继续校验 ownerHash 和指纹 | 设备保留 32 条回执窗口，过期或不可确认仍返回 unknown；App 重启/进程终止、owner 重新绑定及多通道实测待完成 |
| 006 | Godot prepare/adopt：候选完整校验一次后在模拟边界替换持久化状态，保留指定运行参数并清理决策缓存；种群候选同样使用该流程 | Godot 实际编译、候选与持续模拟行为一致性、性能及异常路径待运行 |
| 007 | Python/Godot 增加真实快照必填结构、向量、环境、生命模式、计数、个体/配对/孵育引用、容量及 receipt 修订号校验；旧精简 fixture 保留基础校验；受管理世界禁止孤立 CLI reset/restore | 全字段 schema parity 未证明；Python 已有历史快照回退，但 Python 接受/Godot 拒绝时仍 fail-closed，不宣称自动跨层回退或降级兼容已验收 |
| 009 | 归档世界感知的 stable launcher 能力门槛；旧 launcher 且存在归档时拒绝进入软件更新；trial 阶段冻结写入；备份估算含 WAL/外部元数据、磁盘预检、恢复到新根目录并推进 epoch；恢复输出 legacy 配置路径及资源引用 | 实机 stable launcher 未更新；资源引用不包含签名包字节/私钥，不自动授信；外部配置路径需按恢复输出设置；完整断电/回滚验收待完成 |
| 010 | 新增 Python world epoch/喂食/场景/LAN 回归；Godot 候选保存失败、成功及重复请求 fixture；Swift scoped wire、receipt Codable、喂食 epoch fixture；Foundation 验证脚本纳入生态/战斗协议 | 仅已运行喂食 Python 套件；全量 Python、Godot、Xcode、真机 BLE/LAN 和断电验收均未确认 |

### 本轮实际验证

- 将线上 `services/feeding.py` 与 `tests/test_feeding.py` 原样复制到隔离临时目录，核对 Git blob SHA-1 分别为 `222a3dddf0a4132e8e14d27a919aa0bf6de1fe70`、`6bc8ca250bd1162c1f46eef7e0972dd717812cb4`。
- 执行 `python -m unittest discover -s tests -v`（仅上述隔离喂食套件）：9 tests, OK。
- GitHub 远程克隆仍无法解析主机；当前无 Godot、Xcode 及实际树莓派/iPhone 测试设备。其他 fixture 仅提交、未执行。不得据此标记完整验收通过。

### 部署和兼容性

受管理世界的新固件需要配套新版 iOS 才能执行新的 scoped 写入，旧固件保留旧协议。归档感知 launcher 属于稳定启动层，不会随普通应用 OTA 自动替换；应在设备上停止服务，使用审核过的新版源码按 `deployment/install_user_service.sh` 流程更新，再启动并验收。本轮不发布 OTA，不改现有 release tag。


## 2026-11-30 下一阶段：007 / 009 / 010 恢复与验收补丁

- 007：Python `load(before=...)` 提供最多 3 个保留快照的逐个读取（不越过 migration_floor / recovery_floor）。Godot detached prepare 失败后才尝试较旧候选；已通过 Godot 的候选必须先经过 SQLite head CAS、原库耐久备份、谱系 archive epoch 分叉和新快照事务提交，再 adopt。正常回退限于初始化身份、种群 revision/receipt、生境策略和存活 UUID 集一致的候选；否则拒绝，需本地操作员针对日志中的确切 head / snapshot 批准。不代表最近的健康、年龄、饲料、生态进展完全无损。软件 trial 期间拒绝降级恢复，交由 launcher 回滚。恢复审计保留在 metadata，Device.status 与 iOS 首页可展示旧 head → source → promoted。已提交故障回归，仍需真实 Godot 验证，不能宣称全字段 schema parity。
- 009：稳定 launcher 将所有 active / archived world DB、WAL 空间预算、已知场景/生态策略文件、bootstrap 请求纳入 trial 回滚；校验备份摘要与路径配置范围，先校验配置和所有 DB 后再恢复，trial journal 持续到整个回滚完成。配置以原环境路径恢复，若变更需先还原原环境。全局资源签名包、绑定、信任锚不纳入本次世界数据回滚。保留既有 WORLDSET=2 兼容标记，新增 TRIAL_CONFIG=1；服务和 iOS 会话及 UI 均阻止不满足条件的后续 managed OTA。新增 `deployment/update_stable_launcher.sh`，锁住 bootstrap.lock，拒绝未解决 trial、非法 Python 和 symlink，旧文件备份后 fsync + atomic replace。需设备本地明确更新，不自动替换。
- 010：新增 Python 恢复 head/审批/迁移 floor/trial、归档策略文件完整回滚与损坏备份拒绝、launcher capability、7 项 launcher installer 测试。Godot workflow 在真实 SQLite restart 后注入 Python 结构可读但 Godot 拒绝的负资源库存，检查恢复分支与原库备份。iOS 增加 recovery history 解码校验测试。

### 本轮实际执行
隔离 Linux 环境，原样复制 `deployment/update_stable_launcher.sh`（Git blob SHA-1 `746d062e9413c6eaaf8952bd2c1174a60814a20e`），`bash -n` 通过；以临时模拟 launcher 源码执行 7 项实际 shell / 文件 / flock 测试：首次安装、更新备份、重复执行、运行中锁、未结束 trial、语法错误、symlink，7/7 OK。新增同类自动化用例保存在 `tests/test_stable_launcher.py`。这不是设备上的实际安装，也不是完整 OTA 试运行。当前仍无法 DNS 解析 GitHub 克隆，未能运行完整 Python/Godot/Xcode/真机测试；其余 fixture 只提交未执行。

### 运维操作（不要在生产数据直接做故障注入）
在已审核最新源码的树莓派仓库根目录，停止实际使用的用户服务，执行 `bash deployment/update_stable_launcher.sh`，启动原本使用的用户服务。若设备有自定义 NEONOCEAN_RELEASE_ROOT，执行时沿用实际配置。脚本拒绝未结束 trial，不删除原有签名密钥，不切换当前 app slot。先备份完整 world set。若 Godot 日志明确提示 renderer recovery blocked 并给出 head/snapshot，先核对备份及可能丢失的已确认操作，只有明确批准该具体候选时，才在该世界根目录创建 `renderer-recovery-approval.json`，内容为 `{"head":实际head,"snapshot":实际snapshot}`；重启后仅用于匹配该候选的一次恢复。不要猜测编号或自动批准。完整验收前不发布 OTA。
