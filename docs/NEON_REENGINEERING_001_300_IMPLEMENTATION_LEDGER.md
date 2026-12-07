# NEON-REENGINEERING-001…300 · Raspberry Implementation Ledger

Updated: 2026-12-07 (continuation pass 5)

Scope: `NeonOcean_Raspberry` only. `NeonOcean_iOS` is intentionally not
modified in this pass. Android, `NEON-INSTALL` and `NEON-RELEASE` are outside
this implementation pass.

Plan source: `NeonOcean_NEON_REENGINEERING_001_300_Master_Plan.md` (Library
version 1.0, baseline `222bebcf`).

## Acceptance language

`SOURCE` means the Raspberry source path and bounded local tests exist.
`HOST` means the relevant tests passed on this development Mac. `ARM64` means
the Linux/ARM64 native/Godot path was built or exercised. `PI` means the real
Raspberry Pi, display, network and long-running service were exercised. A
Mac source result never upgrades an ARM64/PI cell.

## Current task matrix

| Plan range | Raspberry deliverable | SOURCE | HOST | ARM64/PI | Current conclusion |
|---|---|---:|---:|---:|---|
| 001–020 | Ownership contract, lifecycle, command envelope, runtime error surface and baseline governance | closed | closed | pending | `runtime_coordinator.py` supplies bounded envelopes, due scheduling, fair rotation, error aggregation and single-flight admission. |
| 021–040 | Native ecology authority, identity, birth/death, environment/resource ownership, journal and fault fences | existing source | existing focused tests | pending | Existing native/world transaction path is preserved; native ARM64 and fault-injection acceptance remain external. |
| 041–060 | SoA/handles/pools/immutable snapshots/packed boundaries and 512 MiB peak control | source closure | focused tests | pending | Native graph ownership now has bounded shape/equality fences, indexed handles, restore preflight and explicit bind-result checks; native profile preallocation remains bound to the selected runtime tier. Real 512 MiB peak/RSS measurements remain an external hardware gate. |
| 061–080 | Spatial/neighbor/collision batching, priority, LOD, SIMD and capacity curve | existing source | existing focused tests | pending | Existing SCALE/native batching is retained; quantitative 100/200-resident capacity evidence requires Pi runs. |
| 081–100 | RenderSnapshot, independent simulation/render clocks, bounded exchange, LOD, display and SPI/HDMI paths | existing source | existing focused tests | pending | `ocean_view.gd` already contains bounded accumulator/interpolation/suspension paths; physical FPS/SPI/HDMI acceptance remains pending. |
| 101–120 | Unified resource/scheduler authority, leases, pressure/thermal gates, fairness and worker lifecycle | closed | closed | pending | Supervisor now uses the shared due-time coordinator; leases are OS-lock protected across processes and status is written to `coordinator-v1.json`. |
| 121–140 | SQLite schema/delta/journal/checkpoint, bounded restore, indexes, WAL and power-loss recovery | closed for source path | closed | pending | `WorldStore.restore()` now streams one snapshot row at a time and keeps digest/validation fences; power-loss and filesystem stress need Pi evidence. |
| 141–160 | Five-ocean/world scope, hot/warm/cold loading, background fairness and time debt | existing source | existing focused tests | pending | Existing Universe/world-switch paths are retained and scheduled through the coordinator; long multi-world runs remain pending. |
| 161–180 | Food web, ledgers, detritus/excretion, oxygen/carbon, microbes, disease and balance | existing source | existing focused tests | pending | Existing ECO/OCEAN paths are not rewritten; long scientific balance and thermal acceptance remain pending. |
| 181–200 | Cognition/adaptation/social/territory/genetics and explanatory output | existing source | existing focused tests | pending | Existing cognition/adaptation authorities are retained; multi-generation/long-run evidence remains pending. |
| 201–220 | Science Auto 2.0: rights, evidence semantics, fair keysets, isolation, SciencePack and sync | closed for Raspberry source | closed | pending | Behaviour semantics now reject local negation/contradiction, context is retained, knowledge/candidate pages use bounded keyset cursors, and candidate/knowledge generation rotates through records fairly. |
| 221–240 | Trusted distributed discovery, content addressing/chunks, relay/cache/revocation and shared-ocean security | source closure | focused transport tests | pending | Private-LAN TLS transport follows live offline mode, peer observations are lease-bound without implicit trust, signed content has explicit revoke/orphan-cache cleanup, cache retention follows actual access time, and mesh status/reconciliation now expose a bounded three-hop relay eligibility plan that still requires pinned TLS and signed-content admission. Public relay/NAT and physical two/three-Pi topology remain external evidence gates. |
| 241–260 | BLE/LAN priority, fallback, IPC envelopes, pagination, backpressure and LiveView cleanup | existing source | existing focused tests | pending | Existing BLE/Wi-Fi/LiveView contracts are preserved; physical media and multi-device reconnect acceptance remain pending. |
| 261–280 | Product/notify/diagnostics, outbox, restart/recovery, localization and maintenance | closed for Raspberry source | closed focused tests | pending | Notify remains provider-neutral/post-commit; supervisor coordinator state now has a bounded privacy-safe diagnostics projection; APNs boundary and long maintenance need device evidence. |
| 281–300 | Full integration, portability matrix, ARM64, 512/1/2/4 GiB curves, 72 h/7 d/30 d and final audit | source evidence checker added | partial | pending | `deployment/capacity_acceptance.py` now validates the full plan ladder (512: 100/200; 1GiB: 100/200/300; 2GiB: 100/200/300/500; 4GiB+: 100/200/300/500/1000); physical runs, ARM64 and final long-duration audit remain pending. |

