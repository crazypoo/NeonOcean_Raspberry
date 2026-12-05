# NEON-SHARED closure 4–6 implementation checkpoint

日期：2026-12-05  
主线基线：`d2040f7876a6a9c42ac53bc46ed9ef8013fc56a2`  
线上 CORE2 参考：`origin/integration/shared-core2-authoritative-chain` (`75e2e994`)

本次把 SHARED 的后三条关键纵向路径接成一个受约束的运行态门禁，不把观察状态、拼接状态或物理证据误当作跨设备生态写权限。

| 闭环 | 已实施内容 | 当前边界 |
|---|---|---|
| 4：同网协调、分区与区域所有权 | `shared_auto.Auto.status()` 输出 closure46 mesh 状态；利用当前已认证投影、membership epoch 和 roster 生成 `independent/partitioned/rejoining/cohort_ready`；分区和重连都要求重新校验；`writeOwners` 永远为空 | 真实双/三 Pi 网络、自动信任授予和跨设备生态写事务仍需设备与完整 Native/Godot 运行证据 |
| 5：拼接显示与手机控制 | 精确 layout/tile revision、完整活跃 cohort 和呈现状态门禁；提供 iOS 17+ owner-control capability；现有 Godot `shared_observation.gd` 的 tile camera 继续只读 | 当前仓库没有 NeonOcean_iOS 的完整 Xcode 工程，不能宣称 Swift/Xcode/真机后台控制完成 |
| 6：长时、断电、OTA、发布 | 增加 2–3 节点、72h 以上、CI/Native/Godot/Swift/SQLite 软件检查及 OTA/断电等物理检查的证据 manifest 校验和统一 release gate；CLI 只读消费 runtime mailbox | 没有真实 Pi、断电日志、72h/OTA 证据时 gate 必须保持 pending；不会生成伪造证据 |

## 默认行为

已实现的 closure46 状态汇总会随现有自动共享 worker 默认运行；显式关闭仍由现有 owner control revision/pause 门控制。任何状态都保持 `ecologyWrites=false`，不改变既有所有权、资源、Native closing 和 SQLite 事务授权。

## 新入口

```sh
python3 -m unittest tests.test_shared_closure46 -v
python3 -m deployment.shared_closure46 \
  --runtime <private-runtime> --world-id <world-id> --world-epoch <epoch>
```

严格验收需要真实运行态和物理证据：

```sh
python3 -m deployment.shared_closure46 \
  --runtime <private-runtime> --world-id <world-id> --world-epoch <epoch> \
  --physical-manifest <manifest.json> --strict
```

## SHARED-001～100 总账

本次没有因为新增门禁而虚增原始验收等级。当前原始任务账本仍为：

- V：40
- P：59
- O：1（SHARED-080）
- 加权实施/验收进度：`(40 + 59 × 0.5) / 100 = 69.50%`

closure 4–6 的软件门禁已落地，但 080、091–093、095、097–100 等需要真实屏幕、双/三 Pi、长时生态、断电、OTA 和 iOS 工程证据的任务仍保持 P/O，直到对应证据实际产生。
