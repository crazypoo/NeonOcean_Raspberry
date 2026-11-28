# Phase 06 — autonomous ecology core

## Scope and boundaries
Adds separate Ecosystem, Territory and Social engines. All behavior uses Phase 05 UUIDs and life data. The 23 existing shapes each have a food-web profile; this is a simplified arcade ecosystem, not a scientifically validated marine model. Existing BLE feeding and signed OTA wire/schema stay unchanged. New OTA shapes use bundled shape profiles; custom ecology JSON and mobile command schema remain deferred. State lives in memory until Phase 08.

## Food web
- Predators, grazing, filter feeding and scavenging: shape-based diet map in ecosystem_engine.gd, e.g. shark→fish/squid/seal, orca→fish/squid/seal/shark, whale→krill/zooplankton, turtle→seaweed/jelly, krill/zooplankton→phytoplankton. No same-species attacks. Producers do not hunt.
- Spatial grid for nearby targets, escape from nearby dangerous hungry predators, actual contact capture at 5 Hz, individual capture cooldown (5 simulation seconds). Existing feeding, escape and surface visit priorities preserved. Anchored feeders consume within reach.
- Nearby orcas share a target and use alternating flank positions; close cooperating members share nutrition and contribute bonus damage. No military/real hunting simulation or detailed group hierarchy.
- Pet mode allows nonlethal capture; health floor is min(current health,45). Natural mode permits lethal contact only when lethal_predation and natural_death are enabled and target is not protected; death is accounted once in life lineage and produces organic waste. View mode freezes ecological decisions and damage. Disabling lethal predation does not disable unrelated natural death. Captures in pet mode are abstract nutrition, not mass-conserving consumption.
- Parent guarding is a simple proximity goal for certain species when a juvenile is targeted, lowering stress, not granting invulnerability. Detailed parental protection/defensive attack is deferred.

## Territory and social memory
- Default cave, shell and weed sites; living anemones become dynamic shelter sites. Site coordinates, radius, kind, owner UUID and source UUID. One owner per site and one home per individual. Eligible adults seek matching resources; current owner patrols.
- Intrusion warning (2 s), strength comparison from size, health, energy, inherited boldness, aggression and home advantage; limited nonlethal damage, stress/energy cost, winner claims site, loser retreats (8 s) and cooldown (30 s). Cancellation on escape/out-of-range/missing participant, release after owner/source removal. Territory disputes are nonlethal in all modes.
- Social graph stores observed UUID pairs only, up to 768, familiarity/affinity/rivalry/dominant UUID, last interaction and count. Decay and removal of old/dead edges. Family relationships also derive from lineage; partner derives from active courtship. Personality includes aggression, territoriality, sociability and caregiving tendencies, initialized from existing shape and boldness. Not a full learned personality or stable group hierarchy.
- Clownfish/anemone and cleaner-shrimp/fish proximity interactions confer modest health/stress benefits, shrimp gains satiety. In-memory relation and event log. Static sites are provisional until scene editor support; no freely expanding polygons or complete offspring/partner defense.

## Environment
- Waste created by expired unused pellets, feeding and death; bounded detritus list (96), settling, local scavengers, decomposition → nutrients, producer uptake and oxygen. Oxygen/water quality/nutrients are normalized 0–100 game indices. Temperature/salinity/aeration/light are internal illustrative parameters, not actual husbandry ranges. Water updates every 10 simulation seconds; poor conditions affect health/stress, protected/pet floor preserved.
- Ecology fixed 5 Hz, social sample every 2 s, water every 10 s; independent of F5 life speed, rendering remains 30–60 fps target. No measured Pi throughput. Decomposition is simplified, not complete microbial/nitrogen chemistry.
- F3 shows water/capture/conflict/relation counters. F7 toggles territory rings; caves/shells/weeds and detritus visible without debug. Events include Home!, !, CLASH! (sparks), Mine!, Retreat, Chomp!, Team!, Ouch!, Friends. Existing six-label priority budget retained.

## Regression
New ecology_test.gd exercises all diet profiles, pet/natural/protected/view capture policies, disabled lethal mode, cooldown and single death/waste accounting, cooperative capture, warning/clash/retreat/takeover and ownership release, symbiosis, expired food and decomposition, scavenging, bounded environment indices. Existing migration test explicitly isolates migration from new ecology goals; pursuit test remains integrated. CI includes all previous Godot suites and Python BLE/OTA tests. Hardware/visual acceptance: observe actual conflicts, F7 overlay, feeding and OTA, and compare Pi 4B performance. 

## Remaining
Not full closure of every PI-ECO/PI-TER/PI-SOCIAL/PI-SCHOOL work package. Remaining: territory expansion/relocation and scene-supplied resources, deeper relationships/long-lived memory and hierarchy, true parental defense and ecological balance/extinction policy, richer food web including distinct decomposers, species-specific environmental requirements, independent resource OTA schemas, BLE scene/settings/telemetry, persistence and long-run Pi validation. 
