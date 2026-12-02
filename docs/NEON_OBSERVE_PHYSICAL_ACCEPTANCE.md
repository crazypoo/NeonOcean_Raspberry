# OBSERVE-033 / 039 / 040 physical acceptance

This is a runbook, not a PASS report. Use the current Raspberry and iOS
main revisions, a real Pi display and real iOS 17+ devices. Do not enable
unrelated ecological changes to make a gate pass. No OTA is implied.

## 033 — local accessibility

The Godot 4.3 canvas retains the existing keyboard and touch controls.
The optional GTK3 companion uses native buttons and selectable status
labels that a Linux desktop screen reader can access over AT-SPI. It
does not require an engine upgrade, run a remote endpoint, or inject
pointer/feeding input. Only the desktop user can write the private
renderer runtime mailbox. Renderer commands expire after 3 seconds,
bind the PID and world activation scope, and are rejected during
pairing, suspend, switch or headless execution.

On Raspberry Pi OS, install missing optional desktop packages explicitly:

    sudo apt install python3-gi gir1.2-gtk-3.0 orca

Do not run the companion or Orca as root. From the same graphical user
session and repository root, set RUNTIME to the active renderer's actual
NEONOCEAN_RUNTIME_DIR (the private directory containing health.json).
Do not guess its name or dump process environment secrets.

    /usr/bin/python3 -m tools.observe_access --runtime "$RUNTIME"

Start Orca using desktop accessibility settings. Test Tab/Shift+Tab,
Enter/Space, name and state announcements, actual camera changes,
child filter, map, screenshot, timeline previous/next/close. Inspect
the renderer after each command; "applied" is not a rendered-frame
receipt. Test command rejection during pairing and after world switch
or service restart. On the original display Shift+F7 enables the
keyboard focus mode, Esc exits, and Shift+F8/F9/F10 are existing
timeline/child/still shortcuts. Verify no feeding from observation
controls. Repeat on 480x320 and a large screen.

## 039 — measured physical soak

Use the actual deployed revision; ensure the checkout is clean and
matches the running renderer. Keep normal temperature protection
enabled. Do not switch world, restart, suspend the display or change
quality settings during the test. Warm the aquarium first. Record
board, active resolution, resident count, rendering quality and
cooling setup separately in the operator notes.

    umask 077
    mkdir -p "$HOME/observe-evidence"
    python3 -m tools.observe_soak --health "$RUNTIME/health.json" --duration 1800 --output "$HOME/observe-evidence/soak.json" --samples "$HOME/observe-evidence/soak.jsonl"

While it runs, perform at least three successful still captures and
three successful timeline pages, and exercise manual/follow/automatic.
A command request or a failed capture does not count. The gate checks
P05 FPS >=20, temperature <=80 C, no active throttle or memory pressure,
RSS and Godot memory growth <=64 MiB, bounded readback/worker telemetry,
heartbeat, monotonic counters, advancing simulation and no new save
errors. These are provisional acceptance thresholds, not measured
results. A 30-minute test is the minimum; repeat for longer sessions
and representative populations/resolutions before product release.

## 040 — joint acceptance

Use two distinct real iOS 17+ devices with small and large displays,
paired to the same real aquarium. Exercise the actual BLE-only path
and the actual LAN path; prove the renderer receipt rather than
assuming a queued request is rendered. Test guest/owner restrictions,
world changes, stale pages, child diary, scientific sources, retained
growth, migration and occurrence/decision evidence, background/reconnect,
VoiceOver and large Dynamic Type. Test the physical Pi controls and
sleep/resume with ongoing ecology. Never use a simulator screenshot
as proof of a physical device.

Create the empty evidence manifest:

    python3 -m tools.observe_acceptance template "$HOME/observe-evidence/manifest.json"

Fill the real revisions, device model/OS, board and every case result.
Each passing case requires an actual evidence file relative to this
directory, a sha256 digest and operator notes documenting the observed
behavior. Keep private raw diagnostics local; redact identifiers,
pairing codes, addresses and secrets from shareable evidence. Do not
mark an unavailable or unexecuted case as pass.

    python3 -m tools.observe_acceptance verify --manifest "$HOME/observe-evidence/manifest.json" --summary "$HOME/observe-evidence/soak.json" --samples "$HOME/observe-evidence/soak.jsonl" --output "$HOME/observe-evidence/acceptance.json"

The checker requires exact case coverage and replays the raw soak at
the default thresholds. It checks consistency, not authenticity or
human observations. Only a reviewed actual hardware report can close
040 or promote any remaining candidate to verified.
