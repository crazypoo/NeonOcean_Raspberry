# NEON-MICRO-001–040 — first implementation and gate inventory

Basis: NEXT_GENERATION_MASTER_PLAN_V3; base 24f0699, operator reports aquarium running after BOOT fix. SCALE/DISPLAY/BACKGROUND full physical evidence not established; do not activate behavior or new resource ownership.

## Reuse audit (001)
Existing region_index: canonical 24 cells and hidden migration margins; world_graph: native ownership; scene_engine and scene decorations: existing IDs, normalized coordinates, radius, territory shelter; regional_environment: depth, daylight, event and recovery clock, temperature/oxygen/salinity and light; biogenic_bed: cover; water_column: canonical nutrient concentration and transfer; spatial_grid: bounded positional query. No new world, population, clock, material balance or mutable native graph.

## Implemented experimental read-only projection (not acceptance)
- 002: versioned scene-derived feature IDs/material mapping, reject invalid geometry.
- 003/005/006/007: provisional circular occlusion, cover and body-radius shelter candidates; actual collision, physical reachability, cave entry and occupancy still absent. 004: only generic seabed sampling, no fabricated sand map.
- 008/009: reuse canonical depth/layers and four-neighbor adjacency. No path planner or cross-region movement changes.
- 010: existing scene compatibility exercised; no new NeonPack schema accepted.
- 011/012/013/014/015/016/017/019: sample canonical environment, water concentration, cover and clock without a second multiplier/ledger. Flow is existing world vector, not a spatial flow solver. Nutrients/oxygen and turbidity are proxies; no measured physical values asserted. 018/020: transport and LOD not implemented.
- 021–024/028–030: explicit provisional visual inputs, range/FOV/occlusion, light-sensitive reach, deterministic distance confidence, cap of 32 provided candidates. Not a species catalog, color matching, noise simulation, cached perception, or integrated 200-creature scheduler. No auditory/chemical/water disturbance signals (025–027).
- 031–040: candidate shelter and sampling primitives only. Occupancy, benthic/feeding/migration decisions, combat integration, iOS projection, persistence schema, cross-region contract, performance/scientific acceptance remain open.

Only explicit scene inspection methods call this projection; active scene not preview; no tick hook, no feature enabled in production. Existing scene geometry remains visual/territory geometry; not claiming physics parity. No persistent additions or new resource transfers. Godot full parse gate automatically includes both scripts and headless fixture is added to the existing regression job. Fixture tests rejection, adjacency, shelter size, occlusion, light, 200 offered candidates capped to 32, and no canonical state changes. Real Godot execution and physical results pending. No iOS code changes in this batch: no stable wire contract yet.

## Batch 2A: geometry compatibility and canonical bed projection

Legacy built-in/signed scenes use zero radius on non-shelter decorations. Preserve existing schema, derive transformed opaque outlines from renderer geometry and separate shelter radius/size/capacity. Collision and occlusion use the same polygon query. Adjacent-cell reachability and cover queries are experimental. Sediment and reef sample the existing bed; sand grain type unknown. Bounded local current deflection and turbidity are proxies, not a second material owner or movement solver. No production activation; formal collision and movement, authored NeonPack extension, transport and LOD remain open. Existing fixture checks all bundled scenes and shared geometry. Real Godot execution pending.

## Batch 2B: bounded perception and decision fixtures

Experimental frame-indexed perception: up to 1000 rows, 32 spatial candidate checks per query, 64 signal records, 6400 total checks per frame; cache clears on frame changes and emissions, disappeared identities are dropped, chemical drift and TTL, acoustic attenuation, disturbance, contrast and deterministic confidence. Shape-group profile values explicitly labelled gameplay approximations. Signal emission and local motion are not wired to the production tick. Shelter capacity/size and local resource/substrate/gradient choices are pure candidate queries, not authoritative occupancy or canonical combat changes. No claims of full 021/024–035 acceptance; physical profiling, reviewed species profiles, source-backed semantics, production integration and reproducible behavior remain open. No default activation, native/ledger mutations or iOS changes. The existing Godot fixture now exercises dense 200-row query caps, cache expiration and choice examples. Actual parser and runtime still require execution.
