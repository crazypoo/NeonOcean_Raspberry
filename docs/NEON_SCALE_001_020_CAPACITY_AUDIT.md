# SCALE-001–020 capacity inventory (batch 2)
## Retained release bounds
| Layer | Bound | Meaning / path |
|---|---:|---|
| Godot / Python / native reservation admission | 100 | residents plus pair and brood reservations; no silent removal |
| Native numerical APIs | 1000 | exploration only, not a grant |
| Food | 180 / 1800 | production food / native indexed scratch |
| Lineage | 4096 | includes historical rows plus pending offspring |
| Favorites | 100 | independent metadata quota |
| Events / social / detritus / territory | 512 / 768 / 96 / 64 | retained bounded domain history and resources |
| Scene population | 100 | authored scene target, not a request to raise runtime cap |
| Bootstrap catalog | 80 total, 20/species | legacy seed limits, SCALE-041–050 |
| Population mutation | 12 | one durable request, receipt replay protected |
| Population catalog / individuals | 12 / 8 | bounded page |
| SQLite snapshot | 16 MiB | serialized validation and persistence |
| Device/scene wire | request 16384, reply 65535 bytes | BLE chunk offsets and LAN limits; counts are JSON integers |
| Engine delta | 32000 bytes | full baseline may exceed budget at expanded population; requires pagination/versioned transport |
| iOS status/world/catalog | 100 | semantic validation in NODeviceModels, NOWorlds, NOSceneV1; future expansion must negotiate before changing these guards |
| Coordinates | 1280×720 logical pixels | renderer-independent; physical scaling belongs DISPLAY |
| Visitors | 0 | remote temporary resident admission disabled, offline permanent migration separately capacity checked |

## Task ledger
001–004: initial source audit and explicit semantic vs wire limits; comprehensive resource schema/transport byte tests and 500-row paging pending.
005–009: resident/reserved/visible/visitor counts separate, additive capacityV1 and advertised capability. Virtual stocks are not added to resident totals. No visitor admission. Legacy fallback retained.
010–016: bounded numerical growth, generational age slots, native food and motion buffers, render capacity and numerical fixtures. Fixed per-batch scratch arrays remain bounded at 1000; full peak-memory profiling and ASan of whole kernel pending.
017: final registration gate and native reservation transfer. Pair-to-brood commit credits its own slot, no double booking. Parent physiology adjustments follow the successful graph transaction; not a single cross-domain transaction.
018: death refusal fences simulation and persistence; no fallback settlement in new ABI and no removal before settlement. Predation capture and death are not yet one atomic transaction; physical recovery untested.
019–020: zero temporary visitor capacity, no overbooking local slots; permanent migration admission shares release bound. No remote guest transport yet.
No release matrix or cap change. No manual Actions dispatch. No full-runtime test pass claimed.

Local isolated exact-blob tests: C++17 budget + ASan/UBSan and 4 Python tests passed. Native Godot admission/transfer fixture authored, pending execution. iOS optional lineage/visitor diagnostics and 100/200/300/500/1000 exploration ceiling fixtures added separately; iOS compilation pending.

## Batch 3: targeted SCALE-002/004/005/013/018/019
- 002/013: geometric high-water allocation, bounded size/index checks, payload-byte diagnostics, actual-size string/numeric scratch buffers. Tests cover malformed indices and 100/200/500/1000. Reported payload excludes allocator, dynamic strings/maps, Godot and GPU; device RSS and whole-module ARM64 ASan pending.
- 004: additive read-only scale_roster_v1, sorted UUID pages of 20, snapshot and world epoch pinned; rejects stale pages, no legacy field widening or change to production cap. Tests round-trip 200/500/1000 synthetic rows; real BLE/LAN acceptance pending.
- 005: residentSlots=individualCount+proxyCount, proxy groups partition slots by underlying virtual stock key. Virtual stock values are mass/resource units, never organism counts. Proxies still consume a local slot and retain existing identity. Python and Godot classifications share the same named stock map.
- 018: native capture/death stages predator digestive reserves, prey body or virtual stock, gut overflow, water, material and identity candidates; only publishes if all legs and death succeed. Graph lineage/carcass/event committed in the existing death boundary. Duplicate prey settlement rejects. Damage and combat presentation remain outside the resource transaction; reference fallback retains previous semantics. Godot and power-loss tests remain required.
- 019: separate ephemeral 32-slot observation projection pool, scoped peer/session leases, no local resident/lineage/stock admission, capacity refusal preserves local state, disconnect/expiry removes only projections. Production remains disabled until authenticated shared-ocean integration; no new remote mutation endpoint.

Exact source local evidence (x86_64 Linux, not Pi): motion_kernel.h 211535c548746463b955f669de231cdbabfc9b29, capacity_limits.h 4ec578167b031ee70376321090747b7d271f9cad, scale_motion_boundary_test.cpp bd4c66269ead44a918780d586dcdb5b54607a4b5. Compiled -std=c++17 -O1 -g -fsanitize=address,undefined -fno-omit-frame-pointer -Wall -Wextra -Werror, completed without sanitizer findings. Motion/food/neighbor raw payload at 200: 6400/12240/800 bytes; 500: 25600/24480/3200; 1000: 32000/30600/4000. These are vector payload allocations, not total peak RSS. Reserve before resize limits avoidable vector over-allocation; preallocation API and diagnostic raw growth budget do not activate larger release populations. Python 3 roster tests passed on exact blobs scale_roster.py 435d7a89b0b18f08f805ef4cbd6ee7087859c838, test_scale_roster.py a5463f74faf46d315d06a4844c3154736ce9cc5c, capacity_contract.py a53fc13013fcf46786cf3427c04e6eec469fc4c9. Tests use synthetic rows, not physical transport. Native capture fixture and Godot/Swift integration fixtures not executed in this environment. Visitor leases are cleared on validated world replacement, and expiry runs at tick boundary. Replay protection beyond lease expiry requires the trusted peer/session adapter.
