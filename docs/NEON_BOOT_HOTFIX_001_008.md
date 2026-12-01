# BOOT-001–008: Godot 4.3 startup regression

Physical report at 00e31fd: official Godot 4.3 could not infer next, foreground_saved, pos or local_pos in ocean_view.gd. The four expressions now use explicit bool / Vector2 types without changing their values.

- BOOT-001–004: explicit types for reported parse errors.
- BOOT-005–006: run every project GDScript through the actual pinned Godot parser; aggregate errors even when Godot exits zero. Gate is in the existing Godot workflow. Run locally: python3 -m deployment.boot_guard --godot godot
- BOOT-007: supervisor preflights entry before world recovery or radio startup, reports child exit and heartbeat context. Parse errors exit 65; installed systemd units prevent automatic restart for this code and use four starts per 300 seconds for transient failures. OTA trial rollback remains the stable launcher's responsibility. Existing unit files must be updated explicitly; git pull alone does not update installed units.
- BOOT-008: isolated managed headless health and graceful stop smoke in Godot and native workflows, plus existing LAN and LiveView protocol suites. Native smoke requires native backend. Physical BlueZ, hardware video and actual graphical Pi acceptance remain separate; do not claim integrated radio or media playback from hosted tests.

Pi recovery (if current points to the checkout): stop the user service, inspect git diff before pulling (local emergency edits may conflict), git pull --ff-only origin main, run the entry check and full gate, run deployment/install_user_service.sh explicitly after reviewing current and pinned key, reset-failed and start. Do not delete any world, change current symlink, or reset OTA state. The installer retains existing current and pinned key and refuses unresolved software trials. If current points to a signed release rather than checkout, use the signed OTA process, not a symlink override.

Acceptance: record Git SHA, Godot version, full parse count, CI results, fresh health, actual radio-ready, iOS LAN and LiveView playback, stable PID and no restart growth on Pi. No physical results are asserted by this document.

## Second physical parser pass (Godot 4.3, 1d4e34c)

Operator evidence: 51/105 scripts passed, 54 failed. Five independent source defects and one dependent test call were observed: region_budget.gd valid inference; visitor_capacity.gd Object.disconnect signature collision; background_budget_test.gd estimate inference; display_render_acceptance.gd ok inference; persistence_test.gd duplicate uid; scale_capacity_test.gd visitor API calls. Fix explicit bool/float types, rename visitor-only disconnect to disconnect_peer including expiry, empty-frame release and both test calls, and rename the inner layout loop variable. Preserve actual engine signal disconnect methods, ecological accounting and anti-replay behavior. No warnings suppressed. Full Godot parser and runtime acceptance remain pending until real execution; 54 failed scripts are not 54 independent defects.