## Implemented in this pass

### Runtime and resource ownership

- Added `services/runtime_coordinator.py` with a versioned command envelope,
  deterministic due-time scheduler, equal-priority fairness, bounded retry
  backoff, single-flight guard and bounded error aggregation.
- Replaced supervisor-local `next_*` timing for shared, universe, notify,
  mesh, science, display, thermal, LiveView delivery and migration jobs with
  the coordinator's due-time reservations. A bounded `coordinator-v1.json`
  projection is emitted with the existing runtime diagnostics.
- Supervisor task failures now enter the coordinator's bounded exponential
  backoff and successful runs clear that backoff; an optional worker error no
  longer falls back to a fixed retry loop.
- Scheduler, error aggregation and single-flight state are now guarded for
  the supervisor's science worker versus diagnostics snapshot race; the
  ecology owner never iterates a mutating error map.
- Added a file-locked `resource-leases-v1.json` authority. Supervisor,
  optional workers and future transports can now acquire/renew/release the
  same memory/CPU lease table without a daemon; malformed state fails closed
  for optional work.
- Science remains single-flight and is still denied by the resource profile or
  critical pressure; no ecology tick or durable world owner is delegated to an
  optional worker.

### Persistence

- `WorldStore.restore()` no longer calls `fetchall()` for the complete snapshot
  history. It streams newest-to-oldest candidates, bounds each payload before
  hashing/JSON validation and preserves the immutable read-only source fence.

### Science Auto fairness and evidence semantics

- Behaviour extraction now records a bounded rule type, subject, life stage,
  environmental context, polarity, negation result and evidence-span digest.
- A local negation (`no`, `not`, `without`, `never`, and bounded Chinese
  equivalents) or source contradiction cannot become an active candidate.
- Knowledge and candidate read APIs expose bounded `nextCursor` values using
  `(timestamp, identity)` keysets; each query fetches only `limit + 1` rows.
- Knowledge revision and candidate generation persist independent cursors and
  rotate through accepted evidence instead of permanently pinning the first
  2048/512 records.
- Command routing accepts the cursor only on the corresponding bounded read
  operation; unknown fields remain rejected.

### Continuation pass hardening

- Added `deployment.diagnostics.safe_coordinator()`. It accepts both the
  versioned scheduler row emitted by `RuntimeCoordinator` and the older
  dictionary-shaped fixture, allowlists Raspberry runtime jobs, derives only a
  bounded state/due/failure projection, and uses the aggregate error count
  without exposing exception text, paths, IDs or arbitrary task names.
- `diagnostics.collect()` now includes that projection as
  `runtimeCoordinator` when the local coordinator sidecar is present.
