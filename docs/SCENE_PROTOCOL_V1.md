# Scene Service V1

Discover service 8d7e0020-6b5a-4c99-a110-4e454f4e0001 after connecting to the existing advertised Feeding Service. Characteristics use the same suffix: 8d7e0021 control (write with response), 8d7e0022 data (write with response), 8d7e0023 status (read/notify). Device Info bit 2 (=4) means scene service. Existing feeding/OTA bits and packet formats unchanged. Single paired/trusted allowlisted phone, encrypted writes. Scene writes pause during active feeding.

All frames little-endian, header u8 version=1, u8 opcode, u32 nonzero requestId.

| Opcode | Operation | After header |
|---|---|---|
|32|BEGIN|u16 command byte length 1..16384|
|33|DATA|u16 byte offset + 1..172 bytes UTF-8 JSON fragment|
|34|EXECUTE|none|
|35|CANCEL|none|
|36|READ_REPLY|u16 byte offset|
|160|ACK|u8 status, u16 offset/length, u32 scene revision|
|161|REPLY_PAGE|u16 total bytes, u16 offset, up to 10 bytes|

DATA must also fit negotiated write size (12 data bytes at default 20-byte ATT payload). Subscribe status; await application ACK after each write. Duplicate matching fragments return same offset; gaps or mismatched duplicate reject. EXECUTE success offset means reply length; fetch pages until complete then decode JSON. Most recent successful EXECUTE is replayable within the service process; after restart or lost receipt, query current revision/state rather than resending mutation. Partial command expires after 60 seconds of inactivity, not durable (scene commits are durable). Status: 0 OK,1 invalid,2 revision conflict,3 busy/feeding,4 offset,5 IO error. Mutation must supply current integer revision; stale revision rejected. ACK means durable scene config, not rendered confirmation. One in-flight transaction and latest reply, use fresh request ID.

JSON commands:
- {"op":"list"} returns revision, configured active ID, catalog (ID/name), daily schedule. The actual scheduled scene is resolved by Godot local time, not reflected in active ID.
- {"op":"get","id":"classic"} or export returns full scene, revision, and missingSpecies (positive population targets absent from bundled/active OTA creature catalog). This reports resource availability, not live population.
- {"op":"clone","id":"classic","newId":"my_scene","name":"My Scene","revision":0}
- {"op":"patch","id":"my_scene","revision":1,"patch":{"visual":{"glow":1.2},"environment":{"currentX":10}}}
- save/import: {"op":"save","revision":2,"scene":<complete schema>}; replaces custom scene. Built-in and OTA scenes are read-only; clone to edit.
- {"op":"preview","id":"my_scene","revision":3,"patch":{"visual":{"brightness":0.5}}}: visual-only, expires after 30s, no simulation changes. cancel_preview (revision required).
- {"op":"activate","id":"my_scene","revision":4}: clears preview and schedule, activates saved scene.
- {"op":"delete","id":"my_scene","revision":5}: only custom not active/scheduled.
- {"op":"schedule","revision":5,"entries":[{"minute":420,"id":"classic"},{"minute":1320,"id":"deep_ocean"}]}: repeating local-time schedule, empty entries clears. Last entry wraps across midnight.
All examples illustrative; query actual revision. Patch nested visual/environment/rules fields; population and decorations replace whole collection. Schema in godot/data/scenes.json and services/scene_schema.py. Import/export is plain config, not a trusted signed OTA archive. No executable code. Scene config JSON is separate from creature and future life persistence.

## Owner-only live population extension
The existing owner-authorized Scene Service framing (32–36) also accepts these JSON commands; its ACK revision remains the scene revision, while the JSON reply carries an independent population revision:
- {"op":"population_catalog"} returns ok, revision, capacity (unreserved slots), and species rows (id/count/available/managed).
- {"op":"population_list","speciesId":"sea_turtle"} returns live individuals, not the periodic device database snapshot.
- {"op":"population_add","speciesId":"sea_turtle","count":1,"request":"<UUID>","revision":0}
- {"op":"population_remove","speciesId":"sea_turtle","uuid":"<individual UUID>","request":"<UUID>","revision":1}
Mutations use fresh request UUIDs and the actual population revision, return affected UUIDs, and flush the world snapshot before success. Duplicate same-ID/same-body commands replay a bounded durable receipt; stale revisions reject after receipt eviction. No automatic resend after ambiguous failures: refresh current catalog/list and reconcile. Manual removal does not increment ecological deaths; active reproduction blocks removal. Managed species are excluded from automatic scene and OTA founder replenishment, persisted across restart. Natural breeding/death remain active. The engine must have world persistence enabled for mutations. Legacy phones keep unchanged scene framing. The extension is available only through the existing owner-authorized scene path.

Catalog and individual list are keyset-paginated (12 species / 8 individuals per request). `next` is null or the last returned ID; pass it as `after` on the same read operation. Natural life may change between pages, so refresh for a new view. Mutations still validate the live UUID and population revision.
