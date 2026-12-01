# DISPLAY-031–040 acceptance runbook

Do not change a production world's configuration solely to produce evidence. The graphical workflow is a virtual smoke and uses isolated standalone demo worlds. Its 24 viewport PNGs and frame metrics are not physical output screenshots, not Pi performance, and not a release gate.

| ID | Required real screen | Evidence |
|---|---|---|
| 031 | 480×320 SPI or actual panel | read-only SPI/framebuffer + photograph + touch |
| 032 | 800×480 | active output + photograph |
| 033 | 1024×600 | active output + photograph |
| 034 | 1280×720 | active output + photograph |
| 035 | 1920×1080 | active output + photograph |
| 036 | 2560×1080 | no stretch or cropping of controls |
| 037 | 1080×1920 | portrait, all three app orientations |
| 038 | 3840×2160 | physical 4K, bounded internal render target |
| 039 | physical input | tap each pairing/confirm control, feed, outside-canvas rejection, rotate/repeat |
| 040 | report | exact source SHA, logs, screenshots, frame metrics, thermal and throttling evidence |

## Virtual run

    bash deployment/display_matrix.sh /tmp/display-evidence-new

Manual GitHub workflow DISPLAY virtual graphical acceptance produces the same artifacts.

## Real running Pi

Find the supervisor's private runtime from the running service configuration; do not expose tokens or use a guessed directory. Collect 30–120 s on each real screen, after stable warm-up and using the installed release's exact source SHA:

    python3 -m tools.display_physical_evidence --runtime /path/to/private/runtime --case 31 --duration 60 --sha <installed-source-sha> --output display-031.json

Optional --photo accepts an operator-supplied PNG, not an engine viewport screenshot. Keep pairing passkeys out of screenshots and photos. For SPI, framebuffer virtual_size does not prove panel resolution; record panel model, wiring/driver, physical photo and observed touch results. Never automatically install a driver. Physical mode switching is opt-in and must be tested on a spare HDMI display, not an unknown SPI panel.

Review p50/p95/p99/max, FPS, temperature, current throttle, dropped simulation time, completed simulation steps and save errors. Compare like-for-like population, quality, rendering backend, temperature and internal dimensions. No FPS target is inferred from virtual runs.

For DISPLAY-039, document physical input point, observed hit, orientation, device, expected action, pass/fail; verify no food is dropped on modal or outside ocean. For DISPLAY-021–024 regression, record PID before and after sleep/wake, advancing tick counter, save status, BLE/Wi-Fi reconnect and timeout rollback. Keep a known-good image available. No automatic certification from self-reported telemetry.

## iOS

Build Debug/Release, run hosted XCTest (including Graphics V1, Display V2 and Render Ceiling V2), test real BLE and LAN on the same Raspberry build, exercise disconnect during SET without retry, owner/member restrictions, rollback, and rotate iPhone in both supported orientations. Verify Dynamic Type, scroll reachability and button states. Record real device screenshots separately.

All 031–038 physical cases, 039 physical input and 040 hardware performance remain pending until reviewed actual evidence is attached. No capacity increase or OTA promotion follows a virtual-only pass.
