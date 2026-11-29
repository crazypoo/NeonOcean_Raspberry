# OCEAN-WORLD-091–100 — performance, migration and long-term acceptance

The original plan defined this group, not individual IDs. This working mapping is explicitly adopted for implementation:
| ID | Scope and acceptance |
|---|---|
|091|Cache bundled species definitions; installed overlay remains current; no recurring disk JSON read.|
|092|Remove duplicate region sync; bounded 100-individual performance regression; hardware timing measured separately.|
|093|Offline world-set completeness; reject missing settled database or snapshot.|
|094|Verify backup index inventory and hashes; recover to new root only.|
|095|Migration/rollback fault injection and identity preservation.|
|096|15 regional starter environment and persistence regression.|
|097|7/30-day reduced-cadence natural ecology, retain life, births/deaths, at least 13 species; not real-time movement.|
|098|Python/Godot/native/iOS compatibility and CI evidence tied to commit.|
|099|72-hour physical Pi hardware soak and interaction acceptance; no synthetic hardware pass.|
|100|Release acceptance gate, recorded evidence and explicit remaining blockers.|
No OTA publication or changed biological lifespan. Current backups exclude shared registry, keys and legacy external policies. Do not mark 097/099/100 complete without actual evidence.

099: hardware runner v2 checks real engine PID, heartbeat/save age, initialized nonempty world, software rendering, thermal/power and memory faults, FPS and cumulative drop budget. A run shorter than 72 hours never qualifies. Default FPS >=20, cumulative dropped simulation seconds <=60, no critical thermal or active throttle; provisional acceptance limits, not measured board ratings. Manual BLE/LAN, feeding, HDMI, OTA and power-loss checks remain separate. 097 workflow also triggers on regional simulation/food-web changes.
