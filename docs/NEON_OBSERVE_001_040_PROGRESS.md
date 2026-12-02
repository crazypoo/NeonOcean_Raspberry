# NEON-OBSERVE-001–040 progress — initial implementation
Original scope: creature observation, life archives and nature education. Exactly 40 tasks, four groups. No expanded task numbers. I = implementation candidate, P = partial, O = open, V = verified. Score V/I=1, P=.5, O=0; V only after actual acceptance. Existing features are not blanket acceptance. Initial code not yet executed in CI. Dual-client status depends on iOS main integration.

| ID | Original task | State | Evidence / remaining |
|---|---|---|---|
| 001 | Manual/follow/auto mode state machine | V | Focused camera state test PASS, 46889623688 |
| 002 | UUID tracking | V | Same-name UUID nearest/follow focused fixture PASS |
| 003 | Camera easing and bounds | V | Camera geometry and bounded follow fixture PASS |
| 004 | Cross-region continuous following | P | Same-UUID cross-display-region fixture added; actual regional migration scenario pending |
| 005 | Target departure/death exit | V | Explicit death versus missing target focused fixture PASS |
| 006 | Ocean overview visible/all | I | Local bounded 12x8 distribution map, visible/total/outside counts and camera rectangle, tests pending |
| 007 | Location jump without teleporting creature | I | Map tap moves clamped camera only; map-mode non-control taps consumed before feeding |
| 008 | Species filter only observation list | P | iOS explicit species filter implemented for loaded list; full roster query pending |
| 009 | iOS follow command capability/role | I | B05 queue and renderer command fixtures PASS; new owner-only exact request rendered-frame receipt, iOS polling pending real transport |
| 010 | Same-seed ecology event parity | I | Paired same-snapshot 600-tick actual engine trajectory, RNG/life/ecology equality checks; CI pending |
| 011 | Director event allowlist | V | Director fixed allowlist focused fixture PASS |
| 012 | Event score | V | Priority ordering focused fixture PASS |
| 013 | Shot cooldown | V | Cooldown focused fixture PASS |
| 014 | Manual priority | V | Manual override focused fixture PASS |
| 015 | Child display filtering only | P | Existing scene event visibility and conservative allowlist; child UI pending |
| 016 | Local screenshot opt-in and disk budget | I | Focused worker/quota PASS; actual viewport safety and hardware capture pending |
| 017 | Screenshot/time/UUID association | I | Focused real image metadata write PASS; actual viewport association pending |
| 018 | Album thumbnails off render thread | P | Worker actual JPEG/thumbnail tests PASS; graphical album browser pending |
| 019 | Review recorded event sequences | P | Actual still metadata and retained event review; unified chronological album UI pending |
| 020 | No recording fallback | I | Python event-only projection tests PASS; iOS full hosted acceptance pending |
| 021 | Real age/size/state growth timeline | P | Current committed age/health/stage/growth and milestone events; no repeated numeric samples |
| 022 | Learning experience committed summaries | P | Committed rest/courtship/milestone event summaries; actual cognition learning history pending |
| 023 | Migration history separate position/ownership | P | Migration endpoint flags and committed removal time; no full route history |
| 024 | Incremental family view reuse lineage | P | Existing lineage APIs; incremental history UI pending |
| 025 | Traceable behavior explanations | P | Fixed event kinds and simulation labels; no unrecorded causal claims |
| 026 | Science links distinguish model | P | Reuse existing independent science pages alongside explicitly labeled simulated archive |
| 027 | Day/week/month with timezone/sim clock | P | Retained elapsed simulation 1/7/30-day counts; real calendar occurrence timestamps unavailable |
| 028 | End of life archival | I | Death and removal distinct, retained age at death and event-only archive |
| 029 | History pagination/search | I | New fixed-kind filtered, bounded snapshot-fenced history pages; iOS integration pending |
| 030 | iOS child-readable privacy-safe content | P | Child-safe event codes and localized iOS presentation candidate |
| 031 | Night brightness independent ecology clock | V | B05 focused midnight/daylight invalid dim policy PASS, 46891872329; software overlay only |
| 032 | Screen suspend/resume ecology continues | P | Existing display suspend path; OBSERVE regression pending |
| 033 | Accessibility labels | P | Existing dynamic type and minimum 44pt iOS controls; adaptive local toolbar pending physical accessibility |
| 034 | Font/touch small-screen | I | Inward integer toolbar geometry, 5 controls, map layout and 44px target tests; B06 focused failed, log unavailable |
| 035 | Local history quota/cleanup | P | Quota and deletion tests PASS; abandoned staging cleanup pending |
| 036 | Optional export no automatic upload | V | Local explicit export and no overwrite/traversal tests PASS, 46889623775 |
| 037 | Delete album not ecology facts | V | Local exact album deletion and unrelated SQLite preservation PASS, 46889623775 |
| 038 | Multiuser presentation privacy | P | Owner-only scoped read receipt excludes target UUID; multiuser actual acceptance pending |
| 039 | Long-run observation budget | P | Single slot, 5s cooldown, readback guard and worker encoding; physical budget pending |
| 040 | Physical education iOS 17+ small/large screen | O | Pending actual devices |

