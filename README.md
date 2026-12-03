# NeonOcean Raspberry Pi

[☕ Buy me a coffee · 请开发者喝杯咖啡 · Invítame a un café](SUPPORT.md)

Raspberry Pi 4B (8 GB), Godot 4.3+ Compatibility renderer, Raspberry Pi OS 64-bit Desktop.
Phase 00/01 foundation plus Phase 02 BLE feeding draft; not the complete V1.0 ecosystem.

## Run on Pi / Mac
Install a Godot 4 ARM64 build appropriate for the OS. On Raspberry Pi OS Desktop enable VNC with raspi-config, connect to the graphical desktop, and run from its terminal:
```sh
git clone https://github.com/crazypoo/NeonOcean_Raspberry.git
cd NeonOcean_Raspberry
git switch feature/pi-foundation # only until PR is merged
godot --path godot
```
Use the actual Godot executable name/path (e.g. godot4) if different. No Python dependencies are needed for standalone visual preview. The application defaults to a 1280x720 logical canvas and scales to the window.

- Left click: drop food at pointer X from the top.
- Space: drop food in the middle.
- F11: toggle fullscreen/windowed.
- F3: toggle debug FPS.
- Esc: leave fullscreen; in windowed mode quit.

VNC must share a running graphical session with a usable OpenGL renderer. Godot --headless is for simulation tests, not viewing animation. For headless Pi with no monitor configure a virtual output supported by your compositor; exact steps depend on installed Raspberry Pi OS. See docs/VNC.md.

## Tests
```sh
godot --headless --path godot --script res://tests/simulation_test.gd
```
See docs/IMPLEMENTATION_STATUS.md for scope and pending hardware validation.

## BLE feeding preview
See [setup](docs/BLE_SETUP.md) and [wire protocol](docs/BLE_PROTOCOL_V1.md). Use the dev launcher on the Pi desktop. Python standard-library tests: `python3 -m unittest discover -s tests -v`.

## Phase 03 resource OTA
See [OTA setup and package builder](docs/OTA_SETUP.md) and [wire protocol](docs/OTA_PROTOCOL_V1.md). OTA is disabled unless an operator provisions a trusted Ed25519 public key; standalone visual preview and BLE feeding remain usable. Existing built-in resources require no key.

## Phase 04 world preview
23 built-in resource categories, 73 initial individuals/colonies, world X range -640..1920 for migratory species. F3 displays visible/world counts. Behavior is nonlethal and simplified; Phase 05/06 add life, reproduction and food web.

F4 cycles balanced / emphasized large-creature / compact display ratios (visual only, not true physical scale). These are local debug controls; phone scene controls are Phase 07.

## Phase 05 artificial life
F5 toggles life-clock 1x / 10x; F6 cycles pet / natural / view (natural permits permanent in-session death). F3 shows life counts. Default pet mode supports breeding and protects against permanent death. Life timers are illustrative game seconds, not real species durations. See docs/PHASE_05.md.

## Phase 06 autonomous ecology
Food-web pursuits, nonlethal pet-mode captures, optional lethal natural-mode predation, territory resources/conflicts, sparse social relations and normalized water indices. F7 toggles the territory debug overlay. F3 shows ecosystem statistics. See docs/PHASE_06.md. Gameplay profiles are illustrative, not real aquarium care advice.

## Phase 07 scenes
F8 cycles seven presets (local temporary override); BLE Scene Service supports revisioned editing, 30-second visual preview, save/activate, schedule and import/export. Set NEONOCEAN_SCENE_ROOT and NEONOCEAN_OTA_ROOT for persisted config and signed scene packs. See docs/PHASE_07.md and docs/SCENE_PROTOCOL_V1.md.

## Phase 08 persistence
Run `bash deployment/run_world_preview.sh` for standalone persistent VNC preview or the existing BLE launcher. F9 saves now; normal exit and 30-second autosave. See docs/PHASE_08.md and docs/DEVICE_PROTOCOL_V1.md. Plain `godot --path godot` without NEONOCEAN_WORLD_ROOT remains ephemeral.

## Phase 09 deployment
F10 cycles auto / low / balanced / high visual quality. Launch via either preview script; both now use a signal-aware supervisor. Set NEONOCEAN_QUALITY=low for slow displays, NEONOCEAN_FULLSCREEN=1 for kiosk mode. Local diagnostics: `python3 -m deployment.diagnostics`. User-session systemd install: `bash deployment/install_user_service.sh` (does not enable/start automatically). See docs/PHASE_09.md and docs/V1_ACCEPTANCE.md before release.

