# NeonOcean Master Plan V3.2 — implementation ledger

Updated: 2026-12-06 (working tree)

This ledger records source implementation and local evidence separately from
Godot, ARM64, Raspberry Pi, iOS and provider acceptance. A task is not marked
closed merely because a host-side unit test passes.

## Repository baseline

| Repository | Baseline observed | Scope in this pass |
|---|---|---|
| `NeonOcean_Raspberry` | `4ddf6bfb` plus current working-tree closure patch | Full Raspberry Pi source pass: universe, science, signed SciencePack, mesh contract, intelligence, product projections, notifications, routing, supervision, safety and regression tests |
| `NeonOcean_iOS` | `94966c943a047d30323523dd35d06f4a7ac08e02` | Intentionally out of scope for this pass; the iOS project will be aligned separately by the owner |

## Default-on policy

Implemented development features are enabled when their environment variable is
unset. An explicit `0` is a diagnostic opt-out. Safety, ownership, capacity,
resource, compatibility and authorization checks remain mandatory. This pass
adds `NEONOCEAN_UNIVERSE` and `NEONOCEAN_MESH` to the default-on feature set;
either explicit `0` is non-mutating and reports a disabled projection. No fault-injection,
benchmark-only, destructive maintenance or physical hardware mode was enabled.

## Foundation and universe coverage

| Plan area | Source evidence | Local evidence | Acceptance boundary |
|---|---|---|---|
| FOUNDATION-001…020 | Existing world store, supervisor, device and scene contracts; read-only restore and display-evidence compatibility fixes | Focused world/store/deployment/display tests pass | Godot parser, ARM64 native, Pi power-loss and physical display runs remain pending |
| UNIVERSE-001…005 | `services/universe.py` provides a versioned coordinator and five fixed ocean IDs | `tests/test_universe.py` covers configured legacy adoption, unclassified legacy preservation and explicit opt-out | iOS 17 contract/UI, Pi hardware and multi-device acceptance remain pending |
| UNIVERSE-006…015 | Normal `Worlds.command` create/switch flow is reused; no direct snapshot writes; one transition at a time | End-to-end host run provisions five independent worlds and returns to the selected world | Supervisor run on Raspberry Pi and restart/power recovery remain pending |
| UNIVERSE-016…025 | Retry is request/revision/config-bound; failed create retry is idempotent; canonical ocean archives are protected | World and universe focused tests pass | ARM64/SQLite fault and physical recovery evidence remain pending |
| UNIVERSE-026…040 | Summary projection, device capabilities, scene/LAN routing and supervisor ticking are wired | Universe/world focused tests pass; `git diff --check` passes | Real BLE/Wi‑Fi protocol acceptance remains pending; iOS is intentionally handled separately |

## Science and MESH vertical slices

| Plan area | Source evidence | Local evidence | Acceptance boundary |
|---|---|---|---|
| SCIENCE-001…010, 051…060 | `services/science.py` stores source licence/access metadata, evidence, candidate review state and revision/idempotent receipts in a sidecar SQLite database; `services/science_pack.py` validates Ed25519-signed knowledge packs and `SciencePackRegistry` atomically installs/activates and explicitly rolls back retained packs | `tests.test_science`: 3/3; `tests.test_science_pack`: 4/4; disallowed licences, withdrawn sources, invalid signatures, rollback-to-newer, redirected roots and `ecologyWrites=true` are rejected | No automatic network fetch or external scientific audit is claimed; signed-pack activation remains local operator controlled |
| SCIENCE-011…050, 061…080 | Stable species/evidence IDs, bounded metadata and candidate-only projection are exposed; the active signed pack is digest-pinned and queryable through `science_knowledge`; no candidate or pack can write an ecology snapshot; device/scene/LAN status routing is wired | Science, SciencePack knowledge and routing smoke checks pass | Source ingestion, independent scientific review and long-term multi-device knowledge sync remain provider/physical acceptance work |
| MESH-001…010, 021…040 | `services/mesh.py` persists a random node identity digest, explicit offline/LAN/mesh mode, signed content metadata, lease-bound untrusted peer observations and expiry cleanup; arbitrary proxy and hardware upload are hard-disabled | `tests.test_mesh`: 10/10; replay, public-mode, lease/reconcile/sweep, signature-checked SciencePack caching, disabled projection and cache-boundary checks pass | No socket, mDNS, NAT traversal, Genesis, relay or cross-device acceptance is claimed |
| MESH-041…080 | Device/scene/LAN read and write capability names are wired for bounded signed-content metadata; verified SciencePack blobs can be atomically staged into the local relay cache; peer observations can be reconciled without granting transfer authority | Routing smoke checks pass | Socket/mDNS/NAT/relay transport, authenticated peer promotion, migrations and multi-Pi network tests remain pending |

