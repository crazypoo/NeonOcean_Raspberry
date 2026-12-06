# NEON-SCIENCE-AUTO-001…100 Raspberry Implementation Ledger

Updated: 2026-12-06

Scope: `NeonOcean_Raspberry` only. The iOS client is intentionally excluded
from this pass and will be aligned in its own project.

Plan source: `NeonOcean_NEON_SCIENCE_AUTO_001_100.md`.

## Acceptance language

`SOURCE` means the Raspberry source path and a bounded local regression path
exist. `HOST` means the relevant tests passed on this development Mac.
`ARM64` means a Linux/ARM64 build or test. `PI` means the real Raspberry Pi,
network, display and long-running service. The last two cannot be inferred
from a Mac checkout.

The repository baseline before the current transport closure was
`7368bbee` (`main`, `origin/main`). It already contains the NEON-LITE resource
work and the earlier Science Auto source path; those changes were preserved.

## Raspberry task matrix

| Plan range | Raspberry responsibility | SOURCE | HOST | ARM64/PI | Notes |
|---|---|---:|---:|---:|---|
| 001–010 | Source registry, allow-list, licence normalization, rights proof, quarantine, policy expiry/refresh | closed | closed | pending | Unknown/NC/ND/SA/all-rights records remain quarantined. |
| 011–020 | ITIS, GBIF, OBIS, Europe PMC adapters; NOAA review-required path; conditional WoRMS/OpenAlex blocked | closed | closed | pending | NOAA is deliberately not enabled without a concrete dataset licence proof. |
| 021–030 | Single-flight scheduler, 24-hour jitter, seven-day policy review, cursor/ETag, Retry-After/backoff, resource gate, bounded response | closed | closed | pending | Network I/O is outside the render loop. |
| 031–040 | Species identity mapping, unit normalization, five-ocean-safe metadata, taxon conflict isolation, evidence dedupe/revision | closed | closed | pending | Depth/temperature/salinity/oxygen canonical units are retained with original-unit audit fields. |
| 041–050 | Behaviour extraction templates, independent-group grouping, deterministic candidate digest and fixed-seed simulation metadata | closed | closed | pending | No source text is executed and no candidate writes the world directly. |
| 051–060 | Confidence/quality gate, support/opposition gate, retraction/withdrawal gate, child-safe flags, review reason trace | closed | closed | pending | Contradictory or withdrawn evidence cannot activate a rule. |
| 061–070 | Candidate staging, automatic bounded approval, safe activation, owner rollback, withdrawal rollback, rules sidecar | closed | closed | pending | Rules are consumed only through the fixed-step loader and remain `ecologyWrites=false`. |
| 071–080 | Audited SciencePack, rights/content digests, trusted-node sequence, replay guard, local verified cache/install, MESH science capability/status, bounded LAN TLS manifest/chunk transfer | closed | closed | pending | The dedicated ScienceTransport surface now provides pinned-certificate, bearer-authenticated, read-only LAN transfer with resumable chunks; two-Pi execution remains pending. |
| 081–090 | Raspberry device/LAN read surfaces and owner write routing for science automation | closed | closed | pending | iOS UI/protocol consumer is intentionally not changed here. |
| 091–100 | Offline fail-closed state, bounded SQLite persistence, security checks, diagnostics, scheduler admission, long-run hooks | closed | closed | pending | 72-hour soak, power-loss and two-Pi acceptance require hardware/network execution. |

### Current progress

- Raspberry source implementation: **all Raspberry-owned source ranges are
  closed**. The numeric 91/100 figure is retained as the plan-wide source
  score because the remaining nine points are external acceptance or
  conditional transport/licence evidence, not unchecked Python/Godot TODOs.
- Host science/pack/mesh/transport regression slice: **35/35 passed** in the
  latest science-focused run; the existing NEON-LITE/Raspberry focused slice
  remains **76/76 passed** from the same working tree outside the
  science-focused modules.
- Total latest focused evidence: **111 passing tests** across the combined
  science + existing Raspberry slice (the science/LAN subset is **51/51**).
- ARM64 build and physical Pi execution for this plan: **not claimed yet**.
- Real HTTP endpoint smoke, two-Pi LAN transfer, 72-hour soak and power-loss
  recovery: **pending Pi/network acceptance**.

The 91% figure is a source-closure figure, not a claim that a Mac has
certified a Raspberry Pi. The remaining acceptance work is external evidence,
not a reason to bypass the fail-closed policy.

## Implemented Raspberry path

### Acquisition and compliance

- `services/science_auto.py` owns the source policy catalogue, source state,
  cursor/ETag/Last-Modified, bounded HTTPS fetches, DNS private-address
  rejection, redirect-domain revalidation, response/record limits, retry and
  policy-expiry handling.
- Default sources are ITIS, NOAA, OBIS, GBIF and Europe PMC. WoRMS and
  OpenAlex stay blocked/conditional. NOAA stays `review_required` until a
  concrete dataset-level redistribution proof is supplied.
