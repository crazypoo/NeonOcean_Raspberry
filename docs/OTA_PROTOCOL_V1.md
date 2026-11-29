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

SELECT selects an exact retained version of the species associated with the current INSTALLED transfer; 65535.65535.65535 means deactivate. It is idempotent. Use CATALOG and SELECT_CATALOG below for other installed species. New transfers replace terminal staging. Cancel failed/receiving/verified transfer before a new attempt; use fresh ID. No automatic retries into another ID after ambiguous install. INSTALL receipt confirms durable registry, not that Godot has already rendered it.

Example with transferId 0x12345678, size 100:
- BEGIN: 01107856341264000000
- DATA offset 0, bytes 01 02 03: 01117856341200000000010203
- QUERY: 011278563412
- ACK receiving offset 3 size 100: 01907856341200010300000064000000

Security: exact signed manifest bytes, SHA-256 payload hash, operator-provisioned Ed25519 key, strict schema and ZIP entry bounds. Entire archive SHA-256 recorded in registry for identity/audit; wire v1 does not separately exchange expected archive digest. Ordinary packages cannot include executable scripts or arbitrary filesystem paths. Do not expose or ship private signing keys.

## Catalog browsing and arbitrary retained version selection

| Operation | Opcode | Payload after 6-byte header | Total |
|---|---:|---|---:|
| CATALOG | 23 | u16 byteOffset | 8 |
| CATALOG_REPLY | 145 | u16 totalLength, u16 byteOffset, up to 10 bytes UTF-8 | 10..20 |
| SELECT_CATALOG | 24 | 8 raw key bytes, u16 major, minor, patch | 20 |

Use a fresh nonzero request ID (same field as transferId) and offset 0 to obtain a snapshot. Request consecutive byte offsets using that same ID; concatenate until totalLength, then decode UTF-8 JSON. Shape: {"revision":1,"species":[{"id":"rainbow_fish","key":"16 lowercase hex chars","active":"1.0.0","versions":["1.0.0"]}]}. active=null means inactive. Only OTA-added species appear, not built-ins. Keys are the first 8 SHA-256 bytes of the ASCII species ID, returned in hex; decode to raw bytes for selection. Ambiguous keys reject. Selection is explicit and idempotent; success returns normal ACK with phase=0. Reserved all-65535 version deactivates. Restart catalog query after selection or new install. Catalog operations pause while feeding or worker busy. Full catalog streaming is a conservative MTU-safe control path, not a performance-optimized bulk protocol.

Phase 04: resource engine capability 1.1.0, 23 bundled IDs and shape IDs. Existing OTA frame/schema version 1 stays unchanged. New shape packages must declare minEngineVersion >= 1.1.0; legacy shapes may still declare 1.0.0. The Device Info two-byte format remains unchanged; full engine version discovery is deferred.

## Phase 07 scene package extension
The same OTA transport also accepts packageType=scene and scene.json, minEngineVersion 1.2.0. Manifest speciesId remains the legacy resource ID field. Explicit dependencies refer to creature resources; declare each positive non-bundled population target. Registry and catalog include optional scenes namespace, with keys derived from SHA-256 of ASCII scene:<id> (first eight bytes). SELECT and SELECT_CATALOG support scene version selection/deactivation. Creature IDs/keys/frames are unchanged. Installation does not activate the rendered scene; use Scene Service. See SCENE_PROTOCOL_V1.md and PHASE_07.md.

## Locally provisioned creator signing key
An operator may configure `NEONOCEAN_OTA_CREATOR_PUBLIC_KEY` (or `--ota-creator-public-key`) on the BLE process to an additional Ed25519 public PEM file. The existing official resource key is still required. Both are accepted only by the data-only resource verifier, never software OTA. Never trust a key carried inside a pack. This is manual local provisioning, not remote key enrollment; removing the setting disables future creator verification. Restart the BLE process after changing configuration. Schema, hashes, dependency checks and atomic registry installation remain unchanged.

