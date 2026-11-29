# NEON-HABITAT-001–030 — Habitat admission, diagnostics and mixing

This ledger maps the six requested five-item groups to concrete implementation tasks. Status: code and static catalog checks completed for the listed features; actual CI execution and physical acceptance are unconfirmed. Do not interpret the model's regional assignments or temperature thresholds as real-world distribution or survival guarantees.

| ID | Implementation / status |
|---|---|
| 001 | Audit all 120 built-in species against all 15 configured regional presets. Static coverage verified. |
| 002 | Fix previously unassigned Hawaiian monk seal and Seychelles anemonefish; model references NOAA/FishBase. |
| 003 | Add sperm whale as a provisional visitor in surface-connected Atlantic shelf and Southern open presets, not a deep-diving residence guarantee. |
| 004 | Keep region catalog JSON, food web JSON and Godot REGIONS synchronized; no seed population change. Verified by read-back. |
| 005 | Re-pin iOS relationship graph fingerprint; verify all 120 species have at least one structural/temperature interval overlap in the game presets. Real-world range review is not exhaustive. |
| 006 | Single habitat_reason admission path; strict automation remains separate. |
| 007 | Distinguish region, temperature, surface, light, resource availability and capacity. |
| 008 | Optional catalog fields for policy, current biome, temperature, reason and recommendations. |
| 009 | Precise custom signed-pack temperature, salinity, depth and regional-world reasons. |
| 010 | Fantasy thermal-risk warning, validation and legacy fallback. |
| 011 | iOS owner population screen shows reason for disabled add action. |
| 012 | Show current biome and water temperature. |
| 013 | Display model-recommended habitat names; structurally impossible candidates excluded. Recommendations are not a live admission guarantee. |
| 014 | English, Simplified Chinese and Traditional Chinese labels. |
| 015 | Policy selector and confirmation text; no control on legacy firmware without capability field. |
| 016 | strict/free/fantasy policy independent of life mode. |
| 017 | Strict default on new and legacy worlds. Free permits built-in cross-region admission with temperature and structural fences. |
| 018 | Fantasy additionally relaxes built-in admission temperature; keep surface/light and signed-pack constraints. |
| 019 | Owner mutation uses population revision, UUID receipt and persisted snapshot; no automatic retry. |
| 020 | Per-world snapshot persistence; policy changes do not remove creatures. |
| 021 | Enable existing food-web interactions for manually admitted built-ins in mixed worlds. |
| 022 | Keep strict automatic immigration and existing reproductive habitat checks. |
| 023 | Preserve thermal, salinity, oxygen, health and air-seeking model; fantasy does not grant immunity. |
| 024 | Display thermal survival warnings before admission. |
| 025 | Partial: existing stress/survival mechanism reused; new species-specific acclimation, quantitative survival calibration and complete mixed-mode reproduction/stock balance not implemented. |
| 026 | Optional save fields, validation, old save default and durable receipt regression added. |
| 027 | Custom NeonPack habitat constraints unchanged in meaning; diagnostics extended. Full package/hardware regression pending. |
| 028 | Owner-authorized Scene command and authenticated LAN write allowlist extended; real BLE/LAN tests pending. |
| 029 | Python/Godot/iOS regression cases and CI configuration added; execution pending. |
| 030 | Cross-repo static data verification passed, full build and physical OTA/multi-world acceptance pending. |

## Sources and simulation scope
- NOAA Fisheries sperm whale: https://www.fisheries.noaa.gov/species/sperm-whale — deep diving, must surface for air. Surface-connected visitor presets are a game approximation and do not reproduce the full dive habitat.
- NOAA Fisheries Hawaiian monk seal: https://www.fisheries.noaa.gov/species/hawaiian-monk-seal — reef and island habitat. No change to breeding rules.
- FishBase Seychelles anemonefish: https://fishbase.se/summary/11842 — reef-associated. The Indian reef is a regional game preset, not the species' full real-world distribution.

Canonical food web blob: `9745930428598ca62047117636432d85fd5ffde3`. Static verification from main: 15 regional presets, 120 built-in IDs, all 120 have a region with surface/light structure and configured temperature interval overlap; Godot/JSON regional membership and iOS selected graph fields/fingerprint match. This does not guarantee admission at any given live temperature.

## Protocol and persistence
Existing owner Scene framing, new `population_policy` mutation fields: op, policy, revision, request. Optional `habitatPolicy`, `habitatBiome`, `habitatTemperature` on catalog reply; optional `habitatReason`, `habitatWarning`, `recommendedBiomes` on species rows. The policy is stored in each world snapshot and defaults to strict when missing. The same population revision and durable request receipt fencing apply. No new GATT characteristic, no change to resource signing. Older firmware remains readable, older software rollback may ignore new optional fields; use supported rollback/backup procedure. No OTA release requested by this implementation.

## Outstanding acceptance
Run the existing Godot and Python regression workflows and iOS protocol checks, full Xcode application build, real BLE/authenticated Wi-Fi commands, independent policy restoration across world switches and reboot, custom resource install and rollback, software OTA and rollback, and long-running mixed-world survival tests. Local clone failed DNS resolution in the execution environment; CI results have not been confirmed.


## Follow-up: NEON-HABITAT-025–030

- 025: Added bounded per-individual thermal acclimation for built-ins in free/fantasy worlds. Max 1.5 °C and 10% of the configured species/shape temperature span, advanced in ten-second environmental steps, not scaled biological age. Mild exposure (within 3 °C of baseline), adequate health, food, oxygen and water quality are required; severe stress and strict mode cause decay. Strict mode ignores the adjustment; custom signed resources are excluded. New offspring start at zero. The model is a conservative gameplay heuristic, not measured species physiology. Mixed natural-world conception now requires viable local temperature, existing reproductive habitat and stock reserves above a bounded shared-demand margin; feeding priority rotates. Strict-mode natural breeding policy remains unchanged. No new food or resources are fabricated. Long-running mixed-world survival/stock calibration remains unverified.
- 026: Persist thermal adjustment in existing creature records, with finite signed bounds in Godot restore and Python WorldStore validation. Old saves with missing fields remain compatible; world policy stays per-world. Added snapshot, invalid value, backup and independent world switching cases.
- 027: Preserve signed resource habitat constraints and signature/rollback paths. Added resource OTA regression checking the world snapshot and built-in graph remain unchanged, and software OTA trial rollback fixture using two real WorldStore snapshots with distinct policies and acclimation.
- 028: Individual query already carries the committed creature record over existing BLE/LAN; iOS optionally decodes the bounded thermal adjustment and shows a localized model-only explanatory label. Old firmware omits this field; no new GATT or mutation opcode. Actual physical transport unverified.
- 029: Added Godot acclimation/stress, strict-mode and resource-limited conception fixtures, Python snapshot, world isolation and rollback fixtures, Swift optional-field validation; expanded existing CI workflow. No Godot/Python/XCTest execution confirmed.
- 030: Remote read-back confirms source wiring, unchanged 120-species/15-biome graph, identical iOS embedded selected graph fields and source fingerprint. Independent reference arithmetic with configured clownfish range 22–31 °C returns +0.9 °C at 32 °C, -0.9 °C at 21 °C, and zero from neutral state under extreme temperature, strict policy or custom species. These are numerical reference checks, not engine test passes. Current container cannot resolve github.com for clone; Godot is unavailable. Physical BLE/Wi-Fi, Xcode build, real OTA and world-switch acceptance and sustained mixed-world ecology remain outstanding.

No release requested or published by this follow-up.