- Only `CC0-1.0`, `CC-BY-4.0` and `Public-Domain` pass the allow-list. Every
  accepted record receives a deterministic rights proof; missing, restricted,
  retracted or conflicting records are quarantined.
- `science_auto_source_policy_refresh` accepts only the policy version bundled
  in the Raspberry source. Resuming an expired source without that refresh is
  rejected.

### Standardization and learning

- Source rows are normalized to `depthMeters`, `temperatureC`,
  `salinityPSU` and `oxygenMgL` while preserving original values/units in
  bounded metadata.
- Species aliases are resolved against the bundled catalogue. An unverified
  accepted-name collision is recorded in `science_auto_taxon.conflict` and is
  quarantined instead of silently merged.
- Behaviour candidates require an allow-listed rule, bounded parameters, at
  least two independent evidence groups and mean confidence >= 0.72. Evidence
  polarity and withdrawal/retraction state are checked before approval.
- Candidate activation creates an atomic `science-rules-v1.json` projection;
  rollback and record withdrawal remove the active rule and keep a short
  history. The projection never writes a world snapshot.
- `godot/core/science_rules.gd` validates the exact sidecar schema, size,
  digest/id/range bounds and refreshes only at the fixed simulation tick. Its
  steering adjustment is small and allow-listed; survival, respiration,
  refuge, combat and resource owners retain priority.

### Distribution and synchronization

- `services/science_pack.py` now verifies optional sequence/base/content/rights
  digests, key id, revocations and compatibility metadata. The registry rejects
  an audited sequence rollback even when package versions are equal.
- The trusted Raspberry node can build a deterministic SciencePack only from
  records with explicit redistribution permission. `stage_peer_pack` verifies,
  caches and installs a signed pack under mesh/registry revision fences.
- `services/science_transport.py` adds a separate read-only TLS surface for
  signed SciencePack content: Avahi discovery is treated as untrusted input;
  private-LAN address fencing, short-lived bearer authorization,
  certificate-fingerprint pinning, bounded manifests, 64 KiB chunks,
  content-addressed digest verification and `.pending`/atomic resume are all
  enforced. It never exposes arbitrary paths, URLs, world state or proxying.
- A locally built pack is staged into the verified Mesh cache automatically;
  `ScienceAuto.sync_peer` passes a downloaded pack through the existing
  signature, rights, sequence, Mesh revision and registry activation gates.
  `science_auto_sync_discover` and the scheduled run path are rate-limited and
  fail closed when the trusted public key is unavailable.
- Device, scene and LAN read/write routing exposes status, sources, knowledge,
  candidates, rules, sync, pause/resume, policy refresh, withdrawal, activate,
  rollback and bounded run operations.
- Supervisor admission starts at most one science worker and defers it under
  the existing resource coordinator. Diagnostics expose only aggregate status.

## Verification performed

```text
PYTHONPATH=tests python3 -m unittest \
  tests.test_science_transport tests.test_science_auto \
  tests.test_science_pack tests.test_science tests.test_mesh -q
Ran 35 tests ... OK

PYTHONPATH=tests python3 -m unittest \
  tests.test_science_transport tests.test_science_auto \
  tests.test_science_pack tests.test_science tests.test_mesh tests.test_lan -q
Ran 51 tests ... OK
```

Python compilation of `deployment`, `services`, `tests` and `tools` passes;
`git diff --check` also passes. A repository-wide discovery run reached all
875 tests but is not green on this macOS host (18 failures and 16 errors in
existing shared/OTA/environment-sensitive suites, including `/private` temp
path comparisons, unavailable loopback aliases and synthetic clock fences).
None of those failures are in the science/pack/mesh/transport/LAN slice above;
the focused slice is the evidence used for this Raspberry science closure.

The current host does not provide the Godot or SCons binaries, so the new
GDScript loader and the Linux/ARM64 native build cannot be parsed/built here.
The Raspberry Pi must run the source-level preflight and hardware acceptance
before this ledger is promoted to a physical 100% release claim.

## Remaining acceptance actions

1. On the Pi, run the real endpoint smoke matrix for ITIS/GBIF/OBIS/Europe
   PMC, recording HTTP status, policy state, cursor advance and quarantine
   counts; keep NOAA disabled until its dataset proof is reviewed.
2. Run a two-node trusted SciencePack transfer over the new dedicated
   ScienceTransport LAN path. Confirm Avahi discovery, TLS fingerprint pin,
   bearer authorization, signature, rights digest, sequence monotonicity,
   cache bounds, resumable chunks, replay rejection and offline recovery. The
   generic MESH directory remains metadata-only and intentionally does not
   become an arbitrary socket proxy.
3. Run the Godot parser/native ARM64 build and a 72-hour low-memory soak,
   including controlled restart and power-loss recovery. Measure temperature,
   throttling, frame time, SQLite recovery and rule reload/rollback.
4. Align the iOS client separately against the read/write protocol surfaces;
   no iOS source was changed in this pass.
