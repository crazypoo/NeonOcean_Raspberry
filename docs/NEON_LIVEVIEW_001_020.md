# NEON-LIVEVIEW-001–020 — V2.0 continuation

## Source implementation (not hardware acceptance)
Raspberry baseline ef7861fc7792e11aac2d90b2f3a94265a939dfa6; iOS baseline 95f3e2e5b22dbf20d439d7e69e2c10170613ddba.
Existing LAN pinned TLS, BLE-issued 0081/0085 ticket, Avahi and NODeviceSession/NOTransactionLane are reused. No change to ecology, save files, feeding, OTA or world simulation. No external ICE servers. This milestone is a lab test pattern, not aquarium capture.

003: godot/render/ocean_view.gd runs _process, uses the existing simulation snapshot and queue_redraw, with _draw producing the visual scene. Current native motion module is not a capture module. Keep simulation and render cadence unchanged; future capture after rendering, on demand, with bounded queue and performance measurements. No second engine or persistent frame readback in this milestone.

005/011/013–019: /v1/live uses the current authenticated HTTPS lane and revision=0 JSON replies. Commands (version=1):
- capabilities: no other fields. supported=false by default. testSource=true, hardwareEncoding=false. Supported only when test mode is explicitly enabled and all required test plugins are found.
- offer: sessionId canonical UUID and SDP string, one recvonly video m-line, H264 packetization-mode 1, SHA-256 DTLS fingerprint; no embedded ICE. Returns negotiating. Answer is collected with poll.
- ice: sessionId, sequence 1…64, candidate string or null to mark end; strictly consecutive, no automatic replay. Remote candidate must be a private IPv4 UDP host candidate matching authenticated TLS peer IP. Server emits only matching TLS local address candidates.
- poll: sessionId, returns state, answer or null, cumulative bounded candidates; refreshes short lease.
- stop: sessionId, closes peer.
All non-capability commands are bound to ticket, identity, session UUID and socket addresses. One lab peer, 15s lease, 64 replay tombstones for 600s, 500ms authorization recheck, close on expired/revoked ticket, missing bond, OTA installing, bus failure, process exit. SDP is exchanged over pinned TLS; WebRTC validates DTLS fingerprints and handles SRTP. No independent authentication mechanism. ICE end marker is recorded on server; actual libnice completion behavior remains to be tested. Private-address filtering is not proof that the underlying media socket cannot use VPN/other routes; production must verify/enforce socket binding, candidate pair and cellular exclusion. mDNS/IPv6 candidates intentionally rejected by this initial test, and may prevent connection on some devices.

008–010: iOS project references stasel/WebRTC M154 revision 0c0ad84dac6c1941c16a414dfcfba94691866e4c (tag 154.0.0). Manifest declares iOS 10+, binary deployment target, checksum/download, link and build need actual Xcode resolution. Existing genuine Package.resolved is preserved until Xcode regenerates it. iOS deployment target remains 17.0, Swift 6, UIKit. NOLiveTestPeer owns SDK objects on MainActor, callback bridges export locked value state; RTCMTLVideoView and frame counter receive video track. NWPathMonitor gates Wi-Fi/wired path, no STUN/TURN, no audio/remote features. DEBUG-only diagnostics button and view. Dismissal, scene inactive/background cancel test; server expires if stop cannot be delivered. SDK callback isolation and cancellation timing need actual compile/device validation.

Raspberry test backend services/liveview.py: GStreamer videotestsrc SMPTE 320x180 10fps -> x264enc software low-latency -> H264 parse/RTP -> webrtcbin. The software encoder is deliberate for initial validation and is NOT the intended hardware encoder. This test mode is disabled by default. Do not enable on a production device or release OTA before acceptance. No camera, microphone, capture or ecological state access.

## How to validate
1. On the Pi inspect: python3 deployment/probe_liveview.py. The test specifically needs GI Gst/GstSdp/GstWebRTC, x264enc, videotestsrc, h264parse, rtph264pay, webrtcbin, nicesrc and dtlssrtpenc. Package names vary with OS. Enable NEONOCEAN_LIVE_TEST=1 only in the BLE service environment, restart test service, check logs. Disable after testing.
2. Raspberry: python3 -m unittest discover -s tests -p 'test_liveview_wire.py'; also run test_lan.py and existing binding/transport regressions.
3. Mac: xcodebuild -project NeonOcean_iOS.xcodeproj -scheme NeonOcean_iOS -resolvePackageDependencies; bash Scripts/validate_preflight.sh with actual simulator test destination. Review/commit genuine lock changes.
4. Install DEBUG on physical iPhone. Pair as existing owner, confirm LAN active. Open Settings > Diagnostics, tap Start / stop H.264 test. Record visibly rendered SMPTE pattern and decoded frame count >0, both commits and timestamps. Disconnect WAN (keep router operating), repeat. Try lock/background, dismissal, ticket expiry and revoked bond; confirm media peer removed without affecting BLE feeding/business traffic. Check no external ICE service and actual selected candidate pair. Do not use a green ICE state alone as first-frame evidence.

## Remaining acceptance
| ID | Status |
|---|---|
| 003 | Targeted render/source audit; capture backend work belongs to 021–030 |
| 005 | Strict wire and signaling source authored; interoperable SDP/ICE tests pending |
| 008 | SDK pinned and target registered; actual resolve/build pending |
| 009 | MainActor receiver and locked delegate adapters authored; Swift 6 compile pending |
| 010 | Real test pattern pipeline and iOS receiver authored; decoded first frame NOT observed |
| 011 | Existing authenticated LAN endpoint extended; regression execution pending |
| 013 | Ticket/identity/session/peer address binding authored; unauthorized/revoked integration tests pending |
| 014 | SDP offer/answer authored; runtime negotiation pending |
| 015 | Bounded trickle ICE authored; end-of-candidates behavior and actual gathering pending |
| 016 | Host IPv4 only and empty ICE servers; actual media socket route/cellular enforcement pending |
| 017 | Pinned TLS exchange of DTLS fingerprint and standard WebRTC DTLS-SRTP; actual handshake/fingerprint validation pending |
| 018 | Bounded lifecycle and cancellation authored; actual race/resource release pending |
| 019 | Existing device session generation and foreground cancellation reused; BLE coexistence acceptance pending |
| 020 | No-internet real Pi/iPhone acceptance NOT executed |

Tests are authored; no claim of CI execution, successful build, playback or physical acceptance. No OTA published.
