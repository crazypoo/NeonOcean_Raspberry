# NEON-SCALE-001–060 implementation ledger

Baseline: 826a2d12b245f59835571f7320d8d13133f7e783. Original task numbering from NEXT_GENERATION_MASTER_PLAN_V3. User authorized starting SCALE before PERF runtime acceptance; release gate is unchanged.

## Batch 1 — capacity foundation and bounded numerical exploration
- 001–003: separate production resident/food/lineage/favorite limits from native computational bounds. Audit targets: Godot ocean_simulation, life_engine, world_snapshot, scene/OTA admission; native motion/resident/vital/identity/publication/transaction buffers; Python world_store/world_migration; catalog/bootstrap seed limits (80/20 per species), resource/scene limits, summary pagination, snapshot 16 MiB. These latter limits are not relaxed. Full cross-repository and transport audit remains open.
- 005–009: introduce additive capacityV1 in existing population catalog response. Counts are real persisted residents plus reserved births (separate, never double-counted); visitor budget remains zero. Legacy capacity field retained. 1280×720 logical coordinates unchanged. InitialCount 0 denotes unavailable on legacy worlds. iOS decoding and explicit capability negotiation pending.
- 010–016: bounded grow-on-demand motion SoA, food index, neighbor index, resident slot vectors; internal generational handles invalidate on reuse and restore. Native exploration ceiling 1000, food 1800; numerical batch and transaction bounds aligned; old production resident cap remains 100. Native fixtures exercise 100/200/300/500/1000 and stale handles. Existing fixed scratch buffers still bounded by ceiling, full memory budget/ARM64 sanitizers pending.
- 017–020: central available calculation preserves existing birth and lineage reservations. Existing migration admission uses same release limits. Visitor isolation/new concurrent reservation and exact-once death recovery still need integration; no silent population truncation introduced.
- 021–030: regional index, ghost boundaries, migration queues, independent camera, region serialization pending; depends DISPLAY-001–010.
- 031–040: simulation/render LOD, event priority, aggregate rendering and conservation pending; depends PERF-231–250. No ecological cadence reduction in this batch.
- 041–050: initial 200 recommendation exposed but not enabled; composition, habitat, age/sex, resource estimate, transactional bootstrap, iOS configuration and non-destructive expansion remain open.
- 051–060: native numerical boundary fixtures are not live aquarium scale tests. Need integrated 100/200/300/500/1000 tests, birth/death peaks, memory, 72h/7d hardware and 7/30-day scientific evidence; release matrix remains closed above 100.

No Godot/GDExtension compilation, sanitizer, ARM64 runtime or physical evidence is asserted. No OTA or six-pool promotion.

Follow-up: resident sync/reconcile now indexes UUIDs with bounded hash maps and reuses free slots deterministically, eliminating repeated full scans. Donor funding scratch storage is sized by validated input. Render groups grow safely up to the exploration bound, then draw individually (no out-of-range write). Added exact observation-window/halo query over the immutable spatial grid; camera, regional ownership and simulation LOD remain unintegrated. CapacityV1 reports actual visible count separately. Added cross-language constants and reservation fixtures; no test execution claimed.

## Batch 2 — reservation and admission fence
- Final register gate rejects unreserved arrivals/founders and direct births when resident or lineage capacity is already reserved; only an identical active brood handle receives one credit. Legacy direct births retain unreserved admission.
- New native scale_reserve commits pair creation and pair-to-brood transfer against current native membership and lineage counts; validates exact pair handle and parent IDs, publishes both graph roots under one journal stamp. Reference path is serialized on the sole writer. Conception builds the full brood before parent side effects. Generic graph increases and native birth registration check the same budget.
- Native death rejection fences ticks and durable capture rather than performing a fallback settlement or deleting a live row. Predation only removes after successful settlement; pre-existing capture debit is not claimed atomic with death, and a fenced world requires recovery. Visitor admission remains disabled (budget zero); offline permanent migration uses the shared capacity gate, including a returning lineage exception.
- Source changes and regression definitions only; actual Godot/ARM64/SQLite/power-cut acceptance remains pending.

- Added source capacity inventory with transport framing limits and iOS validation bounds; native pure budget test and Godot admission fixtures. Capability advertised by device info when engine IPC exists, old engines may omit capacityV1. Birth resource check credits the exact converting pair to preserve prior policy. Fenced worlds can recover only by validated snapshot adoption.

Local exact-blob evidence (x86_64): capacity_limits.h 5239841761ddaa27ca03acd4f35701063bdc6999; scale_budget_test.cpp 1aca288a0f98ff4b033298832f88d2f4d4cf5ba7; capacity_contract.py 671b6ba204b3cd07e1717a46a2d0edaabac6f458; test_capacity_contract.py 749f7605f46bfbb6ca456b722e7ea529259fcdd1; capacity_contract.gd 14945b6d567ddc02e67932c86eef1fb2a3b3d000. All matched git hash-object. C++17 -O2 -Wall -Wextra -Werror passed; independent ASan/UBSan build passed; Python unittest four tests passed. The C++ test exhausts 101^3 combinations of live/reserved/add counts. This is isolated arithmetic, not a sanitizer run of the entire native motion or Godot extension. Added native Godot fixture exercising reservation exhaustion, forged handle rejection, atomic transfer and founder refusal; not executed here.

See [SCALE-001–020 capacity audit](NEON_SCALE_001_020_CAPACITY_AUDIT.md) batch 3. No release grant, no remote visitor transport, no manual Actions or OTA.

## SCALE-021–040 initial implementation
Spatial layout V1 and bounded derived region membership/migration projection; render-only observation window and optional render/simulation steering LOD. Detailed acceptance ledger: [NEON_SCALE_021_040_IMPLEMENTATION.md](NEON_SCALE_021_040_IMPLEMENTATION.md). Production capacity unchanged. Experimental cadence and aggregation remain opt-in pending scientific/physical acceptance.

## Current source-policy alignment (2026-12-05)

The current supported development runtime materializes the implemented
simulation LOD, regional budget and render LOD controls as enabled when their
environment variables are unset; explicit `0` remains the diagnostic opt-out.
The formal release resident cap remains 100, and this default-on policy does
not certify larger populations, scientific calibration, ARM64 memory safety or
physical Pi operation. The historical opt-in wording above records the
original rollout state and is superseded for current development launches.
