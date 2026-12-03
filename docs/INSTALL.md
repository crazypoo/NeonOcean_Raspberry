# Installation & operations

This page contains the setup and runtime instructions intentionally kept out of the project homepage. For the multilingual project introduction and feature overview, see [README.md](../README.md).

Commands below assume the current directory is the repository root unless stated otherwise.

## Run on Pi / Mac

Install a Godot 4 ARM64 build appropriate for the operating system. On Raspberry Pi OS Desktop enable VNC with `raspi-config`, connect to the graphical desktop, and run:

```sh
git clone https://github.com/crazypoo/NeonOcean_Raspberry.git
cd NeonOcean_Raspberry
git switch feature/pi-foundation # only until PR is merged
godot --path godot
```

Use the actual Godot executable name/path (for example `godot4`) if different. No Python dependencies are needed for the standalone visual preview. The application defaults to a 1280x720 logical canvas and scales to the window.

- Left click: drop food at pointer X from the top.
- Space: drop food in the middle.
- F11: toggle fullscreen/windowed.
- F3: toggle debug FPS.
- Esc: leave fullscreen; in windowed mode quit.

VNC must share a running graphical session with a usable OpenGL renderer. Godot `--headless` is for simulation tests, not viewing animation. For a headless Pi with no monitor, configure a virtual output supported by the installed compositor; exact steps depend on the Raspberry Pi OS image. See [VNC development](VNC.md).

## Tests

```sh
godot --headless --path godot --script res://tests/simulation_test.gd
python3 -m unittest discover -s tests -v
```

See [implementation status](IMPLEMENTATION_STATUS.md) for scope and pending hardware validation.

## BLE feeding preview

See [BLE setup](BLE_SETUP.md), [BLE UX](BLE_UX.md) and [BLE protocol](BLE_PROTOCOL_V1.md). Use the dev launcher on the Pi desktop. Do not run the graphical application as root.

## Resource and software OTA

See [OTA setup and package builder](OTA_SETUP.md), [OTA protocol](OTA_PROTOCOL_V1.md) and [software OTA](SOFTWARE_OTA_V1.md). OTA is disabled unless an operator provisions a trusted Ed25519 public key; standalone visual preview and BLE feeding remain usable. Never commit private signing keys.

## Deployment and operations

- [VNC development](VNC.md) — graphical sessions, headless display guidance and controls.
- [Phase 05 artificial life](PHASE_05.md) and [Phase 06 autonomous ecology](PHASE_06.md) — simulation modes and debug controls.
- [Phase 07 scenes](PHASE_07.md) and [scene protocol](SCENE_PROTOCOL_V1.md) — phone-controlled scenes.
- [Phase 08 persistence](PHASE_08.md) and [device protocol](DEVICE_PROTOCOL_V1.md) — world state and persistence.
- [Phase 09 deployment](PHASE_09.md) and [V1 acceptance](V1_ACCEPTANCE.md) — user service and release checks.
- [Pi performance](PI_PERF_001_040.md), [deep performance](PI_PERF_041_060.md) and [native motion](PI_PERF_061_080.md) — measured performance paths.

Before release, read [implementation status](IMPLEMENTATION_STATUS.md) and the relevant acceptance document. A working preview or passing simulation test is not evidence that every physical Raspberry Pi configuration has been accepted.
