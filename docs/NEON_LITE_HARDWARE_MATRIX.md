# NEON-LITE Hardware Matrix

Updated: 2026-12-06

The matrix separates source evidence from device acceptance. A host test or
ARM64 build never substitutes for the 512 MiB physical row.

| Row | Required evidence | Status in this pass |
|---|---|---|
| Host parser/unit | Python resource profile, state, lease, SQLite and existing regression tests | implemented locally |
| Host Godot parser | Godot 4.3 parse and render test suite | pending tool availability in this macOS sandbox |
| ARM64 native | `NEONOCEAN_BUILD_JOBS=1 bash deployment/build_native.sh`; relocation check | pending rerun on Linux/Pi for this change |
| Pi 4B 2 GiB | A/B PSS/RSS, CPU core-seconds, P95 frame, temperature, throttled flags | prior baseline exists; new A/B pending |
| Pi 4B 512 MiB | real board/cgroup equivalent, 100 residents, five oceans, BLE + LAN, restart | physical acceptance pending |
| Pi SPI 480x320 | Kedei 3.5-inch mode, reconnect and sleep/wake | physical acceptance pending |
| LiveView | LAN-only H.264, first-frame/latency, 24 MiB lease and clean stop | physical encoder acceptance pending |
| 7/30 day science | fixed seed, ledger/conservation/event equivalence | long-run acceptance pending |
| power loss | SQLite/WAL recovery, snapshot head and outbox replay | physical acceptance pending |

## Suggested capture

On the Pi, collect the existing health/soak evidence together with:

```sh
python3 tools/neon_lite_probe.py --runtime "$XDG_RUNTIME_DIR/neonocean-runtime"
cat /proc/meminfo | grep -E 'MemTotal|MemAvailable|Swap'
cat /proc/pressure/memory
vcgencmd measure_temp
vcgencmd get_throttled
cat "$XDG_RUNTIME_DIR"/neonocean-*/resource-v1.json
```

Do not mark the physical row passed unless the run records commit, profile,
board RAM, driver, display mode, workload, duration and failure-free recovery.