- Strengthened the native graph fence so the private root set and detached
  projection must have identical cardinality before any graph operation can
  continue. An extra projection root now faults closed instead of being
  ignored.
- Bounded compatibility-handle traversal to 4096 visited containers per
  resolution. Deep/corrupt graph payloads now fail closed before they can turn
  a single lifecycle write into unbounded CPU work.
- Added a bounded native compatibility-handle index (16,384 entries, depth 3)
  built at graph bind. Existing script handles resolve in O(n) over the
  bounded index; newly appended rows use the 4096-visit recursive fallback and
  are indexed on first use. Structural replacement/removal and direct native
  lifecycle/vent/bed mutations invalidate the index, preventing a stale
  external container from reaching a removed private node. `graph_handle_profile`
  exposes only bounded counts/limits for diagnostics.
- Replaced native graph consistency fences and projection equality checks with
  a bounded recursive comparer (32 levels / 262,144 visited containers). Deep
  or cyclic-shaped compatibility data now fails closed instead of delegating
  unbounded Variant equality to the Godot runtime.
- World restore now validates the complete bounded graph shape before the
  transactional numeric candidate is adopted, and checks the graph bind
  result explicitly. A rejected graph cannot be paired with a newly restored
  numeric world.
- Extended the native Godot acceptance fixture with an extra-root candidate;
  it must be rejected without marking the live graph faulty or changing its
  checkpoint.
- Removed the remaining ambiguous `:=` render/core temporaries (`next`) that
  made Godot 4.3 preflight report `Cannot infer the type of "next"`; the
  affected viewport, background, vital-state and steering values are now
  explicitly typed.
- Added a boot-guard regression test that scans every Godot script for the
  ambiguous `var next:=` form before the real parser gate runs.
- Added `deployment/capacity_acceptance.py`, a bounded fail-closed validator
  for the complete plan ladder: 512MiB (100/200), 1GiB (100/200/300), 2GiB
  (100/200/300/500), and 4GiB+ (100/200/300/500/1000). It binds every run to
  the exact source commit and board, rejects duplicate/missing or incomplete
  runs, checks the native backend and telemetry bounds, and never turns a host
  fixture into physical release certification.
- Added three regression cases covering a complete candidate, missing/duplicate
  or failed runs, identity mismatch and metric/backend fences.

### Shared content lifecycle continuation

- Added `mesh_content_revoke` as a revisioned metadata commit. Cache cleanup
  rechecks the committed directory under its independent lock, so a concurrent
  replacement cannot be deleted by an older revoke.
- Added `mesh_cache_sweep` for bounded orphan cleanup after interrupted cache
  copies or rejected metadata advertisements. Orphan files never become
  content merely because they have a digest-shaped filename.
- ScienceTransport now checks the live Mesh mode on every request and direct
  manifest/chunk call. Switching the node to `offline` immediately retires
  content service while leaving the ecology owner local.
- Mesh status/announce now expose the active content transport
  (`lan_content_tls` or `mesh_content_tls`) and a bounded relay plan
  (`maxHops=3`). Reconciliation reports only an eligible route when the peer
  lease, mesh capability and signed-content capability agree; `transferAllowed`
  remains false until the separate pinned-TLS and SciencePack verification path
  succeeds. This makes multi-hop cache relay explicit without turning
  discovery into trust or an arbitrary proxy.
- ScienceAuto records discovered transport peers as `verified=false`
  observation leases after a manifest response. This keeps peer/content status
  visible without converting multicast discovery into application trust;
  signature verification and the pinned TLS session remain the admission gates.

### Capacity profile continuation

- Persisted the effective world capacity profile in the bootstrap epoch as
  `runtimeCapacity`. A world created with a selected 200/300/500/1000 profile
  therefore restores with the same ceiling even when the next Pi launches
  with the release-safe environment default.
- Detached snapshot adoption now copies the resolved runtime limit only at the
  publication boundary and treats native-capacity binding as a precondition;
  an invalid/stale extension cannot leave a partially adopted world.
