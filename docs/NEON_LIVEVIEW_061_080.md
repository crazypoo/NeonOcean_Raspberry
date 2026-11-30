# NEON-LIVEVIEW-061–080: formal viewer and media resource protection

## Baseline
Raspberry 1bff262d73d3fe0dbe7b0657a256c2bc58c52ec1; iOS e9c0adef71b1de5676f3314959f35ceb80c882d5. Preserve latest SPS preflight, native WebRTC receive path, single-peer default and opt-in shared encoder. The prior single/dual-viewer continuous playback and device acceptance remain open. This phase does not certify them. No cloud, external ICE, extra pairing, microphone, feeding changes, ecosystem parameter changes or OTA release.

## iOS 061–070
061: Add Live aquarium entry on device dashboard, not a separate tab. Requires active verified LAN and generation, actual media capabilities checked by NOWebRTCSession. Uses same NODeviceSession and existing authenticated signaling.
062: Full-screen UIKit viewer using existing NOWebRTCManager and RTCMTLVideoView. No DEBUG restriction; firmware media capture still must be enabled. Foreground only; stop when leaving view, losing device generation/LAN, or app resigning active. No implicit reconnection on return.
063: Localized connecting/playing/stalled/stopping/failure labels, decoded-frame freshness and stale dimming retained; native error diagnostic text. Previous 041–060 lab entry stays available.
064: User-initiated landscape request via UIWindowScene geometry API, full-frame video constraints, tap to hide/show chrome, preserve controls for VoiceOver. Geometry request may be denied by the host.
065: Aspect-fit native renderer, black letterbox; source aspect unchanged. No crop/stretch of viewing UI.
066: Auto (low with hardware selection/fallback), Low (software), Standard (qualified V4L2). Choose before starting or stop and restart; actual encoder and FPS displayed. Shared group keeps common profile. No seamless midstream reconfiguration.
067: Explicit screenshot from native decoded CVPixelBuffer, orientation applied, JPEG, add-only Photos permission. One retained latest native surface; no screen/UI capture. Non-CVPixelBuffer frame export unsupported; playback is unaffected. Native buffer crop metadata and exact renderer matching require device validation.
068: User-initiated local video-only MP4/H264 AVAssetWriter recording; sample new decoded frames at up to 10 Hz, no duplicate frames, fixed dimensions <=1280 each, monotonic time, max 120 seconds; stop when stream stale, app suspended, view dismissed, dimensions change or writer fails. Photos add-only save after finish and delete temporary file. Hardware decoder surface only, no audio or remote upload. Writer/CI work on MainActor is bounded but performance/permissions/interruptions need real-device verification.
069: Optional ecology overlay uses existing device dashboard snapshot and labels freshness; population and oxygen values are simulated and not guaranteed synchronized to individual video frames. No extra ecology polling, no simulation mutation, overlay not burned into video/photo.
070: English, Simplified Chinese, Traditional Chinese UI and Photos add permission; Dynamic Type status, minimum 44pt controls, accessibility labels; VoiceOver and iPad landscape remain physical checks. Existing explicit Xcode target membership reused.

## Raspberry 071–080
071: Read host aggregate CPU utilization from /proc/stat at most every two seconds, existing safe health telemetry and FPS baseline. Not process-specific CPU profiling.
072: Expose CPU draw/simulation/tick timing and existing readback timing. No independent GPU execution timer or asynchronous GPU readback implemented; do not label CPU timing as GPU.
073: Sample existing memoryBytes, available KiB, memoryLevel, thermal and current throttle flags; existing bounded queues retained. No leak/24-hour test.
074: Serious pressure (thermalLevel/memoryLevel >0, temperature >=80C, current throttle flags or <64 MiB available) pauses media; stale active health fails closed. Historical throttle flags alone do not trigger pause.
075: Existing single-client Auto remote congestion reduction preserved. Additional sustained host pressure reduces x264 target bitrate to <=200 kbps and capture cadence. Hardware bitrate stays at qualified setting. No full adaptive bitrate estimator or hardware live bitrate control.
076: Reduce capture cadence to at most 3fps (low) or 5fps (standard) for sustained pressure; explicit profile switching is stop/restart, not seamless adaptive resolution. Do not modify local display resolution.
077: Monitor fresh simulation dropped-time/debt and idle median FPS; three distinct samples of soft pressure (>=74C, >=90% host CPU, <128MiB memory, >10% FPS loss or sim lag) trigger media-only reduction. Severe pressure stops video. No changes to tick rate, simulation accuracy or ecological logic.
078: Shared encoder uses one resource budget; pressure lowers source cadence for all viewers, not an individual viewer changing the shared profile. Do not invalidate qualification for thermal pause. Shared mode remains opt-in.
079: Require eight distinct cool samples and temperature below 70C (or unavailable temperature with otherwise healthy telemetry) to clear pressure tier. No automatic upscale of an active stream; restart to restore original quality after cooldown.
080: Extend deployment/liveview_perf_sample.py with --compare BASELINE VIEWING for median FPS <=10% loss, dropped simulation seconds per second and steps/sec >=95% of baseline, comparable sample lengths. Scalar performance cannot prove scientific equivalence. Six Python resource-budget tests added; no actual test execution in this chat.

## Acceptance
Update both mains and build iOS. Run Raspberry:
    cd ~/NeonOcean_Raspberry
    git pull --ff-only origin main
    python3 -m unittest discover -s tests -p 'test_liveview*.py'
    python3 -m unittest discover -s tests -p 'test_lan.py'
    systemctl --user restart neonocean-ble.service
    tail -n 0 -F ~/neonocean-liveview.log | grep --line-buffered LIVEVIEW

Keep 90/91/92 overrides; only use 93 shared override after normal single-viewer playback is stable. In iOS device dashboard open Live aquarium. Test Auto/Low/Standard individually, at least 60s moving animals; verify actual encoder, native stats, no stale frame displayed as live. Test landscape/fullscreen, stop/restart quality, Photos allowed/denied, photo, 10–30s video, 120s limit, interruption, device change, old firmware, VoiceOver/iPad, and two viewers if shared enabled.

For performance use the actual Godot runtime directory containing health.json (NEONOCEAN_RUNTIME_DIR from the running process; do not guess path). In same world/settings, collect 60s baseline with no viewer, then 60s viewing:
    python3 -m deployment.liveview_perf_sample --runtime "$RUNTIME" --seconds 60 > /tmp/neon-baseline.json
    python3 -m deployment.liveview_perf_sample --runtime "$RUNTIME" --seconds 60 > /tmp/neon-viewing.json
    python3 -m deployment.liveview_perf_sample --compare /tmp/neon-baseline.json /tmp/neon-viewing.json
Run each profile and shared group separately, repeat for comparable world age/thermal conditions. Confirm no additional dropped sim time or significant throughput loss and existing ecology deterministic/long-duration suites pass. Test resource pressure using synthetic unit tests first, never deliberately overheat hardware. Record actual FPS, CPU, temperature and memory; do not mark 080 accepted without evidence.

Status: source implemented 061–063,065–067,069–071,073–074,077–079; 064/068/070 need real-device UI/recording/accessibility checks; 072/075/076 partial (GPU time, full adaptive bitrate, seamless resolution remain open); 080 tooling implemented, physical co-existence acceptance open. All source changes and tests authored via GitHub; no Xcode compilation, CI result, Python execution or real-device verification claimed.
