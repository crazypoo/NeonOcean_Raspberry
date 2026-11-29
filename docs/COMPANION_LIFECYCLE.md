# Companion lifecycle v2
At 1x, base simulated lifespans range from 1 day (phytoplankton) to 90 days (blue/sperm whale and turtle), with per-individual variation. Fish 7 days, clownfish 14, orca 75. Growth takes hours to a day; breeding retains short gameplay timing. Natural mode still permits predation, disease, environmental deaths; starvation damage is slower. Not real-world lifespans. Old living age is mapped to the new stage and capped to 65% of adult lifespan once, with UUID, lineage and historic events unchanged. Previously dead individuals are not resurrected. New saves carry lifeProfileVersion=2. Fecal waste is generated from ingested food, queued in the individual and released after a short delay, visible as brown particles, consumed by scavengers and decomposed. Counts and mass are persisted in the existing balance extension. No extra moving AI entities.

Pet-mode background micro-food and scavenged food also produce delayed feces. Gut waste from a deceased animal is included in remaining organic material. Protected animals and old save migration are covered by headless regression; avoid manually downgrading to a pre-v2 lifetime engine with the new live database (use the release rollback backup).


## v3: OCEAN-WORLD incremental biological clocks
The 1x default now advances age independently of the realtime behavior/metabolism clock. Integer scale 1–365; fractional tick credit is persisted. Four explicitly identified taxa use reference years and biological gestation/calving intervals; other 22 entries and custom packs retain v2 illustrative profiles until their taxonomic identities and data are verified. This is not a complete biological catalog.

| Species | Reference lifespan (years) | Maturity (years, M/F) | Gestation (months) | Calving interval (years) |
|---|---:|---:|---:|---:|
| Blue whale | 85 | 10/10 | 11 | 2.5 |
| Humpback whale | 85 | 7/7 | 11 | 2.5 |
| Orca | 30 M / 50 F | 15/11.5 | 16.5 | 5 |
| Sperm whale | 60 | 20/9 | 15 | 6 |

Reference estimates: https://www.fisheries.noaa.gov/species/blue-whale ; https://www.fisheries.noaa.gov/species/humpback-whale ; https://www.fisheries.noaa.gov/species/killer-whale ; https://www.fisheries.noaa.gov/species/sperm-whale ; https://www.sciencedirect.com/science/article/pii/S0093691X05004759 (orca male maturity). Values are representative estimates, not maximum lifespan or full sex/age survival curves. The existing deterministic individual variation still applies; physical growth, menopause, disease and reproduction success are simplified. The legacy three-stage model is retained. In-flight pre-v3 broods retain the old due clock; only new pregnancies use biological duration. Age migration preserves stage and identity, limits elder age to 95% of individualized lifespan, and changes only identified taxa. Snapshot profile version 3 prevents repeat migration. Do not manually downgrade v3 snapshots.

Offline catch-up remains opt-in, capped to 300 wall seconds and 10% of each individual's remaining reference life, with an extra live-tick margin. No offline metabolism, births, death or hunting replay. Offline pregnancy progression is intentionally paused. The explicit integer multiplier is still controlled by the existing engine/debug path; remote BLE/LAN settings and iOS UI remain pending. Regression tests added; Godot and target hardware execution are required before releasing OTA.
