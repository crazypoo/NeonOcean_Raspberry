# NEON-DISPLAY-001–040 implementation ledger

Base: 808dea9b276e207ac2f14a04561fad69d6acc074. First implementation batch; not hardware acceptance.

- 001–002: engine display backend/session, reported screen/window pixels and DPI in displayV1 heartbeat. DRM connector/EDID and real Wayland/X11 validation still required.
- 003–006: fixed logical world, existing independent observation window and internal render target; uniform fit geometry with eight-resolution fixture. Actual framebuffer/UI regression pending.
- 007–009: DPI reported; safe areas, responsive fonts and physical touch remain open. Reject feeding clicks outside the logical ocean. Geometry conversion fixture is not a hardware touch test.
- 010: additive versioned local health projection, not yet negotiated over BLE/Wi-Fi.
- 011–020: existing fixed-aspect presentation and low internal render scale preserved; adaptive background/UI/rotation/4K screenshot tests still required.
- 021–030: hotplug/headless transitions, rollback, persistent orientation, graphics V2 and iOS/SPI validation remain open. Graphics V1 is unchanged.
- 031–040: eight synthetic size fixtures supplied. No real-device evidence or performance claims.

Run: `godot --headless --path godot --script res://tests/display_contract_test.gd`. Real evidence must include connector and output mode, actual internal target, screenshots, touch, FPS and hotplug. Never infer physical pixels from a logical compositor window. No world, capacity, save or release-gate changes.

## Batch 2
Passive connector debounce sampled by supervisor; missing DRM inventory means unknown, not headless. Additive safe displayV1 diagnostic fields (reported screen/window are compositor values, not verified active HDMI mode). Shared responsive pairing geometry and hit testing, modal feeding guard, headless fullscreen guard. No compositor mode change, orientation persistence, display restart, V2 write or SPI driver mutation enabled. All real-screen and Godot execution evidence remains pending.

## Batch 3: presentation V2
Owner-only LAN settings `display-v2` (8-byte SET, 10-byte status), independent revision and durable pending/previous configuration. Supervisor rolls back after 20 seconds without matching renderer heartbeat. Applies only aquarium presentation: fit/expand (bounded area), clockwise/counterclockwise rotation, not OS HDMI mode. Renderer uses centered uniform transform and fills extension with scene color; touch follows Node2D inverse transform. V1 settings unchanged. No physical mode, DRM master, SPI driver or actual headless process handover implemented. Hardware and compiled integration gates remain open.

Read-only local CLI now includes X11 xrandr / Wayland wlr-randr active mode parsing and SPI/framebuffer inventory. No compositor configuration or SPI installation attempted; unavailable tools return unavailable. Session probes are operator-invoked, not a renderer/CI hotplug guarantee.

## Batch 4
Session-reported active modes integrated at five-second intervals; safe numeric projection only. BLE V2 characteristics 0063/0064 use existing graphics owner authorization and resource/scene/feeding busy gates. Shared oriented HUD safe canvas and bootstrap panel. Optional HDMI-only process handover with NEONOCEAN_AUTO_DISPLAY_HANDOVER=1, three stable samples, no SPI devices, healthy initialized world, no pending presentation/OTA trial, and save-ok before relaunch. Manual headless is not reversed. Handover restarts engine and radio, not seamless tick continuation; real reconnect and failure recovery remain unverified. No OS mode mutations or driver installation.

## Batch 5
Opt-in same-process graphics suspension (NEONOCEAN_AUTO_RENDER_SUSPEND=1) supersedes saved process handover when active; excludes live-capture configuration and manually headless sessions. RenderingServer.render_loop_enabled is changed without stopping simulation, persistence, or radio. Wake on unknown/connected/SPI, stale marker, pairing, or pending settings. Does not guarantee recovery from compositor/GPU loss. Debug HUD uses bounded shared safe geometry with modal exclusion. Tests added, not executed in connector environment.

Shared render-only water gradient drawn behind weed meshes; replaces overpainting parent background. Uses inverse presentation transform for visible extent and touch, explicit mouse emulation for touch. Not a screenshot or physical touch calibration.

Display V2 ACK now requires a matching draw key and a Godot frame_post_draw event, invalidated by geometry or render suspension. This establishes an engine render event, not physical panel visibility. Unrendered or timed-out requests must not be reported as applied. iOS polls boundedly for the final revision without retransmitting SET.

## Batch 6: physical display transaction
Local-only physical HDMI mode/rotation with explicit NEONOCEAN_PHYSICAL_DISPLAY_CONTROL=1, one active output, valid EDID, advertised resolution/rate, SPI exclusion, durable previous state, exact backend readback and independent local confirmation. CLI `python3 -m deployment.display_mode inspect|stage|confirm|rollback|restore`; supervisor watchdog retries expiry and optional confirmed restore with NEONOCEAN_RESTORE_PHYSICAL_DISPLAY=1. No remote OS mode changes, no SPI driver install. Backend and physical touch still require hardware testing.

Custom ceiling V2: additive render-v2 LAN / GATT 0065/0066, 8-byte SET and 10-byte status, independent revision. 0 removes override; 480–1280 width in 32px increments (16:9), cannot raise V1 preset or thermal/memory cap. Status confirms exact renderer width only after matching render frame; non-eighth effective V1 scale is unknown rather than rounded. V1 SET shape unchanged.

Legacy framebuffer protection now covers SPI devices and non-DRM framebuffer names even when the SPI sysfs inventory is empty. Read-only framebuffer virtual size, bpp and rotation evidence; never infer physical output or install an overlay. Confirmed physical-mode restoration uses a durable pending journal and rollback on failure. Physical calibration and real-panel compatibility remain hardware gates.

CLI stage additionally refuses changes without a fresh local supervisor guardian heartbeat. Explicitly configure the supervisor service first; physical rotation and aquarium-content rotation are distinct controls and should not both be applied to compensate for a single physical installation. SPI/legacy framebuffer is read-only.

## DISPLAY-031–040 virtual graphical acceptance
`bash deployment/display_matrix.sh <new-output-directory>` runs real GL Compatibility aquarium scenes in isolated Xvfb processes at all eight output window sizes, three rotations each, 80 measured frames per orientation after warm-up, simulation progress and inverse transform checks. PNGs are internal viewport readbacks, not physical screen photographs. The manual-only DISPLAY workflow uploads logs, images and strict validated commit-bound report; normal headless regression now includes display geometry. Virtual performance is not Pi performance, touch geometry is not real hardware input, and physical acceptance remains pending. No release or capacity gate changed.

Physical evidence collector and operator runbook added. Collects read-only fresh health, compositor output/DRM/SPI and optional operator photos; reports candidate evidence only. Tests check rejection of incomplete virtual matrix and prevent physical promotion from telemetry alone.
