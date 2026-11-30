# NEON-LIVEVIEW-041–060: RTP/RTCP, experimental shared encoder and reusable iOS receive layer

## Baseline and scope
Raspberry af67a265c176e678d130f001ea7b2f9aa69e7e56; iOS 64e6c32fd7770e0ff9640dbc482d7a5d8964f06d. Independent V4L2 with explicit H264 Level 3.1 was operator-confirmed earlier; latest software SPS preflight patch has not yet received physical playback acceptance. Do not treat source changes or standalone hardware probe as end-to-end success. No public Internet, STUN/TURN, audio, extra pairing, screen capture of desktop, ecology changes, or OTA publication.

## Raspberry implementation
- 041: existing webrtcbin authenticated LAN signaling, split reusable raw encoder and independent peer pipelines; keep legacy single-client pipeline default.
- 042: H264 RTP payload per offered SDP, packetization-mode 1, parser and payloader repeat configuration, negotiated SPS and actual profile/level checks. New shared peer branch carries Annex-B complete AUs.
- 043: bounded native get-stats sampling, one outstanding promise per peer; report available outbound and remote-inbound RTCP numeric counters only, no SDP/addresses or unsupported invented metrics.
- 044: negotiate offered NACK/PLI/FIR only when experimental feedback or shared mode enabled. Delegate retransmission to native webrtcbin/rtpbin. Observe upstream GstForceKeyUnit and route shared request to the source encoder at most once per second, periodic IDR remains fallback. Actual PLI/NACK/retransmission and keyframe behavior need runtime tests.
- 045: three distinct receiver reports indicating fraction-lost >=8% or RTT >=350ms trigger a congestion hint. iOS Auto in single-viewer mode requests one bounded load reduction using existing quality command. No fabricated bandwidth estimate, no automatic shared quality change, no claim of full GCC/TWCC controller.
- 046: optional shared media router on the existing authorized LAN service. Max two independent viewer sessions, globally fenced replay IDs, each bound to its own identity/token/address, exclusive SMPTE path, old single-peer default unchanged.
- 047: one raw capture lease, one source encoder pipeline, one appsink, per-viewer encoded appsrc and RTP/WebRTC pipeline. Both viewers use the same selected configuration. Reuse validated SPS evidence and hardware qualification; no second encoder per viewer. No automatic resolution/profile switch while a group is active.
- 048: at most four pending AUs per viewer, AU size cap 1 MiB, single pending appsrc buffer, bounded queue recovery at complete IDR+SPS+PPS; other viewer unaffected by queue overflow. On-demand join waits for IDR. Source capture/encoder watchdog and per-viewer media watchdog remain active.
- 049: peer retirement and group encoder retirement off owner; revoke capture lease when last subscriber leaves. If source fails, terminate affected group, invalidate hardware qualification for shared encoder failures, keep teardown fence until pipeline releases. No unsafe extra pipeline during teardown; restart by new authorized session after release. Full driver/process recovery and uninterrupted handover are not implemented.
- 050: nine Python regression cases in tests/test_liveview_shared.py covering fanout, oversized AU recovery, capacity, shared reservation, pipeline split, feature-gated router, offered RTCP feedback, congestion and safe stats. Actual two-phone transmission and performance remain pending.

## iOS implementation
- 051: NOWebRTCManager owns foreground task, observer, state, stop and cancellation; wired into existing DEBUG diagnostics.
- 052: NOWebRTCSession refactors existing receive-only session, preserves generation-scoped authorization, per-attempt UUID, route fence, cleanup and bounded single-mode Auto fallback. Source compatibility alias NOLiveTestPeer retained.
- 053: NOWebRTCSignalingAdapter reuses generation-bound NODeviceSession.liveSignal/liveCapabilities and existing TLS-pinned transaction lane. Strict request envelope/body bound; no new connection or protocol security bypass. Shared optional capabilities decode on old firmware.
- 054: reuse native RTCVideoTrack and recvOnly transceiver; one renderer and one value-only counter, detach before closing.
- 055: retain pinned native RTCDefaultVideoDecoderFactory and WebRTC native decode; report SDK decoderImplementation/powerEfficientDecoder only when available. Actual VideoToolbox hardware decode cannot be certified from factory selection.
- 056: RTCMTLVideoView aspect fit, black letterbox, existing stale display dimming, no NALU decoder.
- 057: decoded renderer size tracking and flexible 16:9 diagnostics container; native renderer adapts to incoming size; live server profile switching is not enabled. 
- 058: structured native inbound RTP stats, packet/frame/byte counts, loss, drops, jitter, NACK/PLI, decoder and DTLS where reported, plus Pi feedback and shared queue stats.
- 059: MainActor ownership, lock-protected SDK callbacks, independent counter per attempt, task cancellation on stop/owner teardown; no raw SDK objects exported via callback values. Xcode Swift 6 compile and lifecycle verification outstanding.
- 060: iPhone/iPad physical acceptance outstanding. Keep production entry and broader UI work in 061–070, do not add a new tab or advertise feature availability before acceptance. Types remain in existing explicit target file to avoid unverified project membership edits.

## Validation and enablement
Source and regression tests were committed; no local Python suite, GStreamer runtime, CI completion or Xcode compilation was executed in this session. Do not mark 043–050 / 055 / 057 / 059–060 physical acceptance as passed.

First update the Pi source and run:
    cd ~/NeonOcean_Raspberry
    git pull --ff-only origin main
    python3 -m unittest discover -s tests -p 'test_liveview*.py'
    python3 -m unittest discover -s tests -p 'test_lan.py'
    systemctl --user restart neonocean-ble.service
    tail -n 0 -F ~/neonocean-liveview.log | grep --line-buffered LIVEVIEW

Update iOS main, build DEBUG; marker LiveView 041–060 · DEBUG. Verify existing SMPTE and Software(low) moving fish for >=60s, then standalone V4L2 low/standard probe and actual V4L2 standard. Check advancing capture/encoder/RTP/decoded counters, real native decoder reports, no stalls, correct stop/release.

ONLY after the single-peer path is stable, enable the experimental shared path:
    mkdir -p ~/.config/systemd/user/neonocean-ble.service.d
    cat > ~/.config/systemd/user/neonocean-ble.service.d/93-liveview-shared.conf <<'EOF'
    [Service]
    Environment=NEONOCEAN_LIVE_SHARED=1
    EOF
    systemctl --user daemon-reload
    systemctl --user restart neonocean-ble.service

Both phones must already be authorized on the same Pi and LAN. First phone Software(low), wait until actually receiving, second phone same mode or Auto joins group. Verify two viewers, one shared encoder started, distinct peer RTP/decoded counters. Stop second, first continues; reconnect second, then stop first, second continues. Last stop must produce shared encoder released. Repeat with V4L2 standard after qualified probe. Third viewer or incompatible explicit profile is rejected; SMPTE is exclusive. Test slow peer queue overflow and IDR recovery, actual RTCP NACK/PLI, weak network, source fault and auth revocation. Compare local median FPS and thermals against same-world baseline; target <=10% local FPS loss and no sim accuracy loss. For feedback-only single-viewer tests set NEONOCEAN_LIVE_FEEDBACK=1 explicitly; shared mode already opts into offered feedback. To revert shared mode, delete only 93-liveview-shared.conf, reload and restart. Existing source overrides 90/91/92 stay unchanged.

Status: 041/042/046/047/048/051–054/056/058/059 source implementation; 043/044/045/049/055/057 partial capability or acceptance; 050/060 remain physical closure gates. Experimental shared mode stays off by default.