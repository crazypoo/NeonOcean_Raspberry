# NEON-SHARED-001–100 — progress

Original V3 plan, 100 unchanged task IDs. I=implementation candidate; P=partial; O=open; V=verified. Weighted implementation V/I=1, P=.5, O=0. Existing paired phone LAN, single-device multi-world migration, LiveView and visitor projection pool are prerequisites, not evidence of a working shared ocean.

| ID | Original task | State | Original acceptance | Evidence / gap |
|---|---|---|---|---|
| 001 | 独立共享协议命名与版本 | I | 不复用手机控制票据 | Independent versioned wire name and separate capability/identity contract on both clients; no reused BLE ticket |
| 002 | 设备唯一身份及密钥 | I | 克隆镜像生成新身份 | Pi board-scoped key/certificate namespace and iOS ThisDeviceOnly Keychain identity; physical clone and Keychain tests pending |
| 003 | mDNS/DNS-SD 服务发现 | P | 同网自动出现 | Avahi publisher and bounded private-subnet browse CLI; automatic discovery loop and actual LAN testing pending |
| 004 | 最小发现元数据 | I | 无私有数据与凭据 | Exact minimal TXT allowlist enforced in Avahi publication/parser; random instance name, no private metadata |
| 005 | 签名握手及挑战 | I | 拒绝重放和冒充已知身份 | Bidirectional TLS proof exchange binds fresh single-use challenge and pinned peer; real socketpair regression authored, execution pending |
| 006 | TLS 连接策略 | P | 身份绑定并验证链路 | Pi lab mutual TLS 1.3 with exact certificate pin and Ed25519 identity binding; supervisor lifecycle and mobile integration pending |
| 007 | 信任域及受限访客策略 | P | 陌生设备无不可逆写入权 | Explicit offline certificate trust and restricted guest-only message allowlist; automatic trust-domain provisioning and revocation pending |
| 008 | 协议能力与限额协商 | I | 拒绝不支持消息 | Negotiated bounded capabilities and runtime frame limit, unsupported operations rejected by lab listener; hosted/physical validation pending |
| 009 | 速率限制与拒绝服务防护 | P | 恶意广播不拖慢本地 | Pre-TLS accept limit, bounded worker slots, proof admission, absolute frame deadline and heartbeat rate guard; adversarial LAN load pending |
| 010 | 默认开启及关闭开关 | P | 无需逐次询问且可立即退出 | Explicit opt-in standalone service with close path; default-on production preference and immediate supervisor/phone control pending |
| 011 | 大洋标识校验 | P | 不同大洋不自动连通 | Authenticated descriptor rejects different-ocean sessions; actual deployed descriptor and automatic join pending |
| 012 | 生境与区域兼容矩阵 | P | 仅开放可达迁徙边界 | Canonical ocean/biome membership; mismatched habitat restricts session to observation; true migration boundary matrix pending |
| 013 | 引擎与账本版本协商 | P | 模型不一致拒绝完整生态共享 | Engine/ledger mismatch classified restricted; real runtime version projection and complete ecology capability pending |
| 014 | 资源清单与物种能力校验 | P | 不支持物种受限 | Resource digest mismatch restricted; actual validated resource manifest and species-level mapping pending |
| 015 | 生命模式策略协商 | P | 宠物保护不可被覆盖 | Pet/view mode sets protective compatibility result; actual cross-device ecology interaction gate pending |
| 016 | 模拟时间比例与事件时钟 | P | 异质比例安全处理 | Bounded declared clock ratio and mismatch downgrade; actual event clock alignment pending |
| 017 | 会话状态机 | P | 重复发现只建立一个有效会话 | Unique peer session, fresh tokens and lease lifecycle in lab; repeated mDNS autojoin and topology lifecycle pending |
| 018 | 成员去重及拓扑版本 | P | 2–3 台顺序无关 | Session membership deduplication and monotonic local revision; distributed topology/version consensus pending |
| 019 | 协调器选举及 epoch | O | 旧协调器消息不可写入 | Not implemented in this shared-ocean scope |
| 020 | 心跳与自动加入门禁 | P | 手机离线也能合并 | Real lab heartbeat/leave protocol independent of phone; supervisor automated admission pending |
| 021 | 全局区域标识 | O | 不同设备无冲突 | Not implemented in this shared-ocean scope |
| 022 | 逻辑坐标拓扑 | O | 区域独立且相邻关系可计算 | Not implemented in this shared-ocean scope |
| 023 | 区域边界与入口 | O | 跨区位置映射稳定 | Not implemented in this shared-ocean scope |
| 024 | 深度及生态位映射 | O | 不把生物迁入不适生境 | Not implemented in this shared-ocean scope |
| 025 | 容量与生物密度预算 | O | 按区域真实容量累计 | Not implemented in this shared-ocean scope |
| 026 | 资源池区域所有权 | O | 每个池只有一个权威记账者 | Not implemented in this shared-ocean scope |
| 027 | 迁徙流量配额 | O | 远端拥塞自动限流 | Not implemented in this shared-ocean scope |
| 028 | 区域加入和删除 | O | 保留成员已有历史 | Not implemented in this shared-ocean scope |
| 029 | 跨区可见范围查询 | O | 只发送相关状态 | Not implemented in this shared-ocean scope |
| 030 | 拓扑变更回归 | O | 添加第三台不重置世界 | Not implemented in this shared-ocean scope |
| 031 | 所有权与位置分离模型 | O | UUID 在跨区时不变 | Not implemented in this shared-ocean scope |
| 032 | 权威状态修订号 | O | 拒绝旧快照写入 | Not implemented in this shared-ocean scope |
| 033 | 迁徙资格检查 | O | 生境、模式、负载及资源兼容 | Not implemented in this shared-ocean scope |
| 034 | 迁徙开始/结束协议 | O | 幂等事件只提交一次 | Not implemented in this shared-ocean scope |
| 035 | 初始状态快照 | O | 版本、资源及生物状态完整 | Not implemented in this shared-ocean scope |
| 036 | 增量同步及序列号 | O | 乱序重复可处理 | Not implemented in this shared-ocean scope |
| 037 | 远端副本插值 | O | 低频同步平滑显示 | Not implemented in this shared-ocean scope |
| 038 | 离开边界与进入动画 | O | 屏幕之间自然衔接 | Not implemented in this shared-ocean scope |
| 039 | 迁徙撤销及超时 | O | 无重复实体及卡死 | Not implemented in this shared-ocean scope |
| 040 | 跨设备鱼群及追逐 | O | 保持权威状态和无伤害策略 | Not implemented in this shared-ocean scope |
| 041 | 跨设备事件信封 | O | 事件 UUID、epoch、修订及签名 | Not implemented in this shared-ocean scope |
| 042 | 持久化事务日志 | O | prepare/commit/abort 可重放 | Not implemented in this shared-ocean scope |
| 043 | 幂等处理与冲突检查 | O | 相同事件不重复执行 | Not implemented in this shared-ocean scope |
| 044 | 跨区投喂事务 | O | 资源扣减和食用记录一致 | Not implemented in this shared-ocean scope |
| 045 | 跨区觅食与鱼群交互 | O | 避免重复竞争同一食物 | Not implemented in this shared-ocean scope |
| 046 | 跨区攻防资格 | O | 可信域和模式双重检查 | Not implemented in this shared-ocean scope |
| 047 | 跨区捕食死亡事务 | O | 死亡唯一且不得复活 | Not implemented in this shared-ocean scope |
| 048 | 领地与追逐交互 | O | 权限及区域规则正确 | Not implemented in this shared-ocean scope |
| 049 | 跨区健康事件 | O | 状态影响有界且可审计 | Not implemented in this shared-ocean scope |
| 050 | 事务故障注入 | O | 丢 ACK、断电、乱序均可恢复 | Not implemented in this shared-ocean scope |
| 051 | 繁殖兼容性检查 | O | 物种及策略匹配 | Not implemented in this shared-ocean scope |
| 052 | 后代归属规则 | O | 稳定可重放且无重复出生 | Not implemented in this shared-ocean scope |
| 053 | 亲代及血统引用 | O | 跨设备 UUID 保持 | Not implemented in this shared-ocean scope |
| 054 | 跨区出生事务 | O | 唯一出生和资源成本 | Not implemented in this shared-ocean scope |
| 055 | 营养与食物资源转移 | O | 双端账本只记一次 | Not implemented in this shared-ocean scope |
| 056 | 排泄物及碎屑迁移 | O | 保留物质种类与质量 | Not implemented in this shared-ocean scope |
| 057 | 洋流跨边界传输 | O | 通量按正式模型积分 | Not implemented in this shared-ocean scope |
| 058 | 在途资源与事务隔离 | O | 断网不双重计入 | Not implemented in this shared-ocean scope |
| 059 | 五池/六池兼容门禁 | O | 未验收模型不得切换 | Not implemented in this shared-ocean scope |
| 060 | 多区域守恒测试 | O | 含迁徙、繁殖、死亡和拆分 | Not implemented in this shared-ocean scope |
| 061 | 网络故障检测 | P | 单调时钟宽限与停止新事务 | Monotonic peer heartbeat deadline and connection termination in lab; distributed transaction freeze pending |
| 062 | 主动退出流程 | P | 结清或隔离在途事务 | Explicit session leave and bounded shutdown path; in-flight ecology transaction settlement pending |
| 063 | 异常分区拆分流程 | O | 恢复独立非受影响模拟 | Not implemented in this shared-ocean scope |
| 064 | 原属生物回归策略 | O | 不生成复制实体 | Not implemented in this shared-ocean scope |
| 065 | 远端副本清理 | O | 过期副本不能触发事件 | Not implemented in this shared-ocean scope |
| 066 | 未决事务恢复 | O | 保留证据直到安全判定 | Not implemented in this shared-ocean scope |
| 067 | 快照与日志对账 | O | 旧数据不覆盖新提交 | Not implemented in this shared-ocean scope |
| 068 | 重连 epoch 及修订验证 | P | 拒绝过期权限 | Fresh per-session token and sequence on reconnect plus local epoch rotation; distributed epoch and authority revision verification pending |
| 069 | 进程崩溃与断电恢复 | O | 持久化边界经故障注入 | Not implemented in this shared-ocean scope |
| 070 | 存档迁移与审计工具 | O | 分离后生命历史可追踪 | Not implemented in this shared-ocean scope |
| 071 | 屏幕物理拓扑模型 | O | 支持上下左右排列 | Not implemented in this shared-ocean scope |
| 072 | 屏幕尺寸与边框参数 | O | 物理像素比例校正 | Not implemented in this shared-ocean scope |
| 073 | 世界到屏幕映射 | O | 相邻边界对应一致 | Not implemented in this shared-ocean scope |
| 074 | 跨屏连续镜头 | O | 生物尺度及方向一致 | Not implemented in this shared-ocean scope |
| 075 | 接缝遮罩与过渡 | O | 避免突然跳跃 | Not implemented in this shared-ocean scope |
| 076 | 异分辨率刷新协调 | O | 不阻塞慢设备 | Not implemented in this shared-ocean scope |
| 077 | 物理排列校准界面 | O | 可手动确认位置 | Not implemented in this shared-ocean scope |
| 078 | 普通共享与拼接切换 | O | 不重建生态 | Not implemented in this shared-ocean scope |
| 079 | 热插拔与拼接降级 | O | 退出设备后画面恢复 | Not implemented in this shared-ocean scope |
| 080 | 实机双屏/三屏验收 | O | 录像及帧时间记录 | Not implemented in this shared-ocean scope |
| 081 | 共享能力协议 | O | 旧客户端兼容及状态回读 | Not implemented in this shared-ocean scope |
| 082 | 共享状态卡片 | O | 区分独立、合并、分离及异常 | Not implemented in this shared-ocean scope |
| 083 | 成员列表 | O | 展示可信状态和区域 | Not implemented in this shared-ocean scope |
| 084 | 生物来访状态 | O | 所有者及当前海域清晰 | Not implemented in this shared-ocean scope |
| 085 | 迁徙与生态历史 | O | 按权限查询 | Not implemented in this shared-ocean scope |
| 086 | 自动共享开关 | O | 关闭立即触发安全离开 | Not implemented in this shared-ocean scope |
| 087 | 访客策略与保护模式 | O | 限制危险交互 | Not implemented in this shared-ocean scope |
| 088 | 屏幕排列配置入口 | O | 调用拼接协议 | Not implemented in this shared-ocean scope |
| 089 | 事件类型和订阅契约 | O | 与 PushServer 共用 ID | Not implemented in this shared-ocean scope |
| 090 | iOS 并发、后台与离线回归 | O | Swift 6、iOS 17.0+ 兼容 | Not implemented in this shared-ocean scope |
| 091 | 双设备全流程实测 | O | 自动合并、迁徙、分离 | Not implemented in this shared-ocean scope |
| 092 | 三设备加入退出实测 | O | 不重置原有生命状态 | Not implemented in this shared-ocean scope |
| 093 | 网络丢包及延迟测试 | O | 限流与状态恢复 | Not implemented in this shared-ocean scope |
| 094 | AP 隔离和不同大洋测试 | O | 不误合并 | Not implemented in this shared-ocean scope |
| 095 | 恶意节点与公共 Wi-Fi 测试 | O | 私有数据与控制隔离 | Not implemented in this shared-ocean scope |
| 096 | 跨模式及资源差异测试 | O | 保护规则不被绕过 | Not implemented in this shared-ocean scope |
| 097 | 24h/72h 共享生态 soak | O | 守恒、死亡、繁殖唯一 | Not implemented in this shared-ocean scope |
| 098 | 多设备性能与热管理 | O | 本地 tick 及 FPS 达标或记录降级 | Not implemented in this shared-ocean scope |
| 099 | 旧版本 OTA 与共享回归 | O | 兼容与回滚真实验证 | Not implemented in this shared-ocean scope |
| 100 | 发布及功能开放门禁 | O | 无未解释严重错误，保留关闭开关 | Not implemented in this shared-ocean scope |

