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

100: read-only `python3 -m deployment.acceptance` audit requires exact candidate commits, GitHub CLI access, a real 72-hour JSONL log and all nine manual hardware attestations. Checks each sample, gaps, duration and latest CI for exact commits; does not publish, modify release pipeline or certify truth of human attestations. Missing/short/failed evidence exits nonzero. Example manual-checks JSON has raspberryCommit, iosCommit, board, checks containing boolean values for hdmi_800x480, ble_owner_binding, lan_authenticated_transport, feeding, world_switch, world_restart, signed_resource_ota, signed_software_ota_rollback, power_loss_recovery; set true only after actual execution. Run on desktop with gh authenticated for both repos. Hardware log header must use --build-commit and --board on the device.

090/097 follow-up: seven-day run 46249794282 passed the previous criteria with 54 individuals, 26 species, 13 births, 91 deaths and 52 immigrants at day seven. However, 79 hypoxia deaths during startup were unacceptable for companion continuity. Add deficit-proportional atmospheric exchange only in open surface natural worlds (0.05 per water update, provisional game parameter), leave closed/deep and low-oxygen risks intact, add regression and require no mass hypoxia (>25% initial population) during the first three simulated hours. The stricter run must pass before release acceptance. No biological ages changed.