Totals: 10 I, 18 P, 1 O, 11 V; weighted implementation index 75% (30/40), verified 11/40. Recheck counts mechanically when changing this table. Scope: local Shift+F12 follow nearest camera center, Shift+F11 automatic, Shift+Home manual; existing F12/Home/arrows manual override. No direct ecology writes, new permissions or raw private target data. No screenshot, history archive, night schedule, remote follow or real-device claim. Existing ADAPTATION statuses unchanged.


Batch 02: Batch 01 Raspberry Python 46887536660 PASS; Reference broad in progress at review; iOS hybrid Swift policy 46887642207 PASS, cross-platform 46887641993 FAIL (Raspberry catalogue validation and Xcode evidence script assertion; protocol/renderer step PASS). Add optional observeV1 to existing authenticated individual and lineage record, pin committed SQLite head before reading existing bounded outbox, subject filter and 12 safe kinds-only rows, current age/stage/health/growth projection, explicit living/deceased/migrated/removed/unknown and missing history disclosure. No fabricated longitudinal numeric samples, no raw event payload or partner ID. Tests actual SQLite outbox insert/read, cutoff/privacy/death/migration/censoring; fix camera count after zoom. New code pending execution and matching iOS main. No screenshot or remote action yet. Original 40 items retained. Totals {"I":10,"P":18,"O":12}; 47.5% weighted, 0 verified.

Batch 03: Batch 02 Python 46888529940 PASS, raw 4 observe_archive tests OK, 358 total. Reference 46888529966 job 143486017532 parse, focused ADAPTATION/SQLite PASS, broad regional matrix FAIL before display test. iOS latest 4b0da40 regression running at review. Add separate existing-workflow OBSERVE focused gate before broad tests. Local manual Shift+F10 screenshot when fresh managed scope and safe frame; no auto recording or remote command, single worker, 5s cooldown, 2s request expiry, readback drops over 100ms, resize <=768x432 JPEG and <=192x108 thumbnail, max 64 folders (including abandoned staging), 1MiB+128KiB+4KiB per newly created entry, refuse rather than auto-evict. Frame metadata associates camera context (not proof target visible), simulation clock and wall time. No raw pairing/debug capture permitted, no metadata exposed via world list. Default user://observe-album, local CLI tools.observe_album list/export/delete --confirm, explicit user-specified root if different; graphical gallery, staged crash cleanup, physical capture and target device performance remain open. New tests pending. No iOS code change this batch. Totals {"I":14,"P":20,"O":6}, group percentages 60/85/50/45, weighted 60%, verified 0/40. No change to ADAPTATION or scope.


