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
