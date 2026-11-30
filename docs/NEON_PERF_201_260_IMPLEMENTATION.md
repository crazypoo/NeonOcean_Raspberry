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
