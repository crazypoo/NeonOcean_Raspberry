# NEON-OBSERVE-001–040 progress — initial implementation
Original scope: creature observation, life archives and nature education. Exactly 40 tasks, four groups. No expanded task numbers. I = implementation candidate, P = partial, O = open, V = verified. Score V/I=1, P=.5, O=0; V only after actual acceptance. Existing features are not blanket acceptance. Initial code not yet executed in CI. Dual-client status depends on iOS main integration.

| ID | Original task | State | Evidence / remaining |
|---|---|---|---|
| 001 | Manual/follow/auto mode state machine | I | Render-only state, modified shortcuts; CI pending |
| 002 | UUID tracking | I | Identity-based target, same-name fixture |
| 003 | Camera easing and bounds | I | Bounded easing and existing viewport clamp |
| 004 | Cross-region continuous following | P | Continuous world coordinates; actual regional transition pending |
| 005 | Target departure/death exit | I | Explicit death versus unavailable, no invented death |
| 006 | Ocean overview visible/all | P | Counts only; map UI pending |
| 007 | Location jump without teleporting creature | P | Existing render-only position movement; map jump UI pending |
| 008 | Species filter only observation list | O | Dedicated filter UI pending |
| 009 | iOS follow command capability/role | O | Readback only, no remote control enabled |
| 010 | Same-seed ecology event parity | P | Input roster immutable unit test; full paired trajectory pending |
| 011 | Director event allowlist | I | Consumes actual visible committed event notices |
| 012 | Event score | I | Fixed documented birth/arrival/brood/courtship/mutation/claim priorities |
| 013 | Shot cooldown | I | 8s cooldown, 5s hold, 3s candidate expiry |
| 014 | Manual priority | I | Direct camera operation cancels follow/director |
| 015 | Child display filtering only | P | Existing scene event visibility and conservative allowlist; child UI pending |
| 016 | Local screenshot opt-in and disk budget | I | Explicit Shift+F10 local still, gated scope/pairing/pressure/readback/cooldown; hard count and file caps |
| 017 | Screenshot/time/UUID association | I | Frame scope, camera target UUID, wall timestamp, life clock and director kind, no fabricated sighting |
| 018 | Album thumbnails off render thread | P | Worker JPEG and thumbnail creation; graphical album browser pending |
| 019 | Review recorded event sequences | P | Actual still metadata and retained event review; unified chronological album UI pending |
| 020 | No recording fallback | I | Event-only fallback via retained archive, no image dependency |
| 021 | Real age/size/state growth timeline | P | Current committed age/health/stage/growth and milestone events; no repeated numeric samples |
| 022 | Learning experience committed summaries | P | Committed rest/courtship/milestone event summaries; actual cognition learning history pending |
| 023 | Migration history separate position/ownership | P | Migration endpoint flags and committed removal time; no full route history |
| 024 | Incremental family view reuse lineage | P | Existing lineage APIs; incremental history UI pending |
| 025 | Traceable behavior explanations | P | Fixed event kinds and simulation labels; no unrecorded causal claims |
| 026 | Science links distinguish model | P | Reuse existing independent science pages alongside explicitly labeled simulated archive |
| 027 | Day/week/month with timezone/sim clock | O | Pending |
| 028 | End of life archival | I | Death and removal distinct, retained age at death and event-only archive |
| 029 | History pagination/search | P | Bounded latest 12 subject events and retained count; pagination/search pending |
| 030 | iOS child-readable privacy-safe content | P | Child-safe event codes and localized iOS presentation candidate |
| 031 | Night brightness independent ecology clock | O | Pending |
| 032 | Screen suspend/resume ecology continues | P | Existing display suspend path; OBSERVE regression pending |
| 033 | Accessibility labels | P | iOS status labels candidate; full observation accessibility pending |
| 034 | Font/touch small-screen | O | Pending |
| 035 | Local history quota/cleanup | P | 64-entry hard admission quota; explicit deletion, abandoned staging maintenance pending |
| 036 | Optional export no automatic upload | I | Explicit local per-entry export CLI, no automatic network path |
| 037 | Delete album not ecology facts | I | Exact album-only confirmed delete CLI; tests preserve unrelated SQLite file |
| 038 | Multiuser presentation privacy | P | No partner identity or raw event text in archive; authenticated existing individual query |
| 039 | Long-run observation budget | P | Single slot, 5s cooldown, readback guard and worker encoding; physical budget pending |
| 040 | Physical education iOS 17+ small/large screen | O | Pending actual devices |

Totals: 14 I, 20 P, 6 O, 0 V; weighted implementation index 60% (24/40), verified 0/40. Recheck counts mechanically when changing this table. Scope: local Shift+F12 follow nearest camera center, Shift+F11 automatic, Shift+Home manual; existing F12/Home/arrows manual override. No direct ecology writes, new permissions or raw private target data. No screenshot, history archive, night schedule, remote follow or real-device claim. Existing ADAPTATION statuses unchanged.


Batch 02: Batch 01 Raspberry Python 46887536660 PASS; Reference broad in progress at review; iOS hybrid Swift policy 46887642207 PASS, cross-platform 46887641993 FAIL (Raspberry catalogue validation and Xcode evidence script assertion; protocol/renderer step PASS). Add optional observeV1 to existing authenticated individual and lineage record, pin committed SQLite head before reading existing bounded outbox, subject filter and 12 safe kinds-only rows, current age/stage/health/growth projection, explicit living/deceased/migrated/removed/unknown and missing history disclosure. No fabricated longitudinal numeric samples, no raw event payload or partner ID. Tests actual SQLite outbox insert/read, cutoff/privacy/death/migration/censoring; fix camera count after zoom. New code pending execution and matching iOS main. No screenshot or remote action yet. Original 40 items retained. Totals {"I":10,"P":18,"O":12}; 47.5% weighted, 0 verified.

Batch 03: Batch 02 Python 46888529940 PASS, raw 4 observe_archive tests OK, 358 total. Reference 46888529966 job 143486017532 parse, focused ADAPTATION/SQLite PASS, broad regional matrix FAIL before display test. iOS latest 4b0da40 regression running at review. Add separate existing-workflow OBSERVE focused gate before broad tests. Local manual Shift+F10 screenshot when fresh managed scope and safe frame; no auto recording or remote command, single worker, 5s cooldown, 2s request expiry, readback drops over 100ms, resize <=768x432 JPEG and <=192x108 thumbnail, max 64 folders (including abandoned staging), 1MiB+128KiB+4KiB per newly created entry, refuse rather than auto-evict. Frame metadata associates camera context (not proof target visible), simulation clock and wall time. No raw pairing/debug capture permitted, no metadata exposed via world list. Default user://observe-album, local CLI tools.observe_album list/export/delete --confirm, explicit user-specified root if different; graphical gallery, staged crash cleanup, physical capture and target device performance remain open. New tests pending. No iOS code change this batch. Totals {"I":14,"P":20,"O":6}, group percentages 60/85/50/45, weighted 60%, verified 0/40. No change to ADAPTATION or scope.
