# NEON-LIVEVIEW-DEBUG-001–012 — first-frame interoperability

## Observed physical evidence (user report, 2026-11-30)
Pi test backend capabilities supported=true; standalone x264enc/H264 parse reached EOS. iPhone reported decoded frames 0. Clicking test produced no new GStreamer log. This does not establish the exact failed step or prove HTTP reached Pi.

## Source changes on main
- 001/002: /v1/live records HTTP receipt, validation, operation completion, and fixed phase/code/status errors. No request body, bearer, SDP, candidate address or ICE credential in application diagnostics. Raw GStreamer GST_DEBUG may contain sensitive fields; do not share raw traces without redaction.
- 003: SDP accepts equivalent case for H264 and fingerprint, identical repeated fingerprint/setup, IPv6 unspecified placeholders and compact RTCP placeholder; still requires one receive-only DTLS video, RTCP mux, SHA256 and H264 constrained baseline packetization-mode 1. No embedded ICE or public address.
- 004/005: accept UUID.local mDNS host candidates, resolve via Avahi IPv4 with 2s timeout in HTTP worker, only after internal authenticated session check. Resolved address must match TLS peer; reauthorize before adding. Client skips address mismatch/unresolved candidate without consuming sequence. No substitution of an unverified hostname or public candidates. Actual IPv6 media is still unsupported; IPv6 SDP placeholders only. Need actual iPhone mDNS interoperability test; resolution may fail on isolated networks.
- 006/007/008: Pi logs pipeline creation, SDP promises, ICE counts and state, DTLS transport state where exposed, GStreamer error domain/code, close reason. No simulated handshake success. Media uses passive authorization rather than acquiring existing business control lease.
- 009/010: iOS preserves structured HTTP error and phase, shows stage, accepted/skipped local ICE, remote ICE count, Pi transport state and decoded renderer count, updates in DEBUG diagnostics. Wi-Fi-specific path monitor avoids using default internet route as prerequisite. No SDK media socket interface guarantee.
- 011: iOS reads native WebRTC inbound video statistics and DTLS transport stats; async callback does not block signaling heartbeat; renderer frame count separate from SDK framesDecoded. Missing stats are not evidence of successful video.
- 012: regression fixtures authored for compatible SDP, mDNS identity match, rejection and redacted actual TLS error. Physical first frame, offline playback, actual DTLS/ICE, Xcode compilation and Pi GStreamer integration NOT verified by this session.

## Validation
Pi in trusted source checkout:
    git pull --ff-only origin main
    python3 -m unittest discover -s tests -p 'test_liveview_wire.py'
    python3 -m unittest discover -s tests -p 'test_lan.py'
    command -v avahi-resolve-host-name
    systemctl --user restart neonocean-ble.service

Use existing 90-liveview-test.conf and 91-liveview-debug.conf (if installed) and tail ~/neonocean-liveview.log. Rebuild latest iOS main in DEBUG, reconnect existing verified LAN, start H.264 test. Capture both stage/error and LIVEVIEW log lines. Success requires visible test pattern, renderer decoded frames >0 and increasing native inbound RTP/decoded frames, stable ICE/DTLS, and then repeat with WAN disconnected while LAN stays up. Verify lock/dismissal/lease expiry/feeding coexistence. Remove debug logging and disable test source when finished. No OTA release or ecology mutation. Neither WebRTC dependency build nor physical acceptance is claimed by source commits.

## Physical first-frame update (2026-12-01)
Operator reports iPhone displays SMPTE color bars and Pi receives LIVEVIEW HTTP requests. This is actual test-source visual first-frame evidence for 010/DEBUG-012. Offline, selected candidate, performance, long-duration and real aquarium capture still require separate evidence. See NEON_LIVEVIEW_021_040.md.
