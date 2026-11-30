# NEON-LIVEVIEW-021–040 — aquarium capture and encoder implementation

## Evidence inherited from the previous stage
On 2026-12-01 the operator reported that the iPhone actually displayed the Raspberry SMPTE color bars, and the Pi logged LIVEVIEW HTTP request received. This establishes the physical test-source first frame (010 / DEBUG-012). It is not a measurement of hardware encoding, selected candidate, offline operation, continuous playback or real aquarium capture. Preserve the test pattern as a separate regression entry.

## Architecture and safeguards
The existing GLB compatibility renderer runs once. When enabled and requested by a currently authorized LAN media peer, a new post-draw capture bridge samples its existing viewport. No additional simulation, scene reconstruction, framebuffer resizing or VNC/X11 desktop capture. The output is RGB8 letterboxed to the negotiated fixed dimensions. Capture is disabled in headless mode, before initialization, while pairing/passkey/reset UI is visible, or under existing thermal/memory pressure. No capture without a two-second renewable lease in the supervisor's private runtime directory; no capture after stop or expiry. The frame file is never a public HTTP resource.

One atomic latest-frame slot plus a transient temp file (56-byte header + at most 691200 bytes). Session UUID, monotonically increasing sequence, dimensions and measured readback cost are validated. The receiver rejects wrong-session, duplicate, malformed and >750 ms old frames. Missing frames for 8s close the peer. Appsrc and a pre-encoder queue each retain at most one raw frame; stale raw frames may be dropped, not encoded interframes. No persistence fsync in ephemeral capture IPC. Shutdown releases the lease, source timer, pipeline and encoder. A racing last frame may remain only in private runtime; its session fence rejects reuse. Runtime is removed by the supervisor.

The optional NeonLiveCaptureKernel GDExtension is a separate library with its own build target; the existing motion kernel and its ABI are untouched. It uses the public Viewport/Texture/Image APIs for synchronous readback/resize, not a GPU async or zero-copy implementation. It is disabled unless NEONOCEAN_LIVE_NATIVE=1. Default path is GDScript with the same native Godot Image APIs. Native source is authored, not compiled here. Do not assume a native wrapper removes the actual GPU readback stall.

### GPU feasibility (024–025)
Godot 4.3 GL Compatibility on Pi uses GLES/V3D. frame_post_draw is a completion point, not proof of asynchronous readback. The public get_image() path returns a CPU copy. A PBO/fence implementation needs proof of the correct current GLES context, safe ownership/lifetime of the viewport texture and support for asynchronous mapping. An EGL/DMA-BUF path needs matching GPU/encoder buffer format, modifiers, sync fences, buffer ownership, and an exposed import path on the Pi driver. Do not call raw GL from the BLE/GLib process or claim access to the Godot context. No PBO, EGL export/import or zero-copy is enabled. Benchmark the synchronous path first; only develop the lower-copy implementation if supported and necessary.

## Media source and encoder contract
Existing V1 signaling, pinning, authorization, SDP/ICE and test offer remain backwards-compatible. Aquarium offer adds source=aquarium, encoder=auto|software|v4l2, profile=low|standard. Separate operator opt-in NEONOCEAN_LIVE_CAPTURE=1 (plus existing NEONOCEAN_LIVE_TEST=1). Capabilities aquariumSource and v4l2Available describe configured bridge and encoder factory availability, not successful capture or hardware proof. Software always restricted to low profile. Auto chooses available V4L2 factory, falls back on pipeline parse failure; later device/bus/caps errors end the session explicitly, and operator can start Software with a fresh UUID. No silent switching during negotiated session, no replay of mutations.

| Profile | Raw output | Capture cadence | Target bitrate | Encoding |
|---|---|---|---|---|
| SMPTE regression | 320x180 | 10fps | 300kbps | existing software path |
| low | 320x180 | 5fps, reducible to 3 | 300kbps, software reducible to 200 | software or V4L2 |
| standard | 640x360 | 10fps, reducible to 5 | 700kbps | V4L2 only; software clamped to low |

Actual frame rate may be lower. Capture cost >20ms backs off capture schedule. Appsrc stamps buffers with pipeline time. GStreamer converts RGB to I420 and uses v4l2h264enc with repeat sequence header, one-second initial GOP target, bitrate control; x264 uses zero latency, no B frames, bounded bitrate. Actual hardware control behavior must be measured. H264 parser/payloader caps are checked before answering SDP: constrained baseline profile and actual level within offered level. RTP payloader inserts SPS/PPS with IDR (config-interval=-1); finite encoder probe checks actual Annex-B SPS/PPS/IDR. Actual PLI/keyframe behavior and hardware output latency remain unverified. Do not label hardware factory presence as actual acceleration. During a session quality can reduce capture cadence, and software bitrate only; V4L2 bitrate change requires restart. No automatic congestion-control loop yet (phase 045/075). No upscaling software fallback, no change to simulation precision.

