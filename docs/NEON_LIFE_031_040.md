# NEON-LIFE-031–040 — detail, food relationships and integration

Scope: 031–035 detail / real-world feeding / ecology relationships; 036–040 cross-platform contract / performance / resource OTA / regression. Original plan defined groups only; the following itemization is an implementation mapping, not a claim that the original plan specified individual definitions.

| ID | Implementation and acceptance status |
|---|---|
| 031 | Individual details show cited diet from the offline education catalog, when a species-level field is available. CODE_DONE; UIKit verification pending. |
| 032 | Scientific and simulated food relationships displayed separately; no invented species identity for group/custom entries. CODE_DONE; visual review pending. |
| 033 | Four field-cited feeding examples, arrows from food to consumer; not a comprehensive real-world food web. PARTIAL; scientific editorial expansion pending. |
| 034 | Offline model potential prey, predators, mutualism, cleaning, competition, defense, scavenging and cooperative hunting. CODE_DONE; live regional filtering and observed interactions not included. |
| 035 | Encyclopedia links and examples retain source provenance, three languages. CODE_DONE; device review pending. |
| 036 | Versioned offline graph mirrors selected fields from Raspberry canonical data; source blob pinned. PARTIAL; no live negotiated relationship protocol. |
| 037 | Validated graph, reverse index cached once, unknown/custom IDs excluded. CODE_DONE; performance measurement pending. |
| 038 | Local reproducible sync/check script, no new resource or OTA manifest changes. PARTIAL; actual OTA upgrade/rollback compatibility not exercised. |
| 039 | Added iOS graph tests and Raspberry contract regression. TEST_ADDED; CI execution not confirmed. |
| 040 | Remote main read-back confirmed equality of selected graph fields and education catalog bytes, 120 IDs, 1813 directed gameplay diet edges, 54 cited species diet entries. PARTIAL; build, CI, BLE/Wi-Fi and hardware visual/OTA regression pending. |

Canonical source: Raspberry `godot/data/food_web_v1.json`, blob `5e18b4a49e0321e7da23e3ed422bf24154ced0f6`, schema 1 revision 1. Model is a gameplay approximation, never a source of scientific facts or live encounter evidence. Extensions and regional simulation filters are not represented by the offline mobile snapshot.

To refresh/check, from the iOS repository:
```sh
python3 Scripts/sync_food_web.py ../NeonOcean_Raspberry/godot/data/food_web_v1.json
python3 Scripts/sync_food_web.py ../NeonOcean_Raspberry/godot/data/food_web_v1.json --check
bash Scripts/validate_protocols.sh
```
From Raspberry repository: `python3 -m unittest discover -s tests -p test_species_education.py`.

No OTA release created. No full closure claimed without runtime evidence.
