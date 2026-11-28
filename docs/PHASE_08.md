# Phase 08 — permanent world state and device management

Use `bash deployment/run_world_preview.sh` or `deployment/run_ble_preview.sh`. Both use the same default root ${XDG_DATA_HOME:-$HOME/.local/share}/neonocean/world and advisory engine.lock; do not run both against the same world. Plain Godot without NEONOCEAN_WORLD_ROOT is intentionally ephemeral. Python 3 standard-library sqlite3, no Godot extension required. 

World storage: world.sqlite3, schema v2 (v1 snapshot table -> v2 metadata). SQLite WAL + synchronous FULL; atomic insert and retention of 3 snapshots, SHA-256 and bounded 16 MiB payload. Whole-world JSON snapshot in SQLite, not normalized individual SQL tables. Snapshot includes UUIDs, positions/velocities, species definitions, ages/health/sex/genome, parents/children, pending broods/pairs/cooldowns, life mode and clock, RNG state as lossless decimal strings, food particles, ecological water/organic material, hunting state, territory/contest/retreat/cooldown, social relationships and life events. Scene configuration/schedule remains separate Phase 07 atomic JSON, resource catalog remains separate OTA registry; snapshot includes scene identity/key, scene config wins if changed since save. Local F8 override is temporary. No independent per-scene worlds yet.

Startup restores latest valid snapshot or previous checksum-valid snapshot. If all retained snapshots fail validation, initialization fails closed and does not overwrite. A physically unreadable SQLite database needs manual backup recovery; automatic fallback only for readable DB with invalid snapshot rows. Autosave every 30 simulation-process seconds, F9 manual, normal Godot exit; hard kill/power loss can lose changes since last committed snapshot. SQLite save runs a synchronous Python child process; latency not yet measured on Pi. Automatic backup first save and every 15 minutes thereafter, last 3 automatic copies; manual/pre-restore/pre-reset backups not automatically purged. No cloud backup. 

Offline catch-up default OFF; set NEONOCEAN_OFFLINE_LIFE=1 to apply at most 300 life steps from elapsed wall-clock seconds, no physical hunting, no multiplier, view mode no catch-up. This may produce aging/birth/death according to saved life rules; not full ecological offline simulation. Clock changes can affect estimate, cap bounds risk.

Operator commands from repo root (stop both launchers before restore/reset):
```bash
ROOT="$HOME/.local/share/neonocean/world"
python3 -m services.world_store --root "$ROOT" backup /tmp/world-backup.sqlite3
python3 -m services.world_store --root "$ROOT" restore /tmp/world-backup.sqlite3 --confirm-stopped
python3 -m services.world_store --root "$ROOT" reset --confirm-stopped --confirm DELETE_WORLD
```
Restore imports valid snapshot as a new commit, pre-restore backup created. Reset deletes world snapshots after a safety backup; does not remove OTA packs, scene settings, Bluetooth pairings or system configuration. Lock protects against supported launcher concurrency; direct Godot runs that bypass lock are unsupported for maintenance. Reboot Pi locally using normal OS tools; no remote reboot/reset over BLE in this phase. Device queries are read-only and use latest committed snapshot, not instantaneous live data. See DEVICE_PROTOCOL_V1.md.

Acceptance: Python transaction/retention, corruption fallback, schema migration, backup/restore/reset, device query/framing. Godot codec tests for UUID, genealogy, brood, water, territory, RNG and offline cap; actual two-process SQLite round trip in CI. Real SD/SSD power cut, Pi frame latency, VNC and GATT still require hardware validation. No claim of complete original PI-DB/DEVICE task closure.
