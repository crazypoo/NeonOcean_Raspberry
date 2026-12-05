# NEON-SHARED CORE3 — durable execution and acceptance boundary

日期：2026-12-05  
基线：`main` `f9b5bf67`；线上更晚的闭环2收口分支 `origin/integration/shared-core2-authoritative-chain` `75e2e994` 已作为兼容性参考检查。

## 本次一次性实施的闭环3内容

| 编号 | 内容 | 状态 |
|---|---|---|
| CORE3-001 | 统一执行 envelope：事件、请求摘要、世界作用域、基础快照 head、截止时间 | 已实现 |
| CORE3-002 | 将执行账本放入现有 `world.sqlite3`，与快照、V2 事件共用 `BEGIN IMMEDIATE` | 已实现 |
| CORE3-003 | 预提交 / 已提交阶段与事件唯一约束 | 已实现 |
| CORE3-004 | 快照 digest、snapshot id 与执行 receipt 的精确绑定 | 已实现 |
| CORE3-005 | Native evidence 绑定；没有证据的旧调用只能标记为 `reference` | 已实现 |
| CORE3-006 | Native closing 与请求摘要、事件 id、候选快照的再次核对入口 | 已实现 |
| CORE3-007 | 崩溃/断电后的只读恢复审计与 fail-closed 状态 | 已实现 |
| CORE3-008 | 跨设备 export/import 的主体、双向 owner、交割摘要校验 | 已实现为证据校验，不宣称双库原子提交 |
| CORE3-009 | 只读 acceptance CLI 与 Python 回归 | 已实现 |
| CORE3-010 | Python CI 接入 CORE3 回归门 | 已实现 |
| CORE3-011～020 | 活跃世界的跨所有者连续战斗/繁殖、全组共识、连续跨屏镜头、iOS 控制、真实 Pi/双机/三机和 OTA 发布验收 | 当前仓库仍缺少可安全替代的完整运行时或设备证据，保持未完成 |

## 权威边界

`services/shared_core3.py` 只负责把既有授权结果绑定到正式 SQLite 提交，不重新授予所有权、资源、捕食或繁殖权限。所有权、资源守恒、模式保护、设备能力和拓扑门仍由既有 V2/Native 路径负责。

旧的 V2 入口会自动生成 `reference` 账本记录；只有调用者提供经过校验的 Native closing 才会写入 `native` authority。这样不会把参考实现的成功误报成 Native 验收通过。

## 当前可验证范围

```sh
python3 -m unittest tests.test_shared_core3 -v
python3 -m py_compile services/shared_core3.py deployment/core3_acceptance.py
python3 -m deployment.core3_acceptance --root <world-root> --strict
```

`core3_acceptance` 只读打开 SQLite，不会恢复旧快照、回滚 head、修改设备或启动网络。`--strict` 遇到未完成的 `prepared` 执行或已提交 receipt/digest 不一致时失败。

## 未宣称的验收

当前环境没有 Godot 4.3、NeonOcean_iOS 工程及 Raspberry Pi 实机，因此不能把 Godot/Native/Swift 编译、断电实测、双/三设备在线交割、物理屏幕连续性、iOS 后台控制或 OTA 发布写成 PASS。CORE3 的实现闭环已接入现有 Python/SQLite 执行入口，但这些平台级验收仍须在线 CI、Xcode 和 Pi 设备分别完成。

