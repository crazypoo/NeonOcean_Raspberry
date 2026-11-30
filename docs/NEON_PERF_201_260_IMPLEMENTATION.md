# NEON-PERF-201–260 V3 — execution ledger (initial measurement batch)

Baseline: d26073ae5d961ea790090724d1141395f0807069. No ecology semantics, capacity, save schema, native ABI or ledger authority changes in this batch. No physical performance or closure claimed.

| IDs | State | Evidence / next gate |
|---|---|---|
| 201 | implementing | Existing seed 17 fixture plus initial species counts and three resource hashes; full resource/seed reproducibility needs runtime proof. |
| 202 | partial | Headless tick p50/p95/p99/max, NOT frame histogram or FPS. Real graphical measurement still required. |
| 203 | partial | Existing movement/ecology/life/neighbor/food/pursuit/snapshot/behavior/integration/native counters exported; dedicated ledger span pending. |
| 204–208 | pending | Reuse health, LiveView and soak tools; CPU/memory/thermal trends, boundary calls, draw calls, encoder costs, IO still require matching measurements. |
| 209 | partial | Seeded final counts exposed, not proof of mass conservation or deterministic event sequence. |
| 210 | implementing | JSON schema validation, explicit comparable baseline comparison and CI artifact. No absolute shared-runner timing gate; no measured baseline supplied. |
| 211–230 | pending | Existing native path is not complete native ownership; reference parity and five-/six-pool gate before migration. |
| 231–240 | pending | Existing sim pipeline and fixed tick are reusable; inspect correctness and measure. |
| 241–250 | pending | Depends on DISPLAY-001–020 contracts, same-scene visual comparison; no scope shortcut. |
| 251–257 | pending | Reuse thermal, graphics, diagnostics; iOS actual state and budgets require both repositories. |
| 258–260 | hardware blocked | Pi 4B/5 and 24/72-hour actual runs required. |

Run on a disposable fixture, not household state:
```sh
NEONOCEAN_PERF_OUTPUT_DIR=/tmp/neon-perf bash deployment/perf_benchmark.sh script
# On same board, engine version, thermal conditions and backend/config:
python3 -m deployment.perf_report candidate.log --output candidate.json --baseline baseline.json
```

Record build SHA, board, OS, cooling, current throttle, engine version and repeat runs separately. Relative gate compares the same backend and fixture; a native-versus-script experiment requires separate analysis, not forcing mismatched evidence through this gate. Reported component spans may overlap. Headless results do not imply graphical FPS. Existing NEON-MASTER scientific acceptance, official five-pool authority and OTA release gates unchanged.

## Second batch — PERF-202/205/217/220/221
- Actual graphical process-frame intervals: bounded 240-frame window, p50/p95/p99/max and histogram in engine health; no GPU timing claim. Headless reports intentionally do not pretend to be FPS.
- Native calls per tick and total benchmark counts distinguish packed batch calls from scalar bridge calls; no byte-copy or allocation claim. Render snapshot copies telemetry with the same worker fence.
- Native neighbor snapshot invalidated before validation; rejected arrays cannot expose stale prey slots. Finite previous steering checked. No ABI version bump; optional method is capability checked.
- Experimental indexed neighbor broad phase uses bounded native storage, stable original slot accumulation and full SIMD scan for dense neighborhoods. Enable only with NEONOCEAN_NATIVE_INDEXED=1; default unchanged until same-hardware A/B and runtime parity. Native pure-kernel fixture covers dense/sparse/negative/duplicate coordinates. Existing precise species-aware hunting remains scripted; shape-based native attack is not enabled.
- No changes to authoritative creature UUID/lineage, food consumption ordering, reproduction, combat, respiration, lifespan or ledger. 211–216, 218–219, 222–230 remain open beyond existing implementation. No real hardware run; CI and native test results pending. 204/206–208 reuse existing diagnostics and LiveView evidence, do not mark closed without collected data. 209 science/210 regression gates not closed without real runs.

## Third batch — source-level improvements and executed host evidence
- 203: separate timed spans for combat planning/resolution, territory, social and periodic resource/balance step, reset per simulation tick. The balance span measures balance.step only, not every ledger mutation. The spans are subsets of ecology time, not additional elapsed time.
- 205/215: skip allocating packed bridge buffers on the script-only path; cache the mode/intensity hunger threshold for each movement tick (no changes to individual hunger). Native bridge still constructs packed arrays and canonical dictionaries are still script-owned.
- 209: benchmark reports five-pool residual and strict six-pool shadow gate after the timed interval. The synthetic stress fixture is not a qualifying natural ecology soak. Five-pool authority unchanged. No new ecological assertions claim pass from this output.
- 217/220/221: GDExtension regression case explicitly selects indexed path, compares to script steering, rejects malformed snapshot and checks stale prey access. Actual Godot execution still pending.

