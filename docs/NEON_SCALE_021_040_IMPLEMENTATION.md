# SCALE-021–040 implementation ledger
Scope: Raspberry only; no change to iOS wire protocol or production resident admission.
## Spatial ownership
- 021: 8×3 cells, 320×240 logical pixels, hidden x margins -640..1920 retained. Canonical coordinates never remapped.
- 022/023: staged UUID membership, unique cell owner and read-only halo queries. Existing authoritative ecological broad phase order is retained; no second ecology owner.
- 024: bounded 64-batch / 2048-row intra-world crossing journal at writer fence, independent cursors and epoch/baseline recovery. All crossings within retained revisions are available once per advancing cursor, including multiple ticks per publication. Not a durable event replay log, no cross-world transfer.
- 025/026: independent local observation viewport 1×–4×, render transform and inverse feeding mapping; F12, arrow keys, Home. HUD unzoomed; no camera input to ecology.
- 027: local slot occupancy, structural body mass, food items and detritus mass plus shared global resource and reservation budget, no fabricated per-cell carrying capacity from shared stocks.
- 028: fixed-world experimental LOD tiers and cached steering only. Life/eco/resource clocks unchanged; no biological sleep.
- 029/030: optional validated layout in schema-1 snapshot; membership reconstructed from canonical coordinates on restore, old saves accepted, no serialized duplicate membership or replay.
## LOD
- 031/034/037: experimental per-resident cached-steering cadence and hysteresis, shared reference/native selection; legacy default unchanged. Motion deferral restricted to noncritical view-mode far movement when experimental enabled.
- 032/033/038: independent render plan, interpolated-position culling, small sprite simplification and same-species school aggregation (opt-in), each visible UUID represented once.
- 035/036: conservative full-cadence promotion for all potential hunting participants and vulnerable/breathing/reproductive individuals in experimental mode. No ecology event thinning. Existing visual event queue is lossy and does not own authoritative life events; no durable far-region event scheduler yet.
- 039: render-only interpolation, wrap/teleport snap.
- 040: fixture definitions for spatial boundary, migration, view invariance, render partition and conservation. Full 200-resident scientific soak, Pi profiling and Godot validation not yet executed. DISPLAY prerequisites not certified.
No manual Actions or OTA dispatch. No increase to formal 100-resident cap. Opt-in environment flags NEONOCEAN_SCALE_SIM_LOD=1 and NEONOCEAN_SCALE_RENDER_LOD=1 are development-only until acceptance.

Added Godot headless fixture godot/tests/scale_region_test.gd (100–1000 derived spatial rows, two retained crossings, halo vs brute force, aggregate identity partition, inverse camera mapping, hysteresis, old/new snapshot and 180-tick same-baseline camera-independence comparison). Python layout/boundary/JSON fixture tests/test_region_contract.py. Godot engine and hardware tests require a real runtime; synthetic spatial rows do not authorize live population expansion.

Local executed evidence: python -m unittest discover -s tests -v (only the new region fixture copied into an isolated test directory), 3/3 passed, exact Git blob hashes matched: services/region_contract.py 9432163afc596f96534ec8508e2ff5c11b11695c; tests/test_region_contract.py 76d82391904ab1c4bd7ca4bc9e87d807f5ab74f3; godot/core/region_index.gd 6bd1bd328a380d43bcbbe5cb7056582af385aff7. This is Python reference/contract validation, not GDScript execution. The Godot fixture is included in the existing master-runtime-regression workflow for both reference and native backends, not a new workflow or manual dispatch. Presentation queue preserves urgent events in preference to ordinary labels, with explicit priority overflow counters; authoritative life/eco ticks are unchanged, no claim that bounded visual labels or bounded durable histories are lossless indefinitely. Region resource diagnostics sampled at most every 30 simulation ticks or epoch change. Full Godot compile, renderer visual correctness, 200 live population and ARM64 performance remain unverified.
