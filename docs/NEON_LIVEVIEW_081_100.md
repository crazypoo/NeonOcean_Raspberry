# NEON-LIVEVIEW-081–100 V2.0: recovery, deployment and product acceptance

Baseline Raspberry 6d87bfc26a10400f21e3de5bc40f81f4cc98354a; iOS d70d0535d6e6358e246cdd39edf8acab22af91b1. This follows the original V2.0 task numbering. Earlier physical evidence is limited to SMPTE display and standalone V4L2 Level 3.1 startup. Prior continuous real aquarium playback and shared encoder acceptance are still open. No ecological model, feeding, save format, Bluetooth pairing policy, local display resolution, public Internet, STUN/TURN, microphone or OTA release changes.

## 081–090 recovery and deployment

081 ICE Restart: V1 only supports a single initial offer; same-session ICE restart is NOT implemented. Recovery instead tears down the old peer and opens a new authenticated session UUID, fresh SDP and ICE sequence. No resending an old offer/candidate or weakening address/ticket checks. A real in-place restart requires a versioned signaling transaction and physical interoperability tests.
082 Wi-Fi interruption/reconnection: formal viewer tracks explicit viewing intent. On a transient route loss, timeout or narrowly allowlisted media errors, wait for verified LAN and old media release. Delays 1/2/4 seconds, up to three attempts per outage, each readiness wait bounded to 25 seconds (plus in-flight HTTPS timeout); cancellation or user stop ends recovery. Resume only when the same stable device identity is available. Authorization failure, unsupported firmware, resource protection, invalid reply or explicit hardware qualification failure is terminal. Wi-Fi/router outage duration and recovery are not yet physically verified.
083 iOS foreground/background: stop video and recording on willResignActive, cancel recovery while suspended; existing NODeviceSession remains the owner of BLE/LAN. Resume viewing only on the visible foreground player if prior viewing intent remains and the same device is verified. Do not replay feeding, recording, photo or quality mutations.
084 screen lock/unlock: same foreground lifecycle; no background video decoding or recording; no automatic keep-awake. Device unlock recovery must be tested on physical iOS 17+.
085 Pi media restart: local private-runtime marker requested with deployment.reset_liveview; close only media sessions and wait for asynchronous retirement, retaining replay/terminal ledgers, LAN, BLE and Godot. Block offers/probes during reset. No restart of the complete process, no forced recovery of stuck V4L2 ioctl, and no separate process isolation claimed. If retirement is stuck, fence remains; operator must use existing service recovery.
086 multi-aquarium switch: recovery bound to verified stable UUID rather than network address or stale generation; new generation accepted only for same identity; another stable identity clears playback intent. No auto-start on different aquarium.
087 simultaneous phones: preserve previous opt-in two-viewer one-encoder path, same profile and independent authorization/retirement. Added synthetic 10,000-AU slow-consumer pressure and reset/replay tests. Real phones, actual RTP/RTCP and isolation remain open.
088 GStreamer dependencies: deployment/install_liveview_deps.sh --check is read-only; --install explicitly installs missing apt packages using system package sources and system Python. Inventory checks GI and required software plugin factories; V4L2 is optional and presence does not mean successful hardware encoding. No unattended apt update during OTA or on boot; no Phase 01 overall provisioning.
089 source and OTA: common code remains under services/ and deployment/, included by existing signed bundle builder allowlist; capability reports actual deploymentMode source/managed and recoveryMode newSessionV1. Dependencies installed on host, not inside signed bundle. Existing OTA signature/launcher/rollback and stable candidate promotion requirements unchanged. Actual signed candidate, managed release runtime and rollback not tested in this turn.
090 old devices: optional V1 capabilities, absent/unsupported media and 404/405/501 show an explicit localized unsupported state without new BLE media or disrupting ordinary device operations. Existing DEBUG receiver remains. Physical old-firmware matrix outstanding.

