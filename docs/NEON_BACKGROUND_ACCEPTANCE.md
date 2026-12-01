# BACKGROUND acceptance gates (V3)

Do not set NEONOCEAN_BACKGROUND_EXPERIMENT on a production OTA installation. Experimental direct supervisor attachment is deliberately limited to one additional context, requires at least 512 MiB available RAM and 256 MiB disk at admission, and excludes async foreground, managed software release and migration. Test on copied worlds and an isolated configuration only. Normal OTA and current world switching remain unchanged.

## Evidence matrix
* 003/004/010: interleave native kernel instances A/B against A-only reference, prove RNG, graph, resource, lineage and snapshot parity. No claim of globally shared immutable native tables.
* 013–019: reference and native runs with identical seeds, exact fixed-step model, compare births/deaths, event sequence, age/health and six-pool residual; reduced decision cadence remains disabled until prespecified error limits are reviewed. No synthetic wall-clock jumps.
* 021–027/029: stop and flush every context before activation, preserve old source if destination recovery fails, inject failed save, corrupt snapshot, lock contention, process kill, disk pressure, restart and stale plan. No in-place renderer handover or shared session detach currently certified; automatic migration and managed releases exclude experiment.
* 034–036: exact worldId + manifest revision + snapshot page; retained committed event outbox, dedupe after repeated save, recovery discards later branch events; no APNs. Backups and migration direct SQL need separate historical-event continuity acceptance.
* 037: headless synthetic 2×200 and graphical foreground+background on same physical board, record frame p50/p95/p99, completed ticks per world, debt, RSS, IO, thermal and throttle.
* 038: 3×200 synthetic; real 1+2 admission after 2-world gate (currently disabled), pressure and recovery with no duplicated residents.
* 039: 72h/7d physical soak, 7/30 simulated days on reviewed biomes for each world, interruption/backup/restore and science evidence.
* 040: exact source SHAs, actual native and reference executions, old snapshot migration, iOS XCTest/real BLE and LAN, hardware budget evidence, review all artifacts before enabling. No production capacity override, no release promotion.

Use tools/background_pressure.py on a disposable Git archive; its output is headless synthetic, not physical FPS. Existing baseline limit remains 100 residents. Report blocked/unsupported combinations explicitly. A passed synthetic run alone never permits managed-release background activation.

## Reduced-cadence multi-world science fixture
`python3 -m tools.background_pressure --godot /path/to/godot --population 200 --worlds 2 --backend reference --science-days 7 --output science-reference.jsonl` (repeat native and 30 days). Every simulated hour records population, births/deaths, life clock, water quality and five/six-pool residual for each independent world. This intentionally follows the existing 10-second ecology / 1-second life stress model, not full motion or the deployed scheduling cadence. Compare distributions and failure hours; no validated numerical equivalence tolerance or production enablement is implied. Cryptographic birth UUIDs are nondeterministic, so exact identity equality across separately seeded runs is not a valid parity test.

Compare two real completed science logs with `python3 -m tools.background_compare --reference reference.jsonl --native native.jsonl --output comparison.json`. Exact same commit/population/world-count/capacity/days, hourly coverage and world identity required. Reports max/mean/final absolute differences and first nonzero hour for each science metric. No inferred thresholds, no release certification. Delta audit opt-in: NEONOCEAN_BACKGROUND_DELTA_AUDIT=1; full SQLite snapshot remains source of truth.
