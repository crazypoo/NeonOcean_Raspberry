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
