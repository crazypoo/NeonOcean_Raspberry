# Phase 04 — full first-release catalog and virtual world

## Scope
23 data-driven bundled resource categories, 73 initial individuals/colonies, all within the existing 100 total runtime cap. Fish school is a group behavior rather than a species. Colors and sizes are illustrative neon art, not scientific proportions. The six migratory shapes are shark/orca/whale/dolphin/seal/turtle; they swim beyond the visible viewport [0,1280] into [-640,1920] and wrap only beyond hidden margins. Individual identity, satiety and velocity are retained in memory. Offscreen beyond 250px uses accumulated ~5 Hz steps; in-view simulation remains 30 Hz. Renderer skips centers beyond 400px. No ecological migration routes or persistent world state yet.

| Resource | Profile |
|---|---|
| neon_fish, clownfish | schooling, nonlethal predator avoidance |
| shark | cruise, nonlethal local pursuit |
| orca | group steering, pursuit, periodic surfacing |
| blue_whale | slow cruise, krill food preference, periodic surfacing |
| dolphin | group steering, oscillating swim, surfacing |
| seal | dive-style movement, surfacing |
| sea_turtle | flipper animation, cruising, surfacing |
| squid | jet-style acceleration, predator escape and ink indication |
| jellyfish | pulsing bell and tentacles, drift |
| seahorse | upright hovering |
| octopus | benthic movement and eight animated arms |
| shrimp, krill | benthic hopping / schooling |
| crab, hermit_crab | benthic crawling, claw/leg animation, shell for hermit |
| starfish, sea_snail | slow crawling |
| coral, sea_anemone, seaweed | anchored, animated or static geometry |
| phytoplankton, zooplankton | small drifting organisms |

Species have shape, scale, speed, food preference, school flag, initial count, habitat min/max. All 23 shape IDs are supported by the renderer and OTA validator. New shapes require minEngineVersion 1.1.0; old packages and wire frames remain accepted. Built-in ID overrides remain forbidden; old custom collisions are shadowed. Food types remain the five existing Phase 02 types. Plants use no food preference. A fixed snapshot spatial grid replaces full creature scanning in neighborhood decisions, not all other loops. No claim of measured Pi performance.

F3 shows FPS and visible/world counts; F4 cycles three illustrative size presets. Background remains black with animated bubbles and seaweed. Actual VNC visual review is pending.

## Acceptance
Run Python CI and Godot headless CI including world_test. Tests cover resource count, spatial grid negative cells, bounded habitat, anchored position, migration out/in with identity retained, no death, legacy OTA/feeding regression. Hardware acceptance: observe all 23 shapes at 720p/480x320, F4 modes, migrant exit/return, feed while OTA, check FPS with and without VNC. Data-only new species OTA is supported but independent vector geometry is not.

## Deferred
Phase 05: sex, breeding, genetics, life state. Phase 06: full trophic web, actual cooperative hunting, symbiosis, territory/social relations, predation damage, decomposers. Phase 07: scene configuration and mobile controls. Phase 08: persistence, multiple worlds and recovery. Later performance: group leadership/splitting metrics, large population spatial benchmark, LOD batching, GPU tuning. This is the Phase 04 core milestone, not full closure of every PI-SPEC/SCHOOL/WORLD task number.

The isolated feeding regression tests consumption with no nearby predator; a separate deterministic encounter checks escape direction and nonlethal pursuit. This avoids conflating survival priority with feed accounting.