Batch 04: 798ca75 focused camera + local album 46889623688 job 143489854690 PASS; Python 46889623775 job 143489855704 PASS (361 tests, three album tests OK); CI audit PASS, regional FAIL, complete reference FAIL; iOS 4b0da40 cross-platform FAIL despite protocol/renderer PASS. Mark ten scoped focused tasks V (not whole-module or physical acceptance). Add authenticated observe_history_v1 read-only LAN/BLE command with exact world context, UUID, fixed kind filter, 12-row limit, exact head snapshot fence and no recovered state; actual retained simulation-clock 1/7/30-day counts, not real calendar event occurrence. Existing outbox remains sole history owner. Archived lineage subjects supported, no private payload. New tests pending. iOS integration to be committed separately. Totals {"V":10,"P":21,"O":4,"I":5}, groups 65/85/60/45, weighted 63.74999999999999%, verified 10/40. Original 40 unchanged.

Batch 05: 9c4ab5b Python 46890749681 PASS; regional 46890749667 FAIL; iOS 0a281e6 queued at review. Owner-only scene write observe_camera_v1 (existing scene lane role check), single short-lived runtime file, current foreground world/renderer PID and 3s expiry; local commands newer than request win; queue receipt not applied confirmation; no private target readback or ecology mutation. Manual, auto, follow UUID; add renderer pure tests and Python scope/expiry/queue validation. Night dim via optional NEONOCEAN_GRAPHICS_ROOT/observe-display.json {"enabled":true,"startMinute":1320,"endMinute":420,"percent":35}; default off, wall-clock local minute, midnight supported, no ecological sunlight or clock change; presentation overlay, not physical backlight power management. New tests unexecuted. iOS control integration separately. 034 remains O until small-screen evidence; 040 O. Totals {"V":10,"P":21,"I":7,"O":2}, groups 75/85/60/55, weighted 68.75%, verified 10/40.

Batch 06: c5d7ea4 Python 46891872138 (job 143497844671) PASS, 365 tests, two camera tests OK; focused Godot camera/album 46891872329 (job 143497845826) PASS, broad regional FAIL; iOS eb908eb hybrid Swift 46892046673 PASS, protocol/renderer PASS but hosted Xcode/cross-repo Raspberry regression 46892046803 FAIL. Promote 031 scoped logic V, not hardware backlight. Add owner scene read observe_camera_status_v1, separate atomic renderer receipt on frame_post_draw, fresh renderer/world/request/deadline validation, no target identity, no automatic replay. Local shared bottom control rectangles for manual/auto/follow/zoom, responsive 44px targets where feasible (incl 480x320 landscape), touch uses existing mouse emulation and consumed before feeding. New tests pending; no physical proof. iOS client integration separately. Totals {"V":11,"P":21,"I":7,"O":1}, groups 75/85/60/65, weighted 71.25%, verified 11/40. Original 40 unchanged.

Batch 07: fe6cfd3 Python 46893085747 job 143502118584 PASS (366 tests, rendered receipt test OK), Godot 46893085866 parse PASS but OBSERVE focused FAIL; raw job log unavailable (404) at review. Inward integer toolbar geometry and explicit safe-HUD rejection address suspected floating edge error; root cause not confirmed. New map button and local read-only 12x8 display distribution, outside-margin separate count, camera footprint and map jump; map-mode clicks consumed before feeding except pairing/reset controls. Add focused paired actual engine trajectory from same snapshot with 600 ticks (breeding/migration disabled to avoid unrelated UUID randomness), observation event listener/mode changes/distribution versus no observation; compare resident data, RNG, life, ecology and graph consistency. New tests pending, no promotion to verified. iOS fbac028 queued, no new iOS change. Totals {"V":11,"P":18,"I":10,"O":1}, groups 90/85/60/65, weighted 75%, verified 11/40. 040 still needs actual hardware. No change to ADAPTATION or original 40 tasks.