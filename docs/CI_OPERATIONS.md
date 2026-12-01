# NeonOcean CI operations (CI-001–020)

## Lanes
- Python and Godot: full existing suites on pushes and PRs; README/docs-only pushes skip routine jobs. PR checks are not narrowed.
- Native: both hosted architectures remain automatic. Only an explicit main-branch dispatch can select a trusted dedicated ARM64 runner labelled self-hosted, linux, ARM64, neonocean-ci. Use a clean, isolated runner with no deployment/signing credentials; never expose it to untrusted PRs. For public repositories, do not register an unrestricted repository runner: require a runner group restricted to the reviewed main-branch workflow and a disposable isolated host, or leave self-hosted disabled. The hosted default remains.
- Food web: conservative dependency coverage; shared pose export retains original purpose and has two-way matrix concurrency.
- Runtime, lifecycle, ecology balance and resilience: independent schedule/dispatch, fixed checkout SHA, unchanged assertions and complete matrices. Manual runs are not superseded by pushes. Runtime remains on hosted ARM64.
- Release: both OTA workflows unchanged. No shared native cache is used by either publishing workflow. Runtime evidence must match the exact reviewed source SHA and original artifact name. A CI-only commit changes the reviewed source SHA under the existing strict release gate: generate fresh candidate and runtime/iOS proof before stable promotion if the earlier candidate is no longer identical.

## Cache and evidence
The upstream Godot 4.3 archive is keyed by architecture and verified against the official release SHA512 sums on every use. Native hosted CI cache is exact source SHA and toolchain/runner image fingerprint, no fallback keys; native tests still execute even on a cache hit. No native cache is restored on self-hosted runners. The workflow-specific scientific assertions are intentionally not deduplicated across independent evidence gates. Shared setup eliminates duplicate downloads and build preparation; shared evidence records source, runner and duration. Existing scientific artifact names remain intact.

## Queue cleanup
Preview on a clean, current main checkout with GitHub CLI authenticated:

    python3 -m tools.ci_queue

Apply only after review (the script requires current main and checks status again):

    python3 -m tools.ci_queue --apply --expected-head "$(git rev-parse HEAD)"

Alternatively use Actions → CI queue maintenance → Run workflow on main, first with apply=false then apply=true. Optional keep_run_ids protects additional runs. Only superseded queued ordinary main push runs are eligible. Running, manual, scheduled, latest-per-workflow, current-SHA, explicit protected IDs, shared poses, all scientific/runtime and release runs are excluded. Historical scientific runs must be reviewed individually; do not cancel active six-pool or release evidence. The daily queue audit separately reports protected scientific/runtime/release queues and warns above 50 runs, and does not mutate the queue. A cancellation request is not a confirmed terminal status.

## Verification
CI configuration audit runs pinned actionlint (workflow schema/expressions) and queue-policy unit tests. Runtime, scientific, native and OTA gates still require actual successful runs; configuration changes are not evidence of passing them. Inspect job summaries for elapsed time, source SHA and cache hit evidence. Queue improvement and build speed must be measured on completed runs, not inferred from cache configuration.
