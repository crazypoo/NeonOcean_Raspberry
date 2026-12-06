# NEON-LITE Resource Budget V1

Updated: 2026-12-06

This is the Raspberry Pi resource contract for the 512 MiB minimum target. It
is implemented by `deployment/resource_budget.py` and materialised by the
supervisor before Godot, BLE or optional workers start.

## Non-negotiable invariants

- Ecology remains the owner of life, environment, RNG, lineage, resource
  ledgers, births, deaths and committed events.
- A resource decision may defer presentation, LiveView, background worlds,
  MESH maintenance or science prefetch. It may not skip an ecology tick,
  rewrite a saved world, change ownership, disable authorization, or weaken
  SQLite durability.
- Unknown RAM, stale health or an invalid profile fails closed for optional
  work. It is never evidence that a physical 512 MiB board passed.
- No swap enabling, OOM forcing, overclocking, firmware writes or destructive
  cache removal is performed by the runtime.

## Profiles

| Profile | RAM selection | Scale | Cache stride | SQLite cache | Optional work |
|---|---:|---:|---:|---:|---|
| `ultra_lite` | <= 768 MiB or unknown | 0.375 | 3 | 2 MiB | LiveView on demand; no background/MESH/science prefetch |
| `lite` | <= 1.5 GiB | 0.5 | 2 | 4 MiB | LiveView/MESH; no background |
| `standard` | <= 3 GiB | 0.75 | 1 | 8 MiB | all normal optional work |
| `advanced` | > 3 GiB | 1.0 | 1 | 16 MiB | all normal optional work |

The profile is selected from `MemTotal`, then bounded by an explicit
`NEONOCEAN_RESOURCE_PROFILE` request. A request for a larger profile than the
detected RAM is capped and records `profile_capped_by_memory`.

## 512 MiB admission budget

All values are KiB and are admission ceilings, not allocations:

| Domain | Budget |
|---|---:|
| OS/GPU | 96 MiB |
| Godot/render | 80 MiB |
| native ecology | 48 MiB |
| Python/BLE/LAN | 32 MiB |
| SQLite | 16 MiB |
| LiveView | 24 MiB |
| auxiliary | 16 MiB |
| safety reserve | 64 MiB |

`ResourceLeaseManager` provides short, expiring leases for optional domains.
The lease API rejects unknown domains, oversized requests, invalid TTLs and
overlapping reservations. Expiry is reclaimed on every admission/read.

## State machine

`NORMAL -> CONSTRAINED -> CRITICAL` transitions are immediate. Recovery is
hysteretic: the coordinator enters `RECOVERING` and requires five healthy
samples before returning to the lower state. Inputs are MemAvailable, swap
usage, memory PSI, CPU temperature and current throttle bits. Historical
throttle flags are diagnostics only.

`resource-v1.json` contains the bounded `EffectiveCapabilitiesV1` projection:

```json
{
  "schemaVersion": 1,
  "revision": 1,
  "profile": "ultra_lite",
  "state": "NORMAL",
  "memory": {"totalKiB": 524288, "availableKiB": 300000},
  "thermal": {"temperatureTenths": 650, "level": 0},
  "capabilities": {
    "ecology": true,
    "persistence": true,
    "ble": true,
    "lan": true,
    "background": false,
    "liveview": true
  }
}
```

The file is local, atomic, size-bounded and contains no world IDs, phone
addresses, IPC tokens or credentials.