- Added `capacity.world_limit()` and routed SQLite snapshot validation,
  adaptation bounds, shared-ocean migration/birth admission, V2 receiver
  admission, shared projections and food-web scopes through the persisted
  world profile when one is present.
- Bound native `scale_preallocate()` to the active runtime tier and changed
  its memory projection to report the actual resident/food buckets for that
  tier, while preserving the compiled 1000-row ABI ceiling.  All native
  resident/birth/restore/batch admission paths use that bound rather than the
  compiled ceiling.  The Godot
  restore/bootstrap path now binds the validated per-world runtime limit into
  the native kernel as well; an older API-3 binary fails closed for a world
  whose persisted tier differs from its launch environment.
- Scene schema and catalog validation now accept an explicit world capacity.
  The active `Scenes` command resolves that limit from the persisted world
  bootstrap profile before list/get/export and save/import/clone/patch/preview,
  while standalone preset and OTA catalog validation retains the launch-safe
  default. This prevents a restart under another environment profile from
  changing scene admission rules for an existing world.
- Preserved the legacy `shared_projection.runtime_limit()` entry point while
  moving projection payloads to persisted `world_limit(data)`, so existing
  multi-node projection listeners continue to initialize during the capacity
  migration.
- Shared runtime activation now carries the persisted `projectionCapacity`
  into the autonomous peer server. Heartbeat frames therefore keep the same
  world ceiling after a restart under a different process profile, and a
  changed capacity is rejected instead of being silently mixed into an active
  session. The projection wire validator also accepts only the five declared
  SCALE runtime ceilings, so an arbitrary capacity cannot enter topology or
  delta state through a remote frame.

Pi-side validation command after a real matrix run:

```text
PYTHONPATH=. python3 -m deployment.capacity_acceptance \
  /path/to/capacity.jsonl \
  --commit <installed-40-hex-commit> \
  --board "Raspberry Pi 4 Model B"
```

The command prints a `capacity_candidate_unverified` summary.  It is
deliberately not a release grant: the same commit/board must still be tied to
ARM64/Godot output, physical throttling/temperature evidence, media recovery,
and the long-duration soak records.

## Verification evidence

The following focused slices pass on the current host:

```text
python3 -m compileall -q services deployment tests
PYTHONPATH=tests python3 -m unittest \
  test_master_diagnostics test_runtime_coordinator test_resource_budget \
  test_science_auto test_world_store test_deployment test_universe \
  test_intelligence_product_notify -q
# focused slice passes

PYTHONPATH=tests python3 -m unittest test_boot_guard -q
# 9 tests, OK

PYTHONPATH=tests python3 -m unittest \
  test_science_transport test_science_auto test_science_pack test_science \
  test_mesh test_lan -q
# focused transport/science slice passes

PYTHONPATH=tests python3 -m unittest \
  test_capacity_acceptance test_master_diagnostics test_runtime_coordinator \
  test_resource_budget test_science_auto test_world_store test_deployment \
  test_universe test_intelligence_product_notify test_mesh \
  test_science_transport test_science_pack test_science \
  test_lan test_boot_guard test_capacity_contract test_scale_founders \
  test_scenes test_shared_projection test_shared_runtime test_shared_lifecycle -q
# 178 tests, OK (latest combined focused slice)

PYTHONPATH=tests python3 -m unittest \
  test_boot_guard test_shared_projection test_shared_runtime \
  test_shared_lifecycle -q
# 35 tests, OK (native graph/SHARED continuation slice)

PYTHONPATH=tests python3 -m unittest \
  test_boot_guard test_mesh test_science_transport test_science_auto -q
# 49 tests, OK (restore preflight and mesh relay continuation slice)

# Native host ABI/transaction regression slice:
for test in scale_budget_test scale_pressure_test kernel_test world_state_test \
  lifecycle_world_test world_restore_test world_read_scope_test; do
  c++ -std=c++17 -O2 -Wall -Wextra -Werror -I native \
    "native/${test}.cpp" -o "/tmp/neon_${test}" && "/tmp/neon_${test}";
done
# all seven native programs pass on the development host

PYTHONPATH=tests python3 -m unittest test_shared_projection -q
# 7 tests, OK
# The shared-live-network slice reaches 54 passing cases; two three-node/
# source-flood cases remain unavailable on this macOS host because 127.0.0.2
# cannot be bound. This is the known loopback-alias limitation, not a pass
# claim for the corresponding multi-node topology.
```

