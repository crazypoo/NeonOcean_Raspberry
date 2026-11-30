# NEON-LIVEVIEW-001–020 implementation status (V2.0)
Scope: LAN only, H.264/WebRTC, no external STUN/TURN or new discovery, iOS 17+, Swift 6. No ecological changes.

## Audited baseline
- Raspberry main 9505462ea78a6ad2b1ba56d258a1bbbce64c0dcc: services/lan.py already serves pinned TLS, 0081/0085 tickets, Avahi discovery, /v1/events WSS, bounded HTTP workers. services/bluez_server.py dispatches on GLib owner, validates binding and ticket. Existing native motion extension is not a frame capture extension.
- iOS main e48513656688a16d5016e079e136b96a0be98f5b: NODeviceSession owns generation, BLE/LAN and lifecycle; NOTransactionLane owns NOLANClient pinned TLS, ticket expiry, queue, and no cellular HTTP. Existing project deployment target is 17.0. No independent device connection should be created.
- Detached LAN tickets expire; capability requests reuse the existing business lease. Actual long-lived media must revalidate authorization and terminate on revocation, expiry, background or device switch.

## Implemented wire slice
POST /v1/live, authenticated with the existing BLE-issued bearer and TLS pin. Exact JSON {"op":"capabilities","version":1}. Reply {revision:0,data:{protocolVersion:1,supported:false,transport:"webrtc",scope:"lan",codecs:["h264"],audioSupported:false,remoteAccess:false,reason:"media_backend_unavailable"}}. The codec describes the intended protocol; supported=false is authoritative. All other live operations rejected. Old firmware returns 404; caller must keep playback disabled and must not invalidate the existing business connection or fall back to BLE. iOS exposes generation-fenced liveCapabilities through the existing lane; no UI yet.
Dependency inventory: python3 deployment/probe_liveview.py (Pi). Plugin presence is not proof of hardware encoding. Tests authored; execution not verified in this session.

## Proposed subsequent signaling (not implemented)
Use the existing authenticated LAN endpoint, no independent discovery. Client creates receive-only video offer (H.264, packetization-mode=1), server returns answer; exchange bounded trickle ICE via authenticated POST/poll with session UUID and monotonic sequence, explicit end-of-candidates and expiry; reject unknown sessions and cross-identity access. Only LAN host candidates, no external ICE service, enforce reachable local addresses and no cellular route for media itself. Authenticate SDP fingerprints via existing pinned TLS; never strip fingerprint verification. No audio or DataChannel business mutations. Enforce bounded peers and queues, no replay of mutations; close peers on auth loss and clean up test source. A successful ICE connection is not decoded-frame proof.

## Task status (source implementation vs acceptance)
| ID | Status |
|---|---|
| 001 | Targeted BLE/LAN source audit complete; runtime regression pending |
| 002 | Targeted identity/ticket audit complete; revocation acceptance pending |
| 003 | Native extension structure identified; full render/capture audit pending |
| 004 | Media boundary documented; backend pending |
| 005 | Capability wire implemented; SDP/ICE signaling only proposed |
| 006 | V1 capability negotiation implemented; tests authored |
| 007 | Dependency probe implemented; Pi execution pending |
| 008 | iOS 17 confirmed; WebRTC XCFramework not integrated |
| 009 | Existing MainActor lane reused; WebRTC isolation not implemented |
| 010 | Test video first frame not achieved |
| 011 | Authenticated LAN endpoint implemented for capability only |
| 012 | Typed capability discovery implemented; runtime test pending |
| 013 | Existing authentication reused for capabilities; media session auth pending |
| 014 | SDP exchange pending |
| 015 | Trickle ICE pending |
| 016 | LAN-only media ICE enforcement pending |
| 017 | TLS pin reused; DTLS-SRTP identity binding pending |
| 018 | Generation fence for capability only; PeerConnection lifecycle pending |
| 019 | Capability uses LAN only; actual media/BLE coordination pending |
| 020 | Physical offline LAN playback acceptance pending |

Do not claim 001–020 fully closed or publish OTA from this slice. Next gate: install/pin WebRTC SDK, implement authenticated test-source peer and negotiate H.264, confirm actual first decoded frame on iOS and Pi with WAN disabled. Run existing transport regressions and test malformed/unauthorized/revoked signaling. No new ecology mutations.
