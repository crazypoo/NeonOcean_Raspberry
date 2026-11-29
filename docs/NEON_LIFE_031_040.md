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


## Follow-up: NEON-LIFE-033 / 036 / 038 / 039 / 040

- 033: Expanded curated teaching examples from four to nine groups (including seagrass/dugong, polar consumers, Atlantic tuna, algae grazers and filter feeders). All 54 species-level cited diet fields can now supply an individual feeding example; unknown/group-only entries are not promoted to species-level scientific facts. Existing citations are reused, not independently re-reviewed. This is not an exhaustive real-world food web.
- 036: Added optional `individual.record.relationshipScope` (schemaVersion, revision, sourceBlob, biomeId, speciesIds) from the same committed world snapshot. Old snapshots/firmware omit the field; unknown custom species remain excluded. iOS validates structure and only uses resident filtering if the canonical source blob and revision match. Visitors and introduced built-ins actually present are retained; these are potential relationships, not observations of live encounters. A mismatched source uses explicitly labelled offline global fallback. No new BLE/LAN command is required.
- 038: Existing signed NeonPack upgrade and rollback code remains unchanged. Added regression proving resource activation/rollback preserves the built-in graph/education files and does not silently attach scientific identity to custom taxa. Built-in resource data still follows software updates; this does not add a new official catalog OTA format. Actual hardware OTA and rollback remain unverified.
- 039: Added Raspberry tests for resident filtering, legacy fallback, scope bounds, and OTA resource isolation; added iOS tests for scoped wire decoding, malformed scope rejection, graph fingerprint mismatch and world membership. Added iOS main/workflow_dispatch cross-repository CI for graph sync, education equality, Raspberry regression (including OTA), and Swift protocol/renderer checks.
- 040: Remote source read-back confirms selected canonical graph fields, source blob and education bytes match across repositories; 120 built-in IDs and 54 cited diet entries. Static data checks confirm the Antarctic krill / blue whale and orca / blue whale resident-filter examples. Full CI results, Xcode application build, physical BLE/LAN and hardware OTA regression are not yet confirmed.

The cross-platform workflow is `NeonOcean_iOS/.github/workflows/neon-life-regression.yml`. Run it via Actions or execute the documented local test commands plus `python3 -m unittest discover -s tests -p test_food_web.py` and `python3 -m unittest discover -s tests -p test_ota.py` in Raspberry. No OTA release has been published.
