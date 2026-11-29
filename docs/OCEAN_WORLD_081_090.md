# OCEAN-WORLD-081–090 — resource, protocol and OTA compatibility
Working mapping (original per-ID acceptance text not recovered):
- 081: signed data-only V1 packages and bundled ID reservation; reinforce registry admission.
- 082: legacy retained resource collisions and explicit deactivation; never overwrite bundled definitions.
- 083: regional admission remains existing manual-only custom species with surface access checks; reviewed habitat metadata for custom packs is still pending.
- 084: optional engine capability version in catalog JSON, old frame format unchanged.
- 085: resource catalog pagination and owner isolation.
- 086: verified archive identity pinned across install/restart; existing BLE/LAN resume path unchanged.
- 087: active-world database backup and journal identity for software rollback; local stable launcher update required.
- 088: suspend mutations during software trial, reject pending world transition.
- 089: iOS optional catalog fields, shadowed-resource UI and client-side validation (companion repo).
- 090: regression tests and cross-platform acceptance; CI, real-device rollback and PTools transport checks remain required. No release.

Limits: no new resource schema or scientifically calibrated custom habitat profile, no resource-pack dependency graph rewrite, no coordinated all-world backup/restore, no automatic migration or OTA publication. This is incremental compatibility work; do not mark all ten items closed without acceptance. Existing V1 signed packages, wire opcodes, archive limits and keys are unchanged.

Follow-up 083/084: signed optional regional habitat and resource engine 1.4.0 capability metadata; existing V1 archives remain readable. Regional admission checks temperature, salinity, depth and region. Generic custom diet is not a reviewed trophic network. Full precision snapshot serialization prevents repeated save rounding. Hardware acceptance remains pending.

Follow-up 087: coordinated software trial backup of all manifest-listed DBs; validate complete set before any restore, hold all engine locks, retry whole rollback after interruption. Stable launcher reinstall required. General offline full-device backup/restore and actual Pi power-loss acceptance remain pending.

Standalone coordinated world-set export/recover: stop all services and engines, then `python3 -m services.world_backup export --source <master> --destination <new-backup-dir> --confirm-stopped`. Recover with `python3 -m services.world_backup recover --source <backup-dir> --destination <new-master-dir> --confirm-stopped`. Recovery validates hashes, SQLite, latest snapshots and duplicate live UUIDs, and publishes only a fresh root, never overwrites the live master. Switch configuration to the recovered root only while all services are stopped; never run both copies as one logical device. Includes world manifest, all SQLite DBs, bootstrap requests and per-instance scene/ecology policies; legacy external policies, resource registry, keys and binding must be backed up separately. Backup hashes are integrity checks, not authentication; use trusted local storage. Real hardware power-loss validation is still required.

083 follow-up: optional signed trophic profile at engine 1.5.0, explicit stock/prey IDs, custom prey must be a declared version dependency; no shape-based live prey. Custom profiles remain manual-admission, regional only. No taxonomic or scientific claim for authored taxa. Existing curated built-in graph unchanged.

090 follow-up: natural water quality relaxes toward a bounded concentration-dependent equilibrium rather than accumulating a constant nutrient penalty indefinitely. Open surface water exchange explicitly exports mineral mass; closed water has no new sink. Bounded stock imports respond to the feeding guild. Added conservation regression and hourly soak diagnostics. No change to biological lifespan, no forced births, no disabled death/predation or reduced acceptance thresholds.
