# Phase 03 resource OTA wire contract — draft 1

Discover OTA service after connecting via existing advertised Feeding Service. All UUIDs use suffix -6b5a-4c99-a110-4e454f4e0001.

| UUID prefix | Role | GATT operation |
|---|---|---|
| 8d7e0010 | OTA service | discover |
| 8d7e0011 | control | write with response |
| 8d7e0012 | data | write with response |
| 8d7e0013 | status | read / notify |

Device Info remains [version, capabilities]; bit 0 feeding, bit 1 OTA. OTA capability is present only if operator configured a trusted public key. Keep the feeding advertising UUID only to stay within legacy advertisement limits.

Little endian; no native alignment. All operations share u8 version=1, u8 opcode, u32 nonzero transferId. One active staging transfer per device. Use a new random ID for a new archive, persist ID and exact archive on the phone. Resume with the same ID and size; different active ID returns busy. Identity is the previously paired/trusted allowlisted phone. No automatic transfer across different owners.

| Operation | Opcode | Payload after 6-byte header | Total |
|---|---:|---|---:|
| BEGIN | 16 | u32 archiveSize (1..262144) | 10 |
| DATA | 17 | u32 byteOffset, 1..170 data bytes | 11..180 |
| QUERY | 18 | none | 6 |
| VERIFY | 19 | none | 6 |
| INSTALL | 20 | none | 6 |
| CANCEL | 21 | none | 6 |
| SELECT | 22 | u16 major, minor, patch | 12 |
| ACK | 144 | u8 status, u8 phase, u32 durableOffset, u32 archiveSize | 16 |

DATA length must also fit negotiated write-with-response value length. At minimum ATT MTU 23 send <=10 payload bytes per frame. Never assume 180-byte writes are supported. Wait for application ACK (not only ATT completion) before next DATA. Offset is contiguous persisted prefix; duplicate matching bytes ACK without rewrite, gaps or mismatched duplicates are rejected. A partial transfer is retained across disconnect and normal service restart. VERIFY is accepted only when offset equals size; asynchronously validate. Poll QUERY every 250–500 ms until VERIFIED or FAILED. INSTALL revalidates and commits atomically; poll until INSTALLED or FAILED. QUERY remains allowed while feeding; other OTA commands return FEEDING and should pause. A worker already verifying/installing can finish in background; performance isolation still needs measurement.

ACK status: 0 OK, 1 invalid, 2 busy, 3 offset mismatch, 4 state/owner mismatch, 5 error, 6 feeding active. Phase: 0 empty, 1 receiving, 2 verifying, 3 verified, 4 installing, 5 installed, 6 failed, 7 cancelled. QUERY returns error on failed transfer. Status characteristic contains latest receipt; QUERY refreshes status after async work. Verify error details are local logs/transfer metadata, not a BLE text channel yet.

SELECT selects an exact retained version of the species associated with the current INSTALLED transfer; 65535.65535.65535 means deactivate. It is idempotent. Older species catalog listing/selection is currently available via offline operator CLI; full mobile catalog query and arbitrary species selection require a later protocol extension. New transfers replace terminal staging. Cancel failed/receiving/verified transfer before a new attempt; use fresh ID. No automatic retries into another ID after ambiguous install. INSTALL receipt confirms durable registry, not that Godot has already rendered it.

Example with transferId 0x12345678, size 100:
- BEGIN: 01107856341264000000
- DATA offset 0, bytes 01 02 03: 01117856341200000000010203
- QUERY: 011278563412
- ACK receiving offset 3 size 100: 01907856341200010300000064000000

Security: exact signed manifest bytes, SHA-256 payload hash, operator-provisioned Ed25519 key, strict schema and ZIP entry bounds. Entire archive SHA-256 recorded in registry for identity/audit; wire v1 does not separately exchange expected archive digest. Ordinary packages cannot include executable scripts or arbitrary filesystem paths. Do not expose or ship private signing keys.