**Executed isolated host test for commit 04878ef36f829602524b690229cf76d248bad2b4:** exact header Git blob e8670e4d9192b8ee5ec82787a9228ca43e8b79aa and test Git blob 904b9851ff528318ccd34077777fd993faa641e6 were reconstructed locally and verified with git hash-object. On x86_64, g++ -std=c++17 -O2 -Wall -Wextra -Werror and separate -fsanitize=address,undefined build both executed with exit 0. The test's historical output says scalar/SIMD; on x86_64 the NEON branch is not compiled. This is scalar/indexed parity plus sanitizer evidence only, not ARM64, Godot, GDExtension or measured Pi speedup.

No task 211–230 is declared fully closed. Native authoritative ownership, durable UUID slot map, dirty event output, serialization, migration of combat/social/reproduction/respiration/health/resource logic remain substantive work, not replaced by instrumentation. Indexed broad phase remains opt-in. No iOS change or OTA.

## Fourth batch — default indexed steering, execution evidence and exact threat prefilter
- User requested default-on index: GDScript loader and new C++ kernel enable indexed steering unless NEONOCEAN_NATIVE_INDEXED=0. Older API 3 libraries lacking the optional setter retain their existing scan; NEONOCEAN_NATIVE=0 remains a script fallback. This supersedes the earlier experimental opt-in default. Existing dense SIMD fallback retained.
- The species-aware hunting path still uses the reference spatial grid; skip candidates outside the actual 165-unit neighbor radius, non-eligible/non-escaping targets and same-species targets before expensive pure encounter predicates. This does not change the predicates of NeighborSolver.solve_one or the candidate accumulation order. No new shape-only hunting path.
- Engine health and headless report distinguish requested, available/enabled, and actually executed index batches. The native food/steering A/B benchmark has a separate synthetic predation-disabled fixture, explicitly labeled; default stress retains predation. Run NEONOCEAN_PERF_OUTPUT_DIR=/tmp/neon-perf bash deployment/perf_benchmark.sh index-ab; compare the two reports manually on the same board/temperature (normal regression comparison rejects differing config intentionally). Normal native-v2 stress need not report extended=true when hunting is active. Rebuild the native library to use the new default.
- Prior CI for cffee4b queued at inspection; no integrated/physical pass asserted. All previous open tasks remain open except source-level default switch. No change to population limit, life/ledger authority, iOS protocol or OTA.

## Fifth batch — persistence, render pressure and bounded pipeline
- 208/249/250: save capture, JSON write and store subprocess durations reported separately. Store invocation includes SQLite processing and commit, not a direct fsync measurement. Derived trophic species union skips already-admitted species predicates; output sorted and same semantics (no individual eligibility or authority change).
- 230/238/247/249: detached spare snapshot reuses equal appearance metadata; visual event overflow counted, not an authoritative event log. No change to persisted life events. Render heartbeat reads detached balance flags during async simulation.
- 252–255: reset dynamic scale hysteresis on user/thermal/memory/target changes; use average CPU span across window for upward decision, not final frame. Existing pressure protection and requested values retained. Diagnostics expose current vs historical throttle flags, scalar frame percentiles and save/native counters without arbitrary fields.
- Source tests added for dynamic resolution hysteresis; no Godot or Pi execution claimed. The full original 60-task plan remains open, including native ownership and scientific kernel migration, DISPLAY-dependent rendering, iOS extension and hardware certification. No OTA.

## Sixth batch — exact native steering in hunting worlds (211/215–218/220–224)
- Read-only native CSR candidate/authorized-threat batches now implement schooling and escape steering even when hunting is active, using reference grid traversal order. Exact species, habitat, life stage, cooldown, health and combat eligibility remain authored and evaluated in the existing GDScript rules. Shape masks cannot authorize exact escape. No attack/feeding/ledger writes move into native code.
- Optional API 3 capability; default on when existing indexed mode is enabled and the library supports it. NEONOCEAN_NATIVE_EXACT=0 or NEONOCEAN_NATIVE_INDEXED=0 retains reference hunting steering; malformed batch falls back to reference solve. Existing no-hunting native sorted index remains unchanged. exactNeighborsUsed distinguishes the grid-fed native exact path from the native sorted index.
- Regression fixtures cover asymmetric threat authorization, malformed duplicate/out-of-range slots, empty rows, script parity and cadence retention. Runtime GDExtension tests are pending; no FPS or closed task claim. Native UUID authority, persistence, capture resolution, life and resources still open. No OTA or iOS protocol change.

## Seventh batch — indexed food and compact movement (213/214/220/222/223)
- Native food SoA mirror uses a sorted x broad phase, exact radius, stable lowest-slot ties and the existing sequential consume flag. Dense and sparse fixtures compare indexed and full-scan selections. Authoritative consumption and resource ledger still commit in script; hunting mode retains script food selection. No duplicate-resource claim or persistence change.
- Compact movement returns one Vector4 instead of allocating a PackedVector2Array per call; explicit world x/y bounds fix the legacy non-wrapping migratory air route discrepancy. This pure final transform is available in natural/hunting mode with the new optional capability and existing native extended flag. Nonfinite output or unsupported method falls back; legacy integration is only used where its hard-coded bounds match. NEONOCEAN_NATIVE_COMPACT=0 disables compact movement. This is a scalar bridge call, not yet a full batched movement pipeline (the ordered state dependencies remain).
- Added tests for consumption, ties, radius boundary, index/scan equivalence, explicit bounds and malformed integration inputs. Independent tests not yet run at commit time; no physical performance claim. No native write authority, reproduction, breathing, health or resource ledger migration asserted.

