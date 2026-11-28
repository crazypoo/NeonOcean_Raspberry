# Phase 02 compact BLE feeding protocol (draft v1)

Pi peripheral, phone central. Service UUID 8d7e0001-6b5a-4c99-a110-4e454f4e0001. Replace 0001 in the first 8 hex digits with 0002 (Control write with response), 0003 (Stream write without response), 0004 (Status read/notify), 0005 (Info read). Info bytes [1, 1] = protocol v1, feeding capability bit 0. All frames fit default 20-byte ATT value capacity; no native alignment, little endian.

| Frame | Layout | Bytes |
|---|---|---:|
| BEGIN | u8 version=1, u8 op=1, u32 sessionId nonzero, u8 food | 7 |
| STREAM | u8 version=1, u8 op=2, u32 sessionId, u16 sequence, u16 cumulativeCount, u16 dropX, u8 tilt, u8 shake | 14 |
| END | same as STREAM, op=3, control characteristic | 14 |
| ACK | u8 version=1, u8 op=128, u32 sessionId, u8 status, u16 lastAcceptedSequence, u16 observedCount, u16 acceptedCount | 13 |

Food IDs: 0 flake, 1 meat, 2 krill, 3 shrimp, 4 plankton. dropX 0..1000 (logical x fraction); tilt 0..180 degrees; shake 0..100. Tilt and shake are telemetry only; actual spawned count is based on cumulative particles leaving phone box, not on angle alone. No position tracking claim.

ACK codes: 0 OK, 1 invalid, 2 busy/not owner, 3 expired, 4 stale sequence, 5 engine unavailable/uncertain receipt, 6 engine capacity limited. The GATT write acknowledgment is NOT an application ACK. Subscribe to status before BEGIN and wait for ACK or read status. Client sends at 10–20 Hz; while active send fresh sequence heartbeat with unchanged cumulative count. First sequence 1, strictly increasing, no wrap; max cumulative 4096, max delta 32; use a fresh random session ID for each new session. Only one active session. Wait for acknowledged BEGIN; END is reliable write and must wait for application receipt. ACK observedCount includes particles rejected by engine capacity; do not re-add rejected particles. acceptedCount is actual engine-created count. A duplicate exact frame does not spawn twice or refresh watchdog. In normal operation STREAM may skip sequence values (cumulative count recovers loss); on ENGINE status retry exactly the same frame, not a newer one. If no receipt before timeout, stop and show uncertainty; no automatic replay into a new session.

500 ms monotonic timeout plus 50 ms watchdog polling; any incoming packet independently checks expiry. Disconnect terminates active session. Closed sessions are retained for process lifetime, up to 8192; after limit restart service deliberately. Same END can replay its receipt. No durable exactly-once guarantee across process restart/timeout with lost receipt; existing food remains in the aquarium. No automatic continuous spawning. Actual time and latency need Pi hardware measurements.

Security: operator pairs a single phone using OS/BlueZ tooling, explicitly trusts it and sets its BlueZ identity address. GATT writes require encryption and paired/trusted/connected allowlisted device. Do not enable unrestricted pairing. Phone identity address may be different from a rotating advertising address; validate on actual iOS/Android. Status notifications use BlueZ characteristic-wide subscription; contain no secrets, but may be observable by other connected subscribers; single-phone provisioning recommended. No custom challenge/response or multi-phone management yet. Local IPC uses per-launch random token and localhost TCP, not exposed on LAN. Native Unix-domain sockets are not supplied by Godot StreamPeerTCP; switch to a native extension if required later.

Example: BEGIN session 0x12345678 flake = 01017856341200. STREAM sequence 1, count 5, x 500, tilt 90, shake 0 = 01027856341201000500f4015a00. Expected ACK for 5 created = 01807856341200010005000500. END same totals sequence 2 = 01037856341202000500f4015a00.

Reference implementation: services/feeding.py, services/bluez_server.py, services/ipc.py, godot/core/feeding_ipc.gd. This is a compact feeding-specific draft, not the full future shared protocol; OTA/control fragmentation and other services will require versioned extensions.