## 091–100 security, performance and stability
091 tests: six Python recovery/security/synthetic pressure cases in tests/test_liveview_recovery.py; three evidence cases in tests/test_liveview_evidence.py; two iOS XCTest cases added to existing NODeviceContractTests target for recovery classification and renderer evidence. Existing Python tests and iOS hosted XCTest workflow discover these.
092 authorization/replay: local reset does not clear replay ledger; terminal stop remains bound to exact token, identity and LAN addresses. Unknown version/restart/relay candidate rejected. No automatic retry for 401/403. Local actual four reset CLI checks passed on exact Git blob 80f89bad8a513315fe19052f8ee6d0d694ec9a05: mode 0600/exclusive creation, missing health, non-private runtime, existing symlink not followed. Installer Bash syntax passed on exact blob 68d8da039d5b83b990b4f11d4a9a102a72e1c72f. These are host checks, not real TLS/DTLS hardware acceptance.
093 multi-client pressure: bounded AU synthetic test; opt-in telemetry reports viewer count, logical encoder instances and per-peer RTP/capture/encoder counters, queue depth/drop. Not real packet delivery or independent measurement of hardware encoder processes.
094 weak network: existing RTCP/congestion controls and recovery classification; run physical Wi-Fi interruption/loss test on an isolated lab network. No root traffic shaping on normal device/network was applied. Full weak-network acceptance pending.
095 24h video: new opt-in liveview-health.json every five seconds plus deployment.liveview_soak recorder, and per-attempt iOS renderer progress evidence export. Long playback renews existing authenticated BLE-issued LAN ticket under the same transaction reservation before sending the next media request if necessary (540s client expiry); no replay. Detached LAN-only cannot renew via BLE until verified link resumes. 24h test requires continuous foreground playback, existing authorization, adequate storage/power, no lock or app switch; user manually controls auto-lock. Neither 24h test nor certificate/ticket renewal across a full day executed.
096 72h ecology/media coexistence: recorder observes fresh health, FPS, temperature, simulation steps and dropped simulated time, plus media counters. Must compare same-world idle/viewing performance and existing deterministic/long-duration ecology checks; scalar observations are not scientific equivalence. Not run.
097 memory/resources: private evidence includes BLE/media process RSS, open descriptors, OS thread count and retiring peer count. Compare baseline and after repeated start/stop; these are combined process metrics, not dedicated media memory or leak proof. No Instruments/Valgrind or long soak run.
098 Pi4B physical: evidence tool and checklist prepared, no physical access or pass asserted.
099 iOS17+ physical: formal viewer adds user-initiated Evidence action. Report is one manager attempt, version/build, first frame, sampled renderer/SDK count, frame age, observer gap and resets; does not certify visual motion or physical hardware decoding. Reconnect starts a fresh report. No screenshots of user content or raw SDK addresses. Full Xcode/phone/iPad tests pending.
100 dual-repo documentation, deployment and OTA: this document on both mains. Preserve signed software candidate workflow, source and iOS commit provenance and existing required physical approvals; no stable release or candidate promoted. Do not mark the product fully accepted before all required evidence.

## Update and test
On Pi source checkout:
    cd ~/NeonOcean_Raspberry
    git pull --ff-only origin main
    bash deployment/install_liveview_deps.sh --check
    python3 -m unittest discover -s tests -p 'test_liveview*.py'
    python3 -m unittest discover -s tests -p 'test_lan.py'
If software dependencies are missing only, explicitly run bash deployment/install_liveview_deps.sh --install. Stop viewing before maintenance. Keep original source overrides 90/91/92. Shared override 93 remains optional. Restart existing service once after pulling and build latest iOS on iOS 17+; verify single peer first. No change to systemd working directory or signed-release pointer by the scripts.

## Enable telemetry only for acceptance
    mkdir -p ~/.config/systemd/user/neonocean-ble.service.d
    cat > ~/.config/systemd/user/neonocean-ble.service.d/94-liveview-evidence.conf <<'EOF'
    [Service]
    Environment=NEONOCEAN_LIVE_EVIDENCE=1
    EOF
    systemctl --user daemon-reload
    systemctl --user restart neonocean-ble.service

RUNTIME must be the current private supervisor runtime containing health.json and liveview-health.json; obtain NEONOCEAN_RUNTIME_DIR from the live BlueZ process environment without dumping unrelated environment values. It changes on complete service restart. Local media-only reset:
    python3 -m deployment.reset_liveview --runtime "$RUNTIME"
Check log LIVEVIEW media reset requested -> pipeline released -> media reset complete. The command only requests reset, not proof of completion.

After continuous moving fish is visible on the phone and counters advance, run (distinct output paths, never overwrite):
    python3 -m deployment.liveview_soak --runtime "$RUNTIME" --output /tmp/neon-smoke.jsonl --source-sha "$(git rev-parse HEAD)" --mode smoke --viewers 1
For 24h / 72h use --mode playback24 / coexist72 and a persistent output directory with adequate free space, unique paths. For two-phone experiments use --viewers 2 and shared override 93 only after stable single peer. Start after both clients playing; stop only after collector exits. CLI exit zero means observed Pi-side continuity criteria only, never iPhone or scientific acceptance. A Ctrl-C/short test cannot pass 24h/72h. Export iOS evidence at end and record source SHA, iOS SHA, OS/firmware, actual decoder, visible motion, recording/screenshots and release mode separately. For resource release, inspect telemetry before first viewer, during one and two, and after last stop; verify no residual encoder, queues and stable RSS/FDs/thread counts. Remove 94 override after tests if no longer needed.

## Status
Source changes implemented with documented limitations. True same-session ICE Restart, independent media process restart, physical multi-client/weak network/old firmware/managed OTA, 24h, 72h, leak checks, Pi/iOS acceptance and signed promotion are NOT closed. Only four exact-source local CLI tests and installer syntax executed in this turn. Full repository tests, Xcode and CI results not verified here. No unattended installation, release, or physical evidence fabricated.