## Eighth batch — durable identity and age math (212/216/228)
- Pursuit cache now stores target UUID, not mutable array position. Snapshot-local UUID-to-row resolution is rebuilt alongside the live map and cleared on world adoption/reset. Existing invalidation on membership or flag changes is preserved. Native state is still a transient read-only mirror, not a stable native authoritative slot store; 212 remains partial.
- Native age_batch performs double-precision age/companion/stage/growth calculation, including exact threshold and long-lived ages. Life engine may use it with NEONOCEAN_NATIVE_LIFE=1; default remains script pending full paired natural-life validation. Per-row inputs are rechecked before applying, with reference fallback. Death and health decisions, resource-funded growth, genetics, broods, lineage and emitted events retain script ordering. No clock or save schema change. 228 partial, not full health migration.
- Independent host tests for preceding 1548c21 were executed on exact Git blobs 50dc4b30330c185fbd9733da3969b06c7f6b72aa and 98ea48ee54015cad209ae1fcbf02aca44b16fb15: g++ C++17 -O2 -Wall -Wextra -Werror, and separate ASan/UBSan both PASS on x86_64. This does not cover Godot bindings, ARM NEON or latest age changes until separately run.

## Ninth batch — physiological and social numeric paths (225/226/227)
- Optional API 3 capabilities under existing NEONOCEAN_NATIVE_LIFE=1: double-precision air debt/recovery, batched relation decay, batched remaining gestation duration. Legacy libraries and default script mode remain compatible. Native formulas do not authorize breathing access, injury, social graph membership, egg handoff, offspring placement, or resource transfer. Those decisions/commits retain reference ordering. Air transition is a scalar bridge (not a proven performance improvement), social and gestation are packed batches. Tests cover partial recovery, legacy behavior, debt cap, signed affinity decay, long incubation and invalid outputs. No CI/hardware pass claimed at commit time. 225–228 remain partial.

## Tenth batch — stable native age-state slots and revision fencing (211–219/228)
- Native ResidentState owns validated runtime age-domain snapshots in stable UUID slots, separate from the current dense order. Removed slots may be reused only under a new revision. Duplicate UUIDs, invalid rows and stale revisions are rejected; world adoption clears the native cache. A versioned resident_checkpoint exports UUIDs, stable slots and input values. It is a diagnostic/reconstruction format, not a new durable world schema. Canonical SQLite snapshot remains authoritative and can reconstruct native state. Existing age opt-in invokes this path where supported, verifies UUID and inputs before consuming the proposal, with legacy API and reference fallback.
- Native state is still a validated calculation snapshot; it does not yet own persisted lifecycle state, movement, health, ledger or birth/death transactions. 211–219 remain partially implemented; 219 specifically is runtime checkpoint export and reconstruction, not independent durable serialization. Tests cover slot reuse, reorder, duplicate UUID, stale revisions, invalidation and recovery. No build or physical claim at commit time.

## Eleventh batch — resource proposals and ordered event audit (229/230)
- Six-stock recycling demand is available as an optional double-precision native batch under NEONOCEAN_NATIVE_LIFE=1. Actual resource removal, nutrient deposition, overflow and material ledger mutations retain the existing sequential script transactions. This is a limited numerical migration; it neither replaces the five-pool ledger nor qualifies the six-pool model for authority.
- Authoritative life events receive a monotonically increasing sequence assigned after payload merge. Optional schema-1 event_sequence persists with the existing bounded history; old unsequenced histories can restore, and malformed/nonmonotonic sequences reject candidate restoration. The separate bounded rendering queue stamps a transient visual sequence and reports first/last/omitted counts; it is not the durable event ledger. No changes to event delivery permissions or external notification protocol.
- Added native recycling and persistence event-sequence fixtures. Full health, territory conflict resolution, birth transactions, native resource authority, native durable state and complete event reconciliation remain open. No CI/physical claim at commit time.

## Twelfth batch — condition integration and host test evidence (228)
- Stress and energy/rest proposals are batched in double precision with native life opt-in. Per-row UUID and original condition values/flags are checked before use; the original rest event ordering is retained and energy is rechecked after event emission. Health injury/healing, causal histories, hunger, disease, protection and death remain authoritative script operations. No native life default switch or timing claim.
- Host evidence for c43445c: motion_kernel.h c8cbd7f62f429cad6a24760ae17712d4271bfd4f, life_numeric.h dfc52aaeb5535bdb71cfb8327a7833668f30fd36, resident_state.h 6743cf61a5dcdcf054f68e71046a5fb4a1aa4f26, kernel_test.cpp 6403ff89328efc6a7955b61dec2bba9bb0df6c63 all matched git hash-object. On x86_64 C++17 -O2 -Wall -Wextra -Werror and separate ASan/UBSan both executed successfully. This is isolated native math/slot coverage, not Godot binding, whole-world parity, ARM64 or Pi FPS. Condition changes in this commit need their own tests.