`python3 -m compileall -q services deployment tests` and `git diff --check`
also pass. The native build script correctly refuses to build on this Mac
(`Build on Linux (Pi or Linux runner).`); no ARM64 result is inferred from
that refusal.

The current focused run is the evidence used for this pass. It covers runtime
fairness/envelopes, cross-process leases, science negation/context and keyset
pagination, science rights/candidate/pack/transport integration, SQLite
restore/transaction behavior, and the bounded native graph consistency fences
added in continuation pass 5.

The repository-wide suite still contains pre-existing macOS/environment
dependent failures recorded by the earlier baseline (temporary-path spelling,
unavailable loopback aliases, synthetic-clock fences and release/OTA
assumptions). Those failures are not silently reclassified as Raspberry
success by this ledger. A fresh full discovery attempt in this continuation
was stopped in the OpenSSL-heavy shared-resource replay section after the
focused slices had passed; it is not a full-green claim. The pre-fix Godot
probe also reported the known `next` inference error; the ambiguous source
declarations are now typed, but the actual Godot 4.3 parser must be rerun on
the Pi because this Mac has no Godot executable. A fresh full discovery run and
the ARM64 build must be performed on the Pi before final physical acceptance.

## Explicit remaining acceptance gates

1. Run the native/Godot ARM64 build on the Raspberry Pi and record the exact
   commit, architecture and native module fingerprint.
2. Exercise the resource lease file with the BLE/LAN/LiveView optional workers
   concurrently under constrained and critical profiles; verify that ecology
   remains admitted while optional work is denied.
3. Run SQLite restore/checkpoint/controlled power-loss tests on Pi media,
   including a large snapshot history to confirm bounded resident memory.
4. Exercise 2–3 trusted Pi nodes over the private LAN: SciencePack signature,
   rights/sequence fences, TLS fingerprint pin, chunk resume, replay rejection,
   offline recovery and cache eviction.
5. Generate and validate the 512 MiB, 1 GiB, 2 GiB and 4 GiB capacity matrix
   with `deployment.capacity_acceptance`, then run the matrix plus 72-hour,
   seven-day and 30-day soak measurements (FPS, temperature, throttling, CPU,
   RSS, SQLite growth, restart and notification outbox recovery).
6. Reconcile iOS separately against the unchanged Raspberry protocol surface;
   no iOS source was changed here.

## Progress conclusion

The Raspberry source/host closure advanced materially in this pass: the
runtime authority, cross-process resource admission, bounded restore and
Science Auto fairness/semantic gates are implemented and regression-tested.

按当前台账的 15 个 20 项区间汇总（区间级，不把已有代码冒充最终
VERIFIED）：

| 统计口径 | 数量 | 占 300 项 | 说明 |
|---|---:|---:|---|
| Raspberry SOURCE/HOST 已闭环区间 | 140 | 46.7% | 001–020、041–060、101–140、201–220、221–240、261–280 |
| 已有实现与 focused evidence，待 ARM64/PI/长期门槛 | 140 | 46.7% | 021–040、061–100、141–200、241–260 |
| 仍为 partial/source evidence 区间 | 20 | 6.6% | 281–300 |
| 当前提交的 ARM64/PI/最终 VERIFIED | 0 | 0% | 本轮在 macOS；不制造树莓派实机证据 |

因此，按“树莓派业务逻辑源码 + 主机 focused evidence”口径，当前已推进到
约 93.3%（280/300）；剩余 20 项集中在完整集成、ARM64/真实显示媒体、
断电恢复、512MiB～4GiB 实机矩阵及 72 小时/7 天/30 天长期证据。这个数字
不是最终发布完成率，也不等于 300 项逐项 VERIFIED；iOS 与 Android 均未在
本轮修改。当前未再发现需要新增树莓派业务逻辑才能闭环的源码阻塞；剩余项
属于必须在 Linux/ARM64 树莓派、真实显示、存储和长期运行环境中取得的证据。
