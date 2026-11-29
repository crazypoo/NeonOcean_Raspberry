# Product hardware acceptance (MEM/HW)

No board is certified by this document alone. Use Raspberry Pi OS 64-bit or a compatible ARM64 Linux desktop, Godot 4.3+ Compatibility renderer, hardware GL, BlueZ and Wi-Fi. Native motion is optional; rebuild for the actual board.

| Target | Profile | Status |
|---|---|---|
| Pi 4B 2 GB | 640×360, six poses, dynamic scale | Hardware soak pending |
| Pi 4B 1 GB | 480×270, four poses, dynamic scale | Hardware soak pending |
| Orange Pi 3B RK3566 | Linux ARM64, Mesa hardware GL, BlueZ | Port verification pending |
| 800×480 HDMI | compact debug overlay, same logical coordinates | physical display verification pending |

The supervisor reads Linux MemAvailable every two seconds. Warning/critical levels lower render scale and animation poses and clear existing caches on transitions. Restore after 30 seconds of sufficient available memory. No population or ecology rules change.

## Hardware checks

1. Run `python3 -m deployment.diagnostics` and `python3 -m deployment.perf_probe`. Confirm hardware renderer, not llvmpipe or softpipe, and inspect memory pressure.
2. Verify fullscreen HDMI at 800×480 and pairing text, feeding coordinate mapping, BLE binding and Wi-Fi transport.
3. Verify all scenes, 100-individual stress world, resource/software OTA and persistence recovery. Use a disposable test world; do not overwrite household world.
4. With the graphical supervised service running, use `python3 -m deployment.soak_test --hours 72 --interval 10 --output soak.jsonl`. It does not launch or restart the service and exits nonzero on detected failures. Inspect dropped simulation seconds, swap growth, RSS externally, temperature and FPS; perform actual interaction tests. A short run is not a 72-hour certification.

OCEAN-WORLD-099: use current main renderer (enginePid heartbeat required). Soak v2 rejects stale saves (>90 s), restarted engine, missing/critical temperature, software renderer, current power/thermal flags, empty/uninitialized world and excessive dropped simulation seconds (default 60 per run). Keep default 72-hour duration and >=20 FPS for initial acceptance. JSONL summary durationQualified is not a substitute for physical interaction/OTA/power-loss testing. Record board, build commit and cooling setup separately. No physical pass implied by CI.

For candidate evidence, append `--build-commit <40-hex-source-commit> --board "Pi4B 2GB active cooling"` to soak_test. On desktop run `python3 -m deployment.acceptance --raspberry-commit <sha> --ios-commit <sha> --board "Pi4B 2GB active cooling" --hardware-log soak.jsonl --manual-checks manual.json` after separately executing manual checks. See OCEAN_WORLD_091_100.md. The audit is read-only and does not automatically publish an OTA.
