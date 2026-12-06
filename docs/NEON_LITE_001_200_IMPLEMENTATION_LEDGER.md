# NEON-LITE-001…200 Implementation Ledger

Updated: 2026-12-06

Scope: `NeonOcean_Raspberry` only. iOS list loading and UI alignment are a
separate project. Installation/release packaging is intentionally deferred.

## Baseline and acceptance language

Current source baseline: `506f9706eb8bcce81861562702be4f8c84b4d36c`.

`SOURCE` means code and tests are present. `HOST` means the relevant local
tests ran. `ARM64` means a Linux/ARM64 native/Godot run. `PHYSICAL` means a
real Raspberry Pi and display. The last two cannot be inferred from this Mac.

| Range | Closure target | Source | Host | ARM64 | Physical |
|---|---|---|---|---|---|
| 001–020 | resource probe, profile, budget, state, leases, bounded protocol | SOURCE | HOST | pending | pending |
| 021–040 | native compact ownership, dirty views, batching, scale curves | partial (existing native stats/SoA/index contracts retained) | existing native tests | pending | pending |
| 041–060 | Godot compatibility, low-memory renderer, cache/scale/idle policies | SOURCE (profile/env/render integration) | parser/tests pending tool | pending | pending |
| 061–080 | world hot/warm/cold and background admission | partial (resource admission fences optional background) | existing worlds/background tests | pending | pending |
| 081–100 | SQLite cache/checkpoint/streaming/recovery | SOURCE (bounded connection pragmas; durability unchanged) | world-store tests | pending | pending |
| 101–120 | Python/BLE/LAN/IPC backpressure and bounded client contract | partial (existing framing + resource status surface) | focused protocol tests | pending | pending |
| 121–140 | LiveView media lease, thermal/memory interaction and cleanup | SOURCE (budget consumes resource state; existing LAN-only gates retained) | LiveView budget tests | pending | pending |
| 141–160 | science/MESH/shared/push optional work scheduling | partial (notify/MESH/background calls are resource-gated) | existing module tests | pending | pending |
| 161–180 | recovery, stale telemetry, launcher and ARM64 preflight | partial (stale/fail-closed status and existing boot guards) | focused tests | pending | pending |
| 181–200 | Pi/512 MiB matrix, soak, power loss and final acceptance | not claimable from source alone | harnesses exist | pending | pending |

## Implemented in this pass

- Added `deployment/resource_budget.py` with `ResourceProfileV1`, the 512 MiB
  budget, hardware/memory/PSI/thermal probe, hysteretic state machine,
  expiring resource leases, redacted status and profile materialisation.
- Integrated the profile before child admission in `deployment/supervisor.py`.
  Background worlds, MESH maintenance, notifications and shared delivery now
  stop or defer under the same coordinator instead of each inventing a budget.
- Added `resource-v1.json` runtime output and the read-only
  `resource_status_v1` device query.
- Added `services/sqlite_budget.py`; `WorldStore`, Science, Notify and the
  local binding registry keep WAL + FULL synchronous durability while bounding
  cache, temporary storage, WAL checkpoint and journal size by profile.
- Made the Godot renderer consume profile scale/stride/simulation-dispatch
  defaults. These remain render/scheduling controls; the ecological timestep
  and ownership contracts are unchanged.
- LiveView `MediaBudget` now observes the same resource status and enters its
  existing cleanup/paused tier during critical pressure.
- Added a bounded regression slice in `tests/test_resource_budget.py`.

## Local evidence

- Focused Raspberry slice (`resource_budget`, deployment, world store,
  LiveView, capture, Science/SciencePack, product/notify, binding and LAN):
  **82/82 passed** with `PYTHONPATH=tests`.
- Python compilation of the new module passed.
- `git diff --check` is required before committing.
- `NEONOCEAN_BUILD_JOBS=1 bash deployment/build_native.sh` was intentionally
  attempted on the current Apple Silicon macOS host and stopped at the
  repository's Linux-only guard; no ARM64/Pi build claim is made.
- Full host discovery (`855` tests) completed with `18` failures, `16` errors
  and `14` skips. The failures/errors are the repository's known restricted
  macOS conditions (loopback bind denial, `/private/tmp` path identity and
  clock-dependent shared/release fixtures); the new focused resource/SQLite/
  LiveView/deployment slice remains green. This is not ARM64 or Pi evidence.

## Remaining required evidence

The source contract is not a physical 512 MiB certification. Run the matrix
on Linux/ARM64 and a real Pi, then append measured PSS/RSS, CPU, frame-time,
temperature, throttling, LiveView and power-loss results before marking the
remaining ranges closed. No OOM, swap, overclock or data-loss shortcut is
allowed during that acceptance.