## Intelligence, product and notification coverage

| Plan area | Source evidence | Local evidence | Acceptance boundary |
|---|---|---|---|
| INTELLIGENCE-001…060 | `services/intelligence.py` exposes deterministic species capability profiles, bounded cognition/adaptation status and committed observation explanations; it never writes cognition or claims causal scientific truth | `tests.test_intelligence_product_notify`: 6/6 protocol/profile/status/explanation/path-integrity checks pass | Full Godot behaviour parity, long-run learning, native ownership and physical performance evidence remain pending |
| PRODUCT-001…040 | `services/product.py` exposes read-only product status, bounded streaming-hash backup manifest, life passport, redacted local diagnostics and experiment preview; live phone backup/restore is prohibited | Product vertical tests pass; backup manifest reports no private/trust-key upload | Real Pi storage/restore, rendering/thermal/device matrix and owner acceptance remain pending |
| NOTIFY-001…020 | Existing `push_v1` is wrapped by `services/notify.py` with redacted endpoint registration, claim/ack/outbox projections and explicit ecology-write prohibition; the supervisor now periodically synchronizes the active committed world outbox and sweeps leases; provider credentials stay off-node | Notify register/claim/ack/payload/active-world-fence tests pass | APNs/provider delivery and iOS presentation are intentionally outside this Pi pass |

The coordinator never auto-classifies an unclassified legacy world. It only
creates the five-ocean plan after an explicit `universe_initialize` command
containing an ocean ID. A configured active world may be adopted because its
existing bootstrap configuration is an explicit ownership signal; its snapshot
is preserved and no ecology state is copied into the new worlds.

## Remaining plan areas

The V3.2 plan contains FOUNDATION, UNIVERSE, SCIENCE, MESH, INTELLIGENCE,
PRODUCT and NOTIFY work. This Raspberry Pi pass now has a source-level contract
and focused regression slice for every plan area. It does not convert source
coverage into physical acceptance: Godot/ARM64 execution, long-run conservation,
power-loss recovery, multi-Pi transport, display/thermal measurements and APNs
delivery still require the supported Raspberry Pi and provider environments.
OTA, installation and release packaging remain intentionally deferred by the
user. iOS alignment is a separate project and is not a Raspberry Pi blocker.

## Verification record

- `tests.test_universe`: 3/3 passed.
- `tests.test_science`: 3/3 passed; `tests.test_mesh`: 10/10 passed.
- `tests.test_science_pack`: 4/4 passed; `tests.test_intelligence_product_notify`: 6/6 passed.
- `tests.test_worlds`: 9/9 passed.
- Combined Raspberry Pi focused regression set: `77/77` passed, including PUSH v1, world store, deployment, LAN allowlist/write fence and scene routing.
- Latest post-boundary focused rerun: `87/87` passed with `PYTHONPATH=tests`, including MESH disabled projections, cache-root fencing, corrupted-cache repair, SciencePack/Science path fencing and notification database path fencing.
- Selected deployment, world-store and display-evidence tests: passed.
- `git diff --check`: passed.
- Full host discovery completed with `827` tests, `16` failures, `53` errors and
  `14` skips on this restricted Mac. The errors are dominated by sandbox socket
  bind denial; several failures are `/tmp` versus `/private/tmp` path identity
  assumptions in release tests. The three isolated software-release assertions
  also remain failing on the baseline path and are outside the deferred release
  scope. This result is not a release claim; re-run on the supported Pi/CI
  environment before acceptance.
- No iOS files were changed in this sandbox. The pending iOS contract/UI work
  must be applied in a workspace that grants write access to
  `/Users/jax/ST/NeonOcean_iOS`, then built with the iOS 17+ toolchain.