iOS DEBUG diagnostics keeps Start / stop H.264 test; adds Aquarium / Auto (low), Aquarium / V4L2 (standard), Aquarium / Software (low), Reduce capture load. Reports source, chosen encoder, output dimensions, requested capture cadence/bitrate, pushed frame count, missed slot sequences, CPU readback microseconds, last slot age (not end-to-end latency), actual encoder output buffer count, WebRTC RTP/decoded frames. Source capabilities decoded optionally for old firmware. This is not the final viewer UI.

## How to test on the Pi
Use existing source-mode systemd override, do not overwrite OTA current. With no viewer, pull latest main and run:
    python3 -m unittest discover -s tests -p 'test_liveview*.py'
    python3 -m unittest discover -s tests -p 'test_lan.py'
    python3 -m deployment.probe_liveview_encoder --encoder v4l2 --profile low
    python3 -m deployment.probe_liveview_encoder --encoder v4l2 --profile standard
    python3 -m deployment.probe_liveview_encoder --encoder software --profile low
Probe has finite timeout, actual output bytes and NAL types. Hardware verification=true only if V4L2 pipeline emits SPS/PPS/IDR. Keep existing 90-liveview-test.conf and 91-liveview-debug.conf. Add [Service] Environment=NEONOCEAN_LIVE_CAPTURE=1 to separate 92-liveview-capture.conf, reload and restart. Optional native build: bash deployment/build_liveview_native.sh (uses existing pinned godot-cpp; only enable NEONOCEAN_LIVE_NATIVE=1 after successful build and regression). Do not require native build for first aquarium frame. In Debug iOS latest main, first reverify test, stop, start Aquarium / Software (low), then Auto and V4L2 if probe passed. Record actual displayed aquarium motion (not static color bars), counters, selected encoder, and no stale frames. Verify pairing/reset, background, world switching, resource-pressure and lease expiry. Stop test before removing override.

For performance, find the active Godot process NEONOCEAN_RUNTIME_DIR (read only that variable), run python3 -m deployment.liveview_perf_sample --runtime <active-runtime> --seconds 60 before viewing and again during viewing on identical world/settings. Compare median FPS, p95 simulation frame cost, temperature, droppedSimSeconds delta, completedSimSteps delta. Target <=10% local FPS loss without loss of simulation accuracy; no assertion until measurements. Record first-frame and end-to-end latency separately. No idle encoder or readback when no viewer. Do not enable under resource pressure just to force a test.

## Task ledger
| ID | Source implementation and remaining gates |
|---|---|
| 021 | Existing viewport prototype authored; real visual check pending |
| 022 | Versioned raw frame interface authored |
| 023 | Optional native GDExtension capture source/build/adapter authored; build and Pi test pending |
| 024 | GLES async readback feasibility documented; PBO/fence PoC not built or measured |
| 025 | EGL/DMA-BUF prerequisites evaluated; import/export and zero-copy not validated |
| 026 | Output resolution separate from local renderer; physical aspect check pending |
| 027 | Independent bounded cadence/backoff authored |
| 028 | Latest slot, session/age fence, bounded queues authored; tests pending execution |
| 029 | Renewable capture lease/stop and pressure fences authored; release regression pending |
| 030 | Engine health sampler authored; actual Pi FPS/readback/temperature acceptance pending |
| 031 | Factory and actual finite encode probe authored; V4L2 on Pi not verified |
| 032 | appsrc bounded media pipeline authored; real data flow pending |
| 033 | V4L2 H264 pipeline authored; physical encoder probe/first frame pending |
| 034 | RGB/I420 conversion and bounded copy path authored; low-copy optimisation/measurements pending |
| 035 | Actual parser profile/level gating authored; device interoperability pending |
| 036 | SPS/PPS/IDR configuration and actual NAL probe authored; runtime PLI/IDR recovery pending |
| 037 | Low-delay encoder/GOP settings authored; hardware driver behavior and latency pending |
| 038 | Bounded manual capture cadence and software bitrate changes; hardware dynamic bitrate and congestion integration pending |
| 039 | Software low profile and initial parse fallback; runtime hardware failure requires fresh software offer; fault regression pending |
| 040 | Physical hardware encode, performance and iPhone aquarium first frame NOT executed |

No OTA release, no world schema, ecology, feeding, renderer resolution or simulation cadence changes. Source commits do not establish compilation, CI pass, GDExtension build, actual GPU async or Pi hardware acceptance.