## Engine 1.3.0: named creatures and appearance
Creature JSON may additionally include `displayName` (1–60 printable Unicode code points, trimmed) and/or `appearance` with exactly `pattern` (`none`, `stripes`, `spots`), `accent` and `finColor` (both #RRGGBB). Either extension requires `minEngineVersion: "1.3.0"`; archive and manifest schema remain V1. Earlier engines reject these packs rather than silently dropping fields. Population catalog rows optionally include `displayName`; IDs, revisions and mutation commands are unchanged. Names are data, never paths. Visual arrival rings are emitted only after a newly requested population add has been durably saved; they are not replayed on duplicate requests. No new executable resources are allowed.

## Regional-world compatibility extension (V1 wire unchanged)
Catalog JSON optionally reports engineVersion and shadowed=true on retained entries whose ID now belongs to a bundled resource. Shadowed resources can be deactivated but not reactivated; their retained bytes are not removed. Old clients may ignore optional fields. VERIFY records archive SHA-256, INSTALL must match it; legacy verified staging requires VERIFY again. Catalog offsets at totalLength reject. A foreign owner sharing an ID gets an empty STATE receipt even during feeding/busy. Software trial pauses mutating resource commands and world creation/switch. Stable launcher must be updated locally before using software OTA with multiple worlds; it backs up the active world selected from worlds-v1.json and records its ID/revision in the trial journal. Pending transitions reject activation, and mismatched trial identity fails closed rather than restoring another database.

## Resource engine 1.4.0 — regional habitat and capability discovery
Creature JSON may contain signed habitat = {biomes:[regional biome IDs],temperatureC:[min,max],salinityPSU:[min,max],depthMeters:[min,max]}. Exact keys; 1–15 unique known biome IDs, inclusive ordered finite ranges (-2..40, 0..45, 0..11000). Requires minEngineVersion >= 1.4.0, while manifest and BLE remain V1. Runtime manual admission requires matching region, temperature, salinity, entire mapped logical swim band, surface access for air breathers and no deep photosynthetic producers. Legacy custom packs use generic shape thermal limits in surface regions and retain legacy aquarium behavior; declared regional packs do not auto-spawn in legacy. Installed packages are shared; individuals remain world-local. No new species-specific trophic graph or calibrated physiology; the existing food list remains a gameplay diet. Optional catalog capabilities revision 1 exposes packSchemas, maxArchive, maxVersions and feature names; clients lacking the fields remain compatible. Unknown future features are not assumed supported.

Engine 1.5.0 optional creature trophic field requires signed habitat and exact role/stocks/prey keys. Roles producer/consumer/filter/scavenger, max six unique stock keys and twelve unique prey IDs. Producer requires photosynthetic shape and empty diet; consumer/filter/scavenger require stock diet and nonempty feed list; filter stocks restricted to phyto/zoo/krill; scavengers cannot declare live prey. Custom prey must appear in manifest dependencies; built-ins retain curated outgoing relationships. No automatic custom immigration. Catalog capability regionalFoodWeb. V1 wire unchanged.

## Owner creator authorization extension (NEON-LIFE)
Catalog includes optional creatorAuthorization {supported:true,fingerprint:null or 64 lowercase SHA256 hex of raw public key,officialKey:bool}. Owner-only authenticated control 25 uses V1 header + one-byte offset + 1–13 bytes, sequential 32-byte Ed25519 public key; 26 commits exact 32 bytes; 27 explicitly revokes and discards an unfinished transfer. All use standard empty 16-byte ACK. Incomplete staging expires after 60s, never persists. Same-key registration is idempotent; replacing requires explicit revoke. No automatic rotation, archive-provided keys, or manual creator fallback in managed owner mode. Member and unbound calls rejected, including direct LAN append. Signature checked on both VERIFY and INSTALL. Installed resources unaffected by revocation. Software trial and worker fences apply.
