# SCALE-041–060: founder planning, capacity and evidence
## Release constraints
Current production capacity 100 resident slots (individuals plus stock proxies); recommended future initial 200 real individuals is not certified. New initialization requests reserve 20 slots, max 80 initial slots. No clamping; a count above capacity, below catalog baseline or outside conservative composition budget is blocked. Legacy config without initialCount retains exact old preset. Capacity status reports recorded initial count, or zero for unknown legacy history.
## Implementation
- 041–044: negotiated initialCount, shared deterministic catalog-relative composition, existing biome/thermal/surface/layer validation, no increase to non-allowlisted species. Count limits and expansion policy are provisional game parameters, not calibrated field biology.
- 045: original species-aware sex/parentage rules remain; explicit initialization varies adult founder age deterministically before native registration, except sex-changing and northern shrimp species. No new forced mating.
- 046: baseline, count limit, reserves, individual/proxy distinction and explicit resource-budget refusal. This is a conservative count-based estimate, not a physiological resource forecast.
- 047: generation remains unpublished until SQLite initial transaction. Service re-derives exact seed map; failed uncommitted generation resets only empty staging world. No new mutation endpoint or reset of an existing world.
- 048–050: iOS protocol negotiated optional initialCount, default suggestion 200, explicit refusal and plan display; existing world expansion guidance uses existing species add operations, no reset or automatic bulk expansion. Not a bulk expansion transaction.
- 051–055: legacy 3600-tick 100-slot Godot baseline remains; standalone 120-tick native-kernel probe at 100/200/300/500/1000, exact row count, finite values, vector high-water, percentile timing. This is NOT real ecosystem/renderer FPS/tick debt evidence. Higher populations still rejected by actual production gates.
- 056: existing capacity reservation/atomic death tests remain; full high-churn 200+ ecosystem not yet accepted.
- 057–058: read-only physical health/RSS sampler and duration/gap/restart/error report; no 72-hour/7-day run executed by this patch.
- 059: existing 7/30-day scientific soak is authoritative; no scientific acceptance inferred from native pressure.
- 060: release matrix below is fail-closed; no device-specific increase until measured physical and scientific gates pass.
## Capacity matrix
| target | release status | evidence required |
| --- | --- | --- |
| 100 slots | existing release ceiling, not new certification | comparable 3600-tick baseline, full native/reference |
| 200 real individuals | blocked | real population plus birth reserve and proxies, Pi 4B 2GB display/quality, 72h and 7d physical, 7/30d science |
| 300 | exploration only | no overrun or silent loss, full resource/identity accounting |
| 500 | exploration only | actual device/quality configuration and complete gates |
| 1000 | numerical exploration only | no production claim |
## Physical execution (explicit on target)
```bash
python3 tools/scale_physical_soak.py collect --health /actual/runtime/health.json --output scale-72h.jsonl --hours 72 --revision "$(git rev-parse HEAD)"
python3 tools/scale_physical_soak.py summarize scale-72h.jsonl
```
Use a separate file for 168 hours. The sampler is foreground, read-only and does not control the service. Summary is evidence, not automatic approval. Existing scientific workflow and source hashes must accompany results.

## Batch 1 execution evidence (local x86_64, not Raspberry Pi)
Exact C++ source blob df7cfd9462f1d12d2738b918f80be9bf7ab44075; motion header 211535c548746463b955f669de231cdbabfc9b29; limits 4ec578167b031ee70376321090747b7d271f9cad. Compiled optimized C++17 and ASan/UBSan. All five native row counts completed 120 ticks with finite output, unchanged row counts and stable vector high-water; sanitizer run passed. Optimized run:

| rows | p50 us | p95 us | max us | vector bytes |
|---:|---:|---:|---:|---:|
|100|39|83|178|9720|
|200|149|251|459|19440|
|300|359|493|631|26640|
|500|1202|1632|3136|53280|
|1000|4774|5233|5521|66600|

The first planner unittest run passed 2/2 on exact planner/policy/test blobs and the 15 catalog seedPopulation projections (not the complete catalog loader). The second patch adds explicit requested worldCapacity, refuses any runtime ceiling other than 100, and exposes per-biome maximum feasible initial count. Added 80+20 reservation churn fixture: 5 cycles, 100 births and deaths, 180 lineage records, strict six-pool gate after each cycle; not executed without Godot. Capacity matrix is machine-readable but cannot auto-authorize release. Godot, Xcode, ARM64, 72h/7d physical and 7/30d scientific gates remain unexecuted. No manual Actions/OTA dispatch.

