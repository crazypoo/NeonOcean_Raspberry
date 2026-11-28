# Implementation status — Phase 00/01 foundation

Target Pi 4B 8 GB, Godot 4 Compatibility, no physical screen required for development if VNC exposes an accelerated desktop.

Implemented in this patch (pending execution verification):
- Project setup, logical 1280x720 viewport, fixed-step simulation and separate renderer.
- 9 bundled resource definitions (neon fish, shark, orca, blue whale, dolphin, seal, squid, shrimp, jellyfish); basic swimming/shape animation; 35 initial creatures.
- Fish schooling and nonlethal shark avoidance. Simple satiety, food targeting and consumption.
- Neon outlines using layered strokes, bubbles and seaweed. Feeding events drive gulp/chomp labels, limited to six.
- Local test feeding (click/space), fullscreen toggle and FPS overlay.
- Seeded simulation tests and VNC launch instructions.

Task alignment: PI-CORE-001/005/008/015, PI-RENDER-001/002/004 (layered glow)/006/007/018/019, PI-SPEC (partial), PI-SCHOOL (partial), PI-FEED (partial), PI-EXP (partial), PI-VNC (partial). No numbered task is marked fully closed without acceptance evidence.

Not implemented: BLE/BlueZ, phone connection, actual OTA, signed packages, database and recovery, breeding/genetics, territory/social behavior, real food web, offscreen world, scene editor, remaining species, systemd production deployment, advanced performance optimization. The preview uses simplified game rules and is not a biologically validated simulation. The repository is Pi-only, not the original monorepo proposal.

No Godot executable or Raspberry Pi hardware was available in the authoring environment; compilation, headless tests, GUI/VNC and performance must be verified. See README.

## Phase 02 — BLE feeding (code submitted; acceptance pending)
- BlueZ D-Bus GATT advertisement and four characteristics, encrypted writes, one paired/trusted allowlisted phone.
- Compact 7/14/13-byte frames, cumulative counts, application ACK, deduplication, limits, disconnect and monotonic watchdog.
- Authenticated localhost bridge with bounded request receipts, actual simulation drop_food integration, dev launcher and protocol docs.
- Python protocol tests: 8/8 PASS using byte-identical local copies verified against GitHub blob hashes (feeding.py 8da602443c3bbb4c5abcce77d8553741c526b621; test_feeding.py 217bc122283935d606ecad2e2b884e2c27ab6594). Godot receipt test authored but not executed; BlueZ registration and hardware validation pending.
- PI-BLE discovery/auth/feeding/flow and PI-FEED-026–040 partially addressed. Production pairing UI, multi-phone identity/security, full shared command router, full OTA and physical validation pending. The original not-implemented list above refers to the Phase 00/01 snapshot; this section supersedes its BLE status. Localhost TCP is an interim substitute for planned Unix sockets.

## Phase 03 — data-only creature OTA (implementation in progress; acceptance pending)
- Strict signed creature packages, SHA-256 payload validation, bounded ZIP reading (no extraction), dependency and engine-version checks, atomic retained-version registry.
- One resumable transfer, persisted staging, byte-offset ACK, duplicates, async verify/install, cancellation and retained version selection. Encrypted GATT OTA service, feeding priority, offline tooling, Godot polling and resource application.
- Existing renderer shapes only; no new executable behavior, geometry, scene packs or engine A/B update. Existing runtime individuals keep identity and state; deactivation removes the catalog entry but does not delete living creatures. Runtime state remains nonpersistent until later database phase. Physical power-failure, BLE, Godot and mobile end-to-end acceptance pending.

- Follow-up: staged part filenames are transfer-specific; metadata switch precedes old part cleanup. Catalog pagination and stable species-key selection support browsing/rollback beyond the latest transfer. Tests are authored; actual runtime verification status must be recorded separately.

- Python CI verified 16/16 tests passing (8 feeding + 8 OTA), compileall passed, on commit d88ba1c03a350b3780d572b1043d302a01841e61: https://github.com/crazypoo/NeonOcean_Raspberry/actions/runs/46145097943. Godot headless CI added for further verification; Pi/phone remain untested.

## Phase 04 — species/world expansion (implementation)
23 bundled resource definitions; profile-based movement, 2D spatial grid, hidden migration margins and reduced-rate offscreen updates. New shape IDs require resource engine compatibility 1.1.0; existing Phase 03 wire format unchanged. More details in docs/PHASE_04.md. Pending CI and Pi hardware acceptance.

## Phase 05 — artificial life core (code implementation)
UUID v4 identity, separate life clock, sex and life-stage state, condition/energy, courtship, egg/live/male-brood/budding profiles, bounded reserved offspring slots, inheritance/mutation and lineage, mode controls and event labels. Existing resources inherit the profile of their renderer shape; OTA wire/schema unchanged. In-memory life state only until Phase 08. CI and Pi acceptance pending. See docs/PHASE_05.md.

## Phase 06 — autonomous ecology core
Food-web profiles, spatial hunting/cooperative orca targets, protected prey, territory shelters and timed conflict/retreat/takeover, bounded social memory, symbiosis, detritus and normalized water indicators. Core integrations preserve Phase 05 lineage/death accounting and Phase 02/03 wire formats. CI and physical acceptance pending; details in docs/PHASE_06.md.

## Phase 07 — scene engine core
Seven presets, normalized decoration layout and scene-owned habitat sites, visual transition/preview, local-time daily schedule, environment/rule controls and additive population targets without deleting living individuals. Revisioned BLE scene transactions, persistent JSON config and signed scene OTA (resource engine 1.2.0). Full world persistence and physical acceptance pending. See docs/PHASE_07.md.

## Phase 08 — permanent world state
SQLite WAL/FULL snapshots, schema migration, bounded snapshot retention and checksum recovery, explicit Godot state codec, autosave and graceful exit, backup/restore/reset operator tools, opt-in capped offline life steps, read-only BLE device snapshot queries. See docs/PHASE_08.md. CI and Pi acceptance tracked separately.

## Phase 09 — performance and supervised runtime
Adaptive visual quality with hysteresis; low resolution aspect-preserving canvas and larger labels; cached decoration ordering, reduced glow passes and decorative density; asynchronous single-worker snapshots and final flush; signal-aware supervised launch, heartbeat watchdog, user-session systemd units, diagnostics and explicit local trusted release pointer rollback. Existing protocol formats and snapshot schema unchanged. Tests and hardware acceptance documented separately.
