# NEON-LITE Protocol V1

The resource coordinator is a local control-plane protocol. It is not a new
transport and does not replace BLE/Wi-Fi authorization or world fences.

## Environment materialisation

The supervisor writes these defaults before launching children:

| Variable | Meaning |
|---|---|
| `NEONOCEAN_RESOURCE_PROFILE` | effective profile name |
| `NEONOCEAN_RESOURCE_PROFILE_REQUEST` | original operator request (`auto` by default) |
| `NEONOCEAN_RESOURCE_PROFILE_REVISION` | profile contract revision (`1`) |
| `NEONOCEAN_RESOURCE_MEMORY_KIB` | probed `MemTotal`, or `0` when unavailable |
| `NEONOCEAN_RESOURCE_STATE` | latest state-machine state |
| `NEONOCEAN_INTERNAL_SCALE` | render-only internal scale default |
| `NEONOCEAN_CACHE_STRIDE` | render cache reuse stride |
| `NEONOCEAN_SIM_BUDGET_MS` | per-frame simulation service budget; fixed ecology timestep is unchanged |
| `NEONOCEAN_STEPS_PER_FRAME` | bounded dispatch count |

Existing explicit operator values are preserved. A profile may still reject an
optional operation when the current memory/thermal state is unsafe.

## Read surfaces

- Supervisor runtime: `resource-v1.json`.
- Read-only device command: `{"op":"resource_status_v1"}`.
- Redacted diagnostics: `diagnostics.resource`.

Malformed, oversized or stale data is treated as unavailable. Companion
clients must keep their last known display state but stop optional work until a
fresh projection is available. Ecology and persistence remain visible as the
always-on capabilities.

## Admission semantics

`ResourceLeaseManager.acquire(resource, amountKiB, owner, priority, ttl)` is
an in-process lease. It returns a short opaque token or `null`; tokens are not
phone credentials. A lease never authorizes a world mutation. The caller must
renew before expiry and release it on completion. Critical state admits only
P0 ecology/native/safety work; presentation and media are stopped through
their existing cleanup paths.

## Compatibility

Older BLE/Wi-Fi clients ignore the new file and command. No frame or snapshot
schema is changed. iOS-specific list prefetch and MainActor work are tracked
in the separate iOS repository and are intentionally not changed here.