Batch 01: 2 I, 5 P, 93 O, 0 V; weighted 4.5%, verified 0%. Raspberry shared_contract.py (586bd8f, 298dd3a), shared_identity.py (ecd9c07), shared_handshake.py (1e93dfb), tests/test_shared_contract.py (cbf36ff). iOS matching contract (498a6f0), test fixture (23f4c00). Provisional limits 4 peers, 32 visitor projections, 16 KiB message, 15s lease, 10s challenge, 4 requests per peer and 32 globally per 10s. No discovery publication, listener, TLS, automatic joining or resident/ledger mutation yet; default production runtime remains closed, not a change to the eventual default-on user experience. No tests executed in this session, no OTA. Future work must bind signed identity to TLS, provision trusted domains, handle clone identity, and retain visitor-only fallback until actual shared authority and partition recovery gates pass.

Batch 02: 5 I, 17 P, 78 O, 0 V; weighted 13.5%, groups 75/45/0/0/0/0/15/0/0/0. Raspberry TLS (21f2277, f8fb1fb), discovery (73ff519), compatibility/session (41e9401), lab peer server/client (726e775, ecab83d), hardware namespace (83eff32, 6d74067), test fixture (f46ede4), lab runbook (e3e3715); iOS ThisDeviceOnly identity (21593fe). Lab only, manual private subnet and out-of-band public certificate pinning, no automatic production startup, no renderer visitors or ecology writes. Compatibility descriptor currently manually supplied fixture rather than runtime-derived authority. No tests executed in this session, no hosted/device verification, no OTA. Existing production supervisor, paired phone transport and single-world simulation unchanged. Next: actual test execution, supervisor lifecycle and default-on trust-domain discovery, runtime-derived descriptor, distributed topology and visitor projection adapter.
