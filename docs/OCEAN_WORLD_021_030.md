# OCEAN-WORLD-021–030 — first-world bootstrap V1

Managed installations now start as an ambient, empty ocean until a bound owner confirms creation. Standalone developer previews (no NEONOCEAN_WORLD_ROOT) keep the legacy demo. Existing valid snapshots, including an extinct/empty world, are initialized; corrupt snapshots fail closed. Pairing, unbinding, resource installation, scene selection and reboot never create a world by themselves.

## State and ownership

- uninitialized: no snapshot, no owner; local pairing screen remains available.
- paired: owner registered, no snapshot or confirmed request.
- configuring: an owner preview response; draft is client-local and not a durable device state.
- generating: immutable bootstrap-request.json has been atomically accepted. A lost response must be reconciled with status and the original requestId. A different request is rejected.
- running: first snapshot and bootstrap record committed in SQLite. Existing legacy snapshots report legacyWorld=true. Subsequent saves preserve the record.
- error: database/request unreadable. Never overwrite. An engine generation or write failure exits without enabling simulation; a restart retries the same accepted request if no snapshot was committed. Inspect logs before retrying.

## Protocol (existing Device / Scene V1 transactions)
Read Device: {"op":"bootstrap_status"}.
Owner-only Scene read: {"op":"bootstrap_preview","config":{...}}.
Owner-only Scene write: {"op":"bootstrap_confirm","config":{...},"previewToken":"<returned>","requestId":"<canonical UUID>"}.
LAN uses /v1/device, /v1/scene and /v1/scene-write respectively; last uses existing requestId/command envelope. BLE uses existing scene control/data/status. No new characteristic or unauthenticated operation. Both transport paths use the same owner-gated service. The preview hash binds configuration, not identity or authentication; binding enforces the owner role. The request persists after confirmation; repeated same request/config returns status, not a second generation. No remote reset or cancellation after confirmation.

Configuration:
```json
{"catalogVersion":1,"oceanId":"pacific","biomeId":"pacific_reef","mode":"pet","timeScale":1,"acceptProvisional":true}
```

Four warm-water provisional starters are enabled (pacific_reef, atlantic_reef, indian_reef, indian_seagrass). View/pet/natural are accepted with explicit provisional acknowledgement. Natural mode is the existing simplified simulation, not an ecologically validated regional ecosystem. Other 11 areas return ready=false; no invented polar/deep fauna or unsafe defaults. Region-specific food webs, habitats, and geographic lookup are later phases. No planned asset is spawned. The actual seed counts are derived twice from the canonical catalog, not client-provided. The first snapshot verifies the immutable request, exact counts and life policy within BEGIN IMMEDIATE. Until successful commit, no feeding, live simulation or periodic saves. Existing scene and OTA auto-spawn behavior is fenced for regional starters; explicit owner population management remains available after initialization. Legacy scenes are visual-only in regional worlds. Global mode and scale default to bootstrap values unless an owner writes a newer revision. A local destructive reset clears the request file before resetting snapshots; unbinding does not clear world or confirmed request.

## Task mapping
021 empty managed installation; 022 legacy world recovery; 023 pairing versus setup state; 024 preview and catalog constraints; 025 owner confirmation and durable request; 026 renderer first-world creation; 027 first SQLite commit and duplicate protection; 028 life policy integration; 029 BLE/LAN query routes and mutation fences; 030 test fixtures and documentation.

iOS setup wizard is next phase 031–040; existing clients cannot create a fresh world with this protocol. Do not publish this as a production OTA until client onboarding and end-to-end testing are available.

Validation: python3 -m unittest discover -s tests -p test_bootstrap.py -v ; godot --headless --path godot --script res://tests/world_bootstrap_test.gd . Run complete regression, restart/power-loss tests and physical owner/member BLE/LAN validation before release.
