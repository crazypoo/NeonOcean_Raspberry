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
