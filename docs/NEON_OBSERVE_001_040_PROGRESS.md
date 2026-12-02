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
| 016 | Local screenshot opt-in and disk budget | O | Pending |
| 017 | Screenshot/time/UUID association | O | Pending |
| 018 | Album thumbnails off render thread | O | Pending |
| 019 | Review recorded event sequences | O | Dedicated review UI pending |
| 020 | No recording fallback | O | Pending |
| 021 | Real age/size/state growth timeline | P | Existing life data; new longitudinal timeline pending |
| 022 | Learning experience committed summaries | O | Pending |
| 023 | Migration history separate position/ownership | O | Pending |
| 024 | Incremental family view reuse lineage | P | Existing lineage APIs; incremental history UI pending |
| 025 | Traceable behavior explanations | O | Pending |
| 026 | Science links distinguish model | P | Existing scientific pages; observation integration pending |
| 027 | Day/week/month with timezone/sim clock | O | Pending |
| 028 | End of life archival | P | Existing retained lineage; end archive UI pending |
| 029 | History pagination/search | P | Existing bounded event API; integrated history search pending |
| 030 | iOS child-readable privacy-safe content | P | Observation status readback candidate; child archive pending |
| 031 | Night brightness independent ecology clock | O | Pending |
| 032 | Screen suspend/resume ecology continues | P | Existing display suspend path; OBSERVE regression pending |
| 033 | Accessibility labels | P | iOS status labels candidate; full observation accessibility pending |
| 034 | Font/touch small-screen | O | Pending |
| 035 | Local history quota/cleanup | O | Pending |
| 036 | Optional export no automatic upload | O | Pending |
| 037 | Delete album not ecology facts | O | Pending |
| 038 | Multiuser presentation privacy | P | Scoped readback redacts UUID and raw data; role-controlled actions pending |
| 039 | Long-run observation budget | P | 10Hz bounded read-only sampling; actual performance evidence pending |
| 040 | Physical education iOS 17+ small/large screen | O | Pending actual devices |

Totals: 8 I, 15 P, 17 O, 0 V; weighted implementation index 38.75% (15.5/40), verified 0/40. Recheck counts mechanically when changing this table. Scope: local Shift+F12 follow nearest camera center, Shift+F11 automatic, Shift+Home manual; existing F12/Home/arrows manual override. No direct ecology writes, new permissions or raw private target data. No screenshot, history archive, night schedule, remote follow or real-device claim. Existing ADAPTATION statuses unchanged.
