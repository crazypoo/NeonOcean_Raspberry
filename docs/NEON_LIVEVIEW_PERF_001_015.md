# NEON-LIVEVIEW-PERF-001–015 — frozen phone video, encoder health and capture isolation

## Actual evidence
Operator reported that tapping Aquarium / Auto (low) or Aquarium / V4L2 (standard) freezes the iPhone aquarium image. The earlier SMPTE test had produced color bars on the phone. No evidence yet of the current Software(low) result, exact failing stage, V4L2 probe output, or local Godot timing under viewing. This patch addresses concrete code risks, not an asserted hardware diagnosis.

## Changes
- 001: Separate pipeline health from an installed encoder factory; record source/encoder, capture sequence, pushed/dropped frames, encoded access-unit buffers, RTP payloader buffers and per-stage ages. Payloader count is not network delivery; iOS native inbound RTP and renderer counts are separate.
- 002: Replace the old dependency on actual encoded output before answering SDP. Set send-only transceiver codec preferences using selected H264 PT and packetization mode, apply offer/create answer, then start live capture. Check actual H264 parser profile/level before forwarding encoded data. Test-pattern path retained. Actual GStreamer interoperability still requires physical testing.
- 003: Remove conflicting hard-coded V4L2 baseline profile enum; let constrained-baseline downstream caps select profile. Keep bitrate/GOP/repeat-sequence-header controls; driver acceptance remains unknown.
- 004: On-demand finite V4L2 qualification per low/standard profile. Real moving source at target cadence, require SPS/PPS, multiple IDR and VCL NAL units and constrained-baseline SPS. 20s subprocess timeout, no verbose output accumulation. A probe does not prove actual WebRTC transmission or count exact decoded frames.
- 005: One background qualification at a time, 300s success cache and 60s failed cache, invalidated after runtime hardware failure. Only authenticated LAN media requests can start the probe; no periodic idle probe. Explicit hardware requires a qualified profile; unqualified Auto uses bounded software. Capability fields describe probe/admission state.
- 006: One CPU capture worker in flight. Owner performs Godot public ViewportTexture.get_image() only (still synchronous); CPU RGB conversion, resize/letterbox and atomic latest-slot publication are off the render thread. Optional native path is still a synchronous experimental choice. No raw GLES from worker.
- 007: Adaptive capture backoff for >20ms readback; drop >100ms readback samples, reject CPU jobs older than 500ms and wrong/expired lease, maintain generation and bounded queue. Existing thermal/memory/pairing gate remains. These are initial thresholds, not measured optimum.
- 008: Python feeder thread reads latest RGB slot and pushes appsrc outside GLib owner. GLib alone renews lease; the feeder cannot recreate revoked lease. Monotonic pipeline timestamps where clock available and frame duration; bounded appsrc/queue with nonblocking push and skip when full.
- 009: Separate producer/encoder/RTP output watchdog: capture >8s; captured >=3 but encoder no output >5s; connected, encoded >=3 but payloader no output >5s. SDP answer watchdog >12s. Bounded diagnostic logs (state changes/2s). Preserve authorized terminal error reason.
- 010: Capture stop event and lease deletion before pipeline retirement; NULL transition/worker join off GLib. No new encoder while retiring; if a driver hangs indefinitely, explicit busy fence instead of unsafe parallel encoder. This is not hard process/driver recovery; service restart may still be needed.
- 011: iOS probe and per-session renderer freshness; stale indication after 3s, fail after 5s without new renderer callback after first frame, first-frame timeout 20s. Dim old image when stale/stopped/new session. Fresh callbacks do not prove fish motion/content change; operator must verify.
- 012: Auto mode retries Software(low) once on qualified hardware-specific startup/encoder/RTP/freeze failures; fresh UUID and peer after server release. No retry on authorization, Wi-Fi or known capture failure. Explicit V4L2 reports failure instead of silently changing hardware mode. No unbounded retries or unsafe retry during retirement.
- 013: Cancellation-independent stop attempt on main actor, new counters per peer, retain original safe failure, no previous-session callback reuse. Old server capability compatibility: Auto uses software if no qualification contract, explicit V4L2 requires new server.
- 014: Python regression tests for qualification and NAL evidence, progress fault stages, revoked lease, private probe wire and admission fence, H264 controls and bounded queues. Godot headless CPU worker publication / stale generation/age test added to existing Godot regression workflow.
- 015: Actual continuous aquarium playback, hardware/soft comparison, fault injection and local simulation/FPS/thermal regression still pending. Do not mark physical closure based on source.

## Validation executed in this chat
Three host Python tests against the exact committed services/liveview_health.py (Git blob cb6dcaf571104a2e6131cf29b76d09de1b9b5d) passed: Annex-B multiple VCL/IDR/profile acceptance; separate capture/encoder/RTP watchdog; concurrent qualification/cache/invalidation. This was a targeted host harness with synthetic inputs, not the complete repo unit suite. Python full suite, Godot headless/GL, Pi V4L2, Xcode compile, physical decoder stability and performance not executed in this session.

## Pi and iOS acceptance procedure
Use existing source-mode overrides 90-liveview-test.conf, 91-liveview-debug.conf and 92-liveview-capture.conf. Back up world as normal before code updates, do not change OTA pointer.
    cd ~/NeonOcean_Raspberry
    git pull --ff-only origin main
    python3 -m unittest discover -s tests -p 'test_liveview*.py'
    python3 -m unittest discover -s tests -p 'test_lan.py'
    godot --headless --path godot --script res://tests/liveview_capture_test.gd
    systemctl --user restart neonocean-ble.service
    tail -n 80 -f ~/neonocean-liveview.log | grep --line-buffered LIVEVIEW
Rebuild iOS main DEBUG. Top of Hardware Diagnostics reads LiveView PERF-001–015 · DEBUG. Test original H264 bars, stop; then Software(low), Auto(low), explicit V4L2(standard). Stop and wait for LIVEVIEW pipeline released between attempts. First Auto/explicit hardware qualification can take several seconds; worst subprocess timeout 20s. Auto may report software low, which does not count as hardware verification. Confirm visible moving fish and increasing capture sequence, encoded buffers, RTP buffers, native inbound packets and decoded frames for at least 60s for each mode, with stable ICE/DTLS. Capture and encoder output should not stop advancing while phone shows a stale image. Test user stop, background/foreground, pairing UI, thermal/resource pressure, weak Wi-Fi, hardware probe failure and runtime failure (Auto one bounded fallback, explicit failure). No stale frame labelled live.

If forced hardware fails, after stopping viewing run:
    python3 -m deployment.probe_liveview_encoder --encoder v4l2 --profile low
    python3 -m deployment.probe_liveview_encoder --encoder v4l2 --profile standard
Read encoded, hardwareEncodingVerified, vclUnits, idrUnits, profileLevelId, reason. These are finite local encoder probes only. If driver retirement never clears, stop viewers and restart source service; do not repeatedly open another hardware encoder. Do not share raw GST_DEBUG traces or credentials. Compare idle/during playback via deployment.liveview_perf_sample; require no change to simulation accuracy and target <=10% local median FPS loss. GPU asynchronous readback/EGL-DMA-BUF, full media process isolation, and hardware driver performance remain open. No OTA or ecological model changes.
