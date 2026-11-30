# NEON-MASTER-071–080 acceptance ledger

Date: 2026-11-30. This is an implementation/evidence index, not a PASS certificate. All physical and CI execution outcomes remain unverified until actual logs are attached. The five-pool ledger remains authoritative.

| ID | Implementation SHA | Status | Evidence still required |
|---|---|---|---|
| 071 | 3cb5a7a057474c5ffbe4b6f55b387dfb1b2df61d | implementing | Actual board, OS, screen/resolution, temperature, FPS, memory, SD write and external power meter baseline; no support claims for untested boards |
| 072 | d276044f8bf6af56713f8dd353f6f83163b815b6 | implementing | Both backends under throttling; monotonic elapsed/debt/completed/drop accounting, pause semantics and persistence cadence |
| 073 | 9c97897e858eebf19ec32e2adc1e5325963f1171 | implementing | Before/after 100-resident timing, seeded parity; stock-pressure and neighborhood profiling remain open |
| 074 | d276044f8bf6af56713f8dd353f6f83163b815b6 | implementing | 100 residents, signed custom assets, atlas/resolution changes, thermal and low-memory soak |
| 075 | 3f30c677b766333090820f30a46c4ef47be30503 / f0976c668468c634e6dc20c506cc25a1e808296e | implementing | Test redaction and diagnostic bounds; iOS export and scoped log rotation remain open |
| 076 | 98c6428a36b6daf5e69a241443eb19fccb5e735b / iOS 342e7e43c73eb18a1ad92536c1623ece0b997daf | implementing | ARM64, Python, Godot, Foundation, full Xcode Debug/Release and hosted XCTest actual run links; expand uncovered tests |
| 077 | 46675b984f258adeccc7db7c4d5db74deef0d34a | implementing | 15x3 duplicate seeded smoke; separately 72h and 7d physical and long simulation evidence; no demand for guaranteed survival |
| 078 | 3cb5a7a057474c5ffbe4b6f55b387dfb1b2df61d | blocked | Real iPhone and Pi execution per matrix below |
| 079 | 8a7340c8b100ecd005fe626d5aa89021b73ee070 | implementing | Signed candidate run, exact artifact hash, actual physical evidence, compatibility, backup/rollback, CI; gate itself must be exercised |
| 080 | this file | implementing | Archive actual logs and review outcomes, update each status independently |

## Evidence commands (not executed by author)
- Pi: `python3 -m unittest discover -s tests -v`; use the master runtime regression workflow for ARM64 native and both simulation backends.
- Seeded smoke: `godot --headless --path godot --script res://tests/master_regional_matrix.gd -- --ticks=300`. This runs duplicate 45-case samples, not a physical soak or proof of cross-backend equivalence.
- On physical Pi, set the actual aquarium runtime directory and active world root in the environment. Run `python3 -m tools.master_hardware_sample --hours 72 --interval 60 --output pi-72h.jsonl`; repeat with 168 hours. External power readings, display mode, fan, supply and SD type must be recorded separately. Never collect against production data without a verified backup.
- iOS: `bash Scripts/validate_protocols.sh` and `NEONEOCEAN_TEST_DESTINATION='platform=iOS Simulator,id=<actual UUID>' bash Scripts/validate_preflight.sh`. Full Xcode CI uploads xcresult, not a substitute for physical hardware.
- Candidate: manually dispatch the signed software workflow with a new candidate tag. It creates only an artifact, not a release.

## Real device test matrix (all NOT RUN)

| Scenario | Required observable result |
|---|---|
| Fresh install and pairing | Owner consent; no unauthorized writes; new world only after confirmed setup |
| Household member | Correct role limits; revoked credentials rejected |
| BLE-only and hybrid Wi-Fi | Correct proximity feeding; no replay on disconnect |
| Switch worlds with pending request | No write or stale cache in wrong world |
| Resource creation/install | Signature, admission, capacity, replay and rollback |
| Offline and restart | Durable UUID, snapshot and settings preserved |
| Power loss and low disk | No corrupt acknowledged writes; restore from verified backup |
| Temperature and memory pressure | Bounded queues, no silent time jump, no unbounded growth |
| Signed candidate OTA | Verified exact artifact, trial snapshot, independent all-world rollback |
| Old/new app and firmware | Capability fences and safe read compatibility |
| 72-hour and 7-day soak | Sample completeness, resets, clocks, resources, residuals and recovery reviewed |

Record source SHA, iOS SHA, candidate run ID, signed artifact SHA256, actual board/model, OS, test build, environment, UTC range, actual commands, outcome, sanitized logs and reviewer. No secrets, identifiers, Wi-Fi credentials or child data in public reports.

Stable publication now requires reviewed evidence in the explicit release request and downloads/verifies the same successful candidate artifact. The reviewed-pass fields are human attestations; their presence alone does not independently prove physical execution. Do not populate them until verified. Existing stable release is untouched.

## Follow-up implementation (2026-11-30)

| ID | New evidence / implementation | Remaining acceptance |
|---|---|---|
| 071 | 73685ab: sample through requested terminal duration | Real board baseline, display and power evidence |
| 072 | 5b71d11: pre-bootstrap time separated from performance loss | Godot clock and pressure regression |
| 073 | b814e0f: per-pass food options and pressure weights reused | Neighbor profiling and measured before/after native parity |
| 074 | 495b8f3, 73f1db2: cache key fence, frame wrap, 100-resident queue test | Godot and GPU/physical stress |
| 075 | 5b99c38, 7a92d94, 40d28b2, 7c7972b: legacy diagnostic allowlist; iOS f75fc9e, a770afd, 9a2cc55 and localizations: redacted report and XCTest | Isolated Python privacy test passed; full service/iOS regression and rotating operational logs pending |
| 076 | Existing CI paths; pin following this ledger revision | Actual Actions results, ARM64 and hosted Xcode |
| 077 | 6816636: five-pool residual enforced independently of six-pool shadow | 45-case matrix results and long/physical soak |
| 078 | No physical evidence obtained | All device scenarios remain not run |
| 079 | 2852ca5: require successful exact-SHA runtime and iOS runs plus their artifacts | Exercise gate with real candidate; private iOS repository may require read-only NEONOCEAN_IOS_EVIDENCE_TOKEN secret |
| 080 | This update | Actual logs and human review for remaining gates |

**Executed evidence:** Linux isolated Python test against exact Git blobs `524c1e8eff71e5b3d08434ca71d2b03227cdfef2` (deployment/diagnostics.py) and `52e626eeab19b1104c913e65fb8254adfcfcd897` (tests/test_master_diagnostics.py). Verified both with git hash-object before executing `python3 -m unittest discover -s tests -v` in a directory containing only those files. Result: 1 test, OK. This is not a full repository test or hardware result.

Stable promotion now additionally requires `runtimeRunId` and `iosRunId`, exact source and iOS SHAs, completed successful workflow runs, and matching provenance artifacts. Physical acceptance remains human-reviewed. No OTA was published; no six-pool authority switch.