## Consumer BLE binding (BLE-UX)
Start `bash deployment/run_ble_preview.sh` without NEONOCEAN_PHONE_ADDRESS. First-time pairing window opens automatically; tap Add phone or F2 to reopen. Phone discovers Feeding Service and Binding Service, reads public device info, writes CLAIM to authenticated characteristic (system passkey prompt), then reads binding status. Existing UUIDs and frame formats stay the same; **binding mode status is read-only, not notify**, to isolate phone responses. Legacy explicit MAC mode retains old notification behavior for development only. See docs/BINDING_PROTOCOL_V1.md and docs/BLE_UX.md.

## Raspberry Pi performance hot path
The supervisor selects the Pi profile (initial low/auto, 640x360 internal canvas). Cached renderer is default in graphics sessions; `NEONOCEAN_RENDERER=vector` restores reference geometry drawing. `NEONOCEAN_INTERNAL_SCALE=0.5`, `NEONOCEAN_QUALITY=low`, `NEONOCEAN_PARALLEL=1` (experimental), `NEONOCEAN_BATCH_CREATURES=0`, `NEONOCEAN_GPU_WEEDS=0` are independent controls. For an isolated CPU A/B benchmark stop the aquarium and run `bash deployment/perf_benchmark.sh`. From SSH while running, `python3 -m deployment.perf_probe` prints health metrics. F3 displays tick/simulation/draw CPU timings and lost simulation seconds. No Pi FPS claim until measured. See docs/PI_PERF_001_040.md.

## Deep performance and software OTA
See docs/PI_PERF_041_060.md and docs/SOFTWARE_OTA_V1.md. Default AI decisions are staggered (`NEONOCEAN_AI_INTERVAL=3`), 30Hz movement retained. Optional `NEONOCEAN_ASYNC_SIM=1` uses isolated world tasks and detached render snapshots; compare actual FPS and latency against serial. Signed software updates use the separately installed stable user-mode bootstrap and locally configured HTTPS bundle/key, owner-only BLE Service 0050. Re-run install_user_service.sh with the aquarium stopped for one-time provisioning. No OS or Godot engine upgrade via this service.

Software OTA defaults to [GitHub Releases](https://github.com/crazypoo/NeonOcean_Raspberry/releases/latest/download/neonocean-release.zip); first provision the reviewed repository signing public key using `tools/provision_software_signing.sh` on a trusted release computer and the user-service installer on Pi. A signed release must exist before checking for updates. See docs/SOFTWARE_OTA_V1.md.

## Native motion (PI-PERF-061–080)
Build optional Godot 4.3 native kernel on Linux: `sudo apt install -y g++ scons git`, then `bash deployment/build_native.sh`. The generated godot/native directory is intentionally ignored; signed releases include the architecture-specific output automatically. Compare `bash deployment/perf_benchmark.sh` (native 0/1, identical AI interval 3). Native backend reported by benchmark and SSH health probe; if missing, fallback is GDScript. Optional `NEONOCEAN_ATLAS=1` and `NEONOCEAN_DYNAMIC_SCALE=1` are independent visual experiments. See docs/PI_PERF_061_080.md.

## Thermal and mobile graphics
Owner-only Graphics Service 0060 allows live quality, atlas, dynamic resolution and base internal resolution changes. Settings survive restart/OTA. See docs/GRAPHICS_PROTOCOL_V1.md and docs/PI_PERF_081_100.md. Native API 2 adds food/prey lookup and movement integration; rebuild native library or install signed ARM64 release. Set NEONOCEAN_NATIVE_EXTENDED=0 for previous native path.

## Low-memory boards (up to 2 GiB)
The Linux supervisor detects MemTotal <= 2 GiB and defaults to six cached poses per creature shape instead of twelve, 640x360 internal render size, adaptive resolution and separate textures (no CPU-backed atlas pages by default). The 30 Hz world simulation, population, AI and persistence are unchanged. Explicit environment settings and saved graphics settings are respected. Set `NEONOCEAN_LOW_MEMORY=0` to disable the reduced pose cache, or `=1` to force it. Health JSON includes `lowMemory` and `cacheFrameStride`. Compare RSS, swap, FPS and dropped simulation seconds on real hardware before declaring a board supported.

## Support the developer · 支持独立开发者 · Apoya el proyecto

Enjoy NeonOcean? A GitHub Star, feedback or a share is always welcome. If you would like to support independent development, you can voluntarily buy the developer a coffee (CNY 25) via WeChat Pay or Alipay. No payment is required to support or use the project.

| WeChat Pay · 微信支付 | Alipay · 支付宝 |
| :---: | :---: |
| <a href="wechat-pay.png"><img src="wechat-pay.png" width="220" alt="WeChat Pay — CNY 25"></a> | <a href="alipay.jpg"><img src="alipay.jpg" width="220" alt="Alipay — CNY 25"></a> |
| [Original QR](wechat-pay.png) | [Original QR](alipay.jpg) |

Verify the recipient and amount in the payment app before confirming.

[Support NeonOcean / 请开发者喝杯咖啡](SUPPORT.md) — English · 简体中文 · 繁體中文 · Español · 閩南語.