Final planner revision rerun: 2/2 PASS on blobs 615effbfec5bfd8afedebb1d942b7995218c11ab (planner) and 18d9a2f960c65e55a24e73b161b3307ec1eb812c (test), policy 50411b4c527cb441300c85077743ce3e3f43a952 and capacity contract a53fc13013fcf46786cf3427c04e6eec469fc4c9, with the 15 exact seed maps projected from the catalog. Requested capacity other than 100 refuses; feasible initial count ranges 24–80 across the 15 presets (not a real ocean capacity measurement). iOS preview offers one explicit use-supported-count action; it cannot silently alter the request. Old-world guidance remains single-species additions, not a new batch mutation. Added synthetic-duration sampler summary tests; these never constitute physical evidence.

## Batch 2: durable bounded multi-species expansion
Added population_expand_v1, one explicit 1–12-slot batch, reviewed bundled species only, strict habitat even in fantasy mode, minimum 20 empty/unreserved slots after expansion. Candidate uses shared recruitment-index forecast with stock floor, current individual demand and existing reservation demand; no repeated stock allocation, no real-world daily ration claim. Native body additions are existing founder imports and use existing ledger. Existing persistence candidate, SQLite commit, world context, revision, owner-scoped UUID receipt and no automatic replay remain the transaction boundary. Direct live mutation is not routed to the expansion method. Founder age diversity now spans four adult cohorts bounded below elder threshold; dependent juvenile cohorts remain unimplemented. No production capacity increase.

Added isolated full-world pressure runner: git archive of exact revision, disposable copy with synchronized GDScript/Python/C++ test ceilings, 100/200/300/500/1000 initial real individuals, no stock proxies, no external world root, optional freshly built native module, 3600-tick default, six-pool/identity/death/reservation assertions, timing and Godot memory. Test-only limits are 120/220/320/520/1000 respectively; 1000 is numerical ceiling and has no reserve. This is a synthetic closed ecology benchmark, not a scientifically reviewed biome or render benchmark. Example: python3 tools/scale_isolated_world.py --godot /path/to/Godot --population 200 --backend reference --output scale-200-reference.log. Use native explicitly to build a separate test module. No Godot execution available locally; no expanded capacity authorization. Expansion transaction tests and receipt validation added to existing runtime suite. Physical sampler now requires actual individual/proxy counts from the same region status sample; mismatched asynchronous publication fails closed.

Second-pass refinements: selected independent post-metamorphosis taxa can have subadult and elder founders (first two remain adult; no fabricated parents); explicit founder body mass and growth target are initialized consistently from stage/age. Exact publication-level real/proxy counts feed physical soak reports. Batch expansion requires owner-bound world context, validated unique durable receipts, and an actual strict six-pool check before publishing. Optional --science-days 7 or 30 uses existing accelerated resilience cadence with exact synthetic opening cohorts and strict six-pool checks; it is not a reviewed biome scientific certification. Physical summary rejects invalid/mismatched population and nonfinite metrics. No changes to production admission constants.

Batch 2 local execution: 4/4 Python tests PASS (isolated capacity edits for five targets, invalid target, synthetic 72h/168h summary, gap/restart/stale sampling). Exact blobs verified: tools/scale_isolated_world.py 69731dad7c1b2640e5a1d41768cb69a5d4a5e3a0; tests/test_scale_isolated_world.py 83de761a8897dd9aee28bcb704a37ee2a33d11b9; tools/scale_physical_soak.py bb56487c722e76a8d61927d5548ea09975ec13dd; tests/test_scale_physical_soak.py 4d74ac499b638bd79ba824ad19e6bb72b36428d1. Tests exercised the helper and summary only, not subprocess Godot execution or actual durations. Legacy founder stage selection preserved for old configs. iOS wire regression added, no Xcode execution. Remaining: actual Godot dual-backend stress, real graphical 200+ and physical Pi 4B 2GB soak, reviewed biome 7/30-day science, full initialization resource projection/calibration and formal dynamic capacity. No manual Actions or OTA dispatch.
