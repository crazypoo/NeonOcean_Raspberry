# NEON-REENGINEERING-001…300 · Raspberry Implementation Ledger

Updated: 2026-12-06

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
| 041–060 | SoA/handles/pools/immutable snapshots/packed boundaries and 512 MiB peak control | partial | partial | pending | Existing native graph/snapshot path remains functional, but the planned full ownership migration and peak measurements are not claimed closed. |
| 061–080 | Spatial/neighbor/collision batching, priority, LOD, SIMD and capacity curve | existing source | existing focused tests | pending | Existing SCALE/native batching is retained; quantitative 100/200-resident capacity evidence requires Pi runs. |
| 081–100 | RenderSnapshot, independent simulation/render clocks, bounded exchange, LOD, display and SPI/HDMI paths | existing source | existing focused tests | pending | `ocean_view.gd` already contains bounded accumulator/interpolation/suspension paths; physical FPS/SPI/HDMI acceptance remains pending. |
| 101–120 | Unified resource/scheduler authority, leases, pressure/thermal gates, fairness and worker lifecycle | closed | closed | pending | Supervisor now uses the shared due-time coordinator; leases are OS-lock protected across processes and status is written to `coordinator-v1.json`. |
| 121–140 | SQLite schema/delta/journal/checkpoint, bounded restore, indexes, WAL and power-loss recovery | closed for source path | closed | pending | `WorldStore.restore()` now streams one snapshot row at a time and keeps digest/validation fences; power-loss and filesystem stress need Pi evidence. |
| 141–160 | Five-ocean/world scope, hot/warm/cold loading, background fairness and time debt | existing source | existing focused tests | pending | Existing Universe/world-switch paths are retained and scheduled through the coordinator; long multi-world runs remain pending. |
| 161–180 | Food web, ledgers, detritus/excretion, oxygen/carbon, microbes, disease and balance | existing source | existing focused tests | pending | Existing ECO/OCEAN paths are not rewritten; long scientific balance and thermal acceptance remain pending. |
| 181–200 | Cognition/adaptation/social/territory/genetics and explanatory output | existing source | existing focused tests | pending | Existing cognition/adaptation authorities are retained; multi-generation/long-run evidence remains pending. |
| 201–220 | Science Auto 2.0: rights, evidence semantics, fair keysets, isolation, SciencePack and sync | closed for Raspberry source | closed | pending | Behaviour semantics now reject local negation/contradiction, context is retained, knowledge/candidate pages use bounded keyset cursors, and candidate/knowledge generation rotates through records fairly. |
| 221–240 | Trusted distributed discovery, content addressing/chunks, relay/cache/revocation and shared-ocean security | partial | focused transport tests | pending | Dedicated private-LAN TLS ScienceTransport is bounded and verified; public relay/NAT and two/three-Pi topology are intentionally not inferred or claimed. |
| 241–260 | BLE/LAN priority, fallback, IPC envelopes, pagination, backpressure and LiveView cleanup | existing source | existing focused tests | pending | Existing BLE/Wi-Fi/LiveView contracts are preserved; physical media and multi-device reconnect acceptance remain pending. |
| 261–280 | Product/notify/diagnostics, outbox, restart/recovery, localization and maintenance | existing source | existing focused tests | pending | Notify remains provider-neutral/post-commit; supervisor exposes aggregate coordinator diagnostics; APNs boundary and long maintenance need device evidence. |
| 281–300 | Full integration, portability matrix, ARM64, 512/1/2/4 GiB curves, 72 h/7 d/30 d and final audit | partial | partial | pending | Source integration is in place, but the final physical matrix is not honestly closed on a Mac checkout. |

## Implemented in this pass

### Runtime and resource ownership

- Added `services/runtime_coordinator.py` with a versioned command envelope,
  deterministic due-time scheduler, equal-priority fairness, bounded retry
  backoff, single-flight guard and bounded error aggregation.
- Replaced supervisor-local `next_*` timing for shared, universe, notify,
  mesh, science, display, thermal, LiveView delivery and migration jobs with
  the coordinator's due-time reservations. A bounded `coordinator-v1.json`
  projection is emitted with the existing runtime diagnostics.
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

## Verification evidence

The following focused slice passes on the current host:

```text
python3 -m compileall -q services deployment tests
python3 -m unittest \
  tests.test_runtime_coordinator tests.test_resource_budget \
  tests.test_science_auto tests.test_world_store -q
```

The current focused run is the evidence used for this pass. It covers runtime
fairness/envelopes, cross-process leases, science negation/context and keyset
pagination, science rights/candidate/pack/transport integration, and SQLite
restore/transaction behavior.

The repository-wide suite still contains pre-existing macOS/environment
dependent failures recorded by the earlier baseline (temporary-path spelling,
unavailable loopback aliases, synthetic-clock fences and release/OTA
assumptions). Those failures are not silently reclassified as Raspberry
success by this ledger. A fresh full discovery run and the ARM64 build must be
performed on the Pi before final physical acceptance.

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
5. Run the 512 MiB, 1 GiB, 2 GiB and 4 GiB capacity matrix plus 72-hour,
   seven-day and 30-day soak measurements (FPS, temperature, throttling, CPU,
   RSS, SQLite growth, restart and notification outbox recovery).
6. Reconcile iOS separately against the unchanged Raspberry protocol surface;
   no iOS source was changed here.

## Progress conclusion

The Raspberry source/host closure advanced materially in this pass: the
runtime authority, cross-process resource admission, bounded restore and
Science Auto fairness/semantic gates are implemented and regression-tested.
The plan is **not reported as 100% complete** because ARM64, physical Pi,
display/media, multi-node and long-duration acceptance are evidence gates that
cannot be manufactured from this Mac checkout. The implementation is ready
for that Pi acceptance pass without changing iOS or Android.
