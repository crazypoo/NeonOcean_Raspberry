# SHARED laboratory transport (not production sharing)
This is an isolated Python peer service, not part of the aquarium supervisor, and has no access to world saves or resource mutation. Do not expose it to the Internet. Run under the ordinary desktop user. Use two test devices on an explicitly configured private IPv4 subnet, with OpenSSL 3 and optional avahi-utils. Do not copy private identity files.

1. On each device, use a new private identity root outside the repository:
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" identity
   Exchange only the reported public PEM certificate over a separately trusted channel. Verify each device fingerprint out of band before supplying its certificate to the other device. On a Pi the identity namespace is tied to the board serial; the raw serial is never published. On a non-Pi lab host use a distinct root per peer.
2. Create a laboratory descriptor JSON on each device. The following values are a fixture, NOT automatically measured runtime versions:
       {"ocean":"atlantic","biome":"atlantic_shelf","engine":"lab","ledger":"lab","resourceDigest":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","mode":"pet","clockRatio":1}
3. Example syntax (replace address, subnet, port, certificate and descriptor paths with actual test values):
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" serve --network 192.168.1.0/24 --address 192.168.1.10 --port 18543 --cert /path/to/peer-public.pem --descriptor /path/to/lab.json --advertise
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" discover --network 192.168.1.0/24
       python3 -m services.shared_peer --root "$HOME/.local/share/neonocean-shared-lab" probe --network 192.168.1.0/24 --address 192.168.1.10 --port 18543 --cert /path/to/peer-public.pem --descriptor /path/to/lab.json
4. Test the wrong certificate, different ocean, duplicate/reordered heartbeat, disconnect and restart. Stop the lab listener with Ctrl+C. A successful probe verifies only guest handshake/descriptor/heartbeat, not remote creature rendering, automatic joining, ecological conservation, or genuine deployed descriptor correctness.

Regression command:
       python3 -m unittest discover -s tests -p 'test_shared*.py' -v

The intended default-on compatible-device product behavior remains a future milestone. Lab mode is intentionally not automatically launched by the supervisor. Trust provisioning, verified current runtime descriptor projection, actual mDNS discovery, production TLS session lifecycle, and physical two-device acceptance remain necessary. There is no mobile shared management UI or cross-device ecology writer in this milestone.


## Autonomous observation manager (batch 03)

The new experimental manager uses the active durable snapshot rather than the
manual fixture descriptor. It requires an explicit owner-only (0600) JSON
policy with exactly these keys: enabled (Boolean), address (the actual local
IPv4), network (the actual RFC1918 CIDR), port (integer), certificates (a list
of 1–4 independently verified peer public PEM strings, not file paths). Never
put private keys in this policy. Keep the policy outside the repository.
Use atomic file replacement when changing it; set enabled=false to stop.
Only pretrusted devices can connect automatically; unknown LAN devices are
not automatically trusted. Do not use the public Internet.

    python3 -m services.shared_auto --root "$HOME/.local/share/neonocean-shared-lab" --policy /path/to/private-policy.json --master /path/to/actual/world-master --repo /path/to/running/checkout

Use the exact active world master and the checkout matching the renderer;
do not guess paths or use a live database from a different version. The
manager is a separate foreground process, NOT an installed supervisor
component. It checks the current active world scope, a valid unrecovered
head saved within 120 seconds, committed mode and time scale, calibrated
ledger model and hashes of selected bundled catalogs/installed definitions.
Legacy/uninitialized, stale or incompatible snapshots close the service.
The catalog fingerprint is not a whole-build or complete asset attestation.
It does not expose world IDs or serial numbers over mDNS. JSON output is
a local diagnostic; a zero member count is not a merged ocean.

The lower authenticated device fingerprint initiates each connection; the
higher accepts. Bounded discovery, TLS, heartbeat and live policy refresh
run without the phone. Turning off the policy or changing scope/descriptor
closes the experimental connections at the next successful policy check,
not a guaranteed instantaneous hard deadline. Ctrl+C stops the manager.
There is no remote creature projection, real migration, resource transfer,
distributed coordinator authority or production default-on integration yet.

The independent shared_topology module is an observation coordinate model:
stable region IDs, deterministic ordering, adjacent edges, viewport queries,
declared capacity sums, and coordinator *candidate* only. It is not a
consensus protocol, negotiated physical screen layout, authoritative pool
ownership assignment, or migration permission. All edges deny migration.

Run the focused regressions from the same checkout:
    python3 -m unittest discover -s tests -p 'test_shared*.py' -v

Actual mDNS, TLS, disconnect, policy revocation, two-/three-device operation,
and the real committed-snapshot adapter must be tested before production
integration. No test results are implied by this runbook.


## Batch 04 — authenticated observation projections and mobile status

The autonomous manager now offers optional signed `projection_v1`. Older
observe-only peers negotiate the previous capability; projection is also
omitted if the negotiated frame limit is below 4096 bytes. New peers exchange
bounded full committed samples on the existing sequenced heartbeat: up to
8 individually represented residents per remote peer, 32 overall. Source
owner fingerprint, activation token, snapshot revision and UUID fence
each sample. The source remains authoritative; no creature, resource,
health or genetics writes are accepted. These are low-frequency committed
positions, not real-time motion or delta packets. Each projection expires
after 5 seconds without a fresh accepted heartbeat. Repeated snapshot IDs
must carry identical samples. Regional topology includes direct authenticated
peers with unexpired projection frames only; not a consensus membership view.

Optional `--runtime "$RUNTIME"` publishes a private atomic same-user
mailbox to the actual supervisor runtime directory (must be owned 0700).
The manager checks the scope; the paired device status query rejects files
from another activation or older than six seconds. The diagnostic stdout
and paired phone return only summary counts, compatibility and derived
region IDs, not session tokens, peer keys or individual UUIDs.
The iOS Marine Life page exposes a shared status snapshot and manual refresh
when the device advertises `shared_status_v1`. It is not a live membership
monitor and has no sharing write controls. Unavailable/stale status fails
closed.

The mailbox is not yet connected to the Godot renderer or existing visitor
pool; no remote fish appear on the aquarium display from this change.
No actual automatic production join, screen splicing, transfer of ecological
authority or OTA release. Test the optional capability downgrade, actual
two-/three-device frames, stale/duplicate revision rejection, disconnect
expiry and mobile query on both BLE and LAN before production use.
Regression candidates: tests/test_shared_projection.py and iOS
NODeviceContractTests. Run the existing focused unittest command above.


## Batch 05 — independent render adapter and offline intent journal

On the experimental manager with --runtime set to the active private
renderer runtime, Shift+F6 toggles a small, symbolic remote observation
panel. It is off until toggled, not a merged aquarium or continuous screen.
The render owner has its own VisitorCapacity pool, never sim.creatures or
the simulation's visitor pool. Each accepted complete mailbox is fenced by
world activation, publication time, manager epoch, per-peer session,
revision and heartbeat sequence. The remaining authenticated lease is
reduced by mailbox age; rereading a publication does not renew it.
Interpolation is 750ms between samples, no extrapolation and snap for
displacements over 320 logical pixels. Suppress/clear on pairing, thermal
or memory pressure, world switch, child mode, album or capture, and
consume taps on the panel rather than feeding. The small panel is a local
presentation experiment and has no ecological ownership.

The standalone shared_transaction.Journal is an OFFLINE intent ledger.
It records canonical migration intent hashes, source prepare signature,
target prepared signature, source commit or abort signature, and bounds
unresolved records to 32 and total records to 4096. Every record remains
applied=false. No production transport exposes its operations. No
reservation or transfer is performed against the actual world database;
no automatic timeout abort, eviction of ambiguous decisions, or resource
mutation. A COMMIT journal entry remains unresolved until a future
authoritative apply protocol exists. Do not delete the journal to recover
an unresolved transaction. Source and target can compare audited
evidence, but this is not yet distributed reconciliation or atomic
cross-device ecological migration.

Regression candidates:
    python3 -m unittest discover -s tests -p 'test_shared*.py' -v
    godot --headless --path godot --script res://tests/shared_observation_test.gd

Actual runtime compilation, two-device transport/render observation,
same-seed ecology parity, power-loss recovery, authority integration and
physical performance acceptance remain required. No iOS changes or OTA
in this batch.


## Batch 06 — supervisor-managed opt-in observation and recovery preview

The observation worker can now be managed by deployment/supervisor.py.
Keep existing explicit trust policy; do not launch a second manual manager
against the same runtime. Configure NEONOCEAN_SHARED_OBSERVATION=1 and
NEONOCEAN_SHARED_POLICY to the absolute path of the existing private 0600
policy. Optional NEONOCEAN_SHARED_ROOT selects the persistent identity root.
By default this remains disabled. The supervisor starts only when a fresh
engine heartbeat matches the active world and engine PID, with initialized
world, non-headless display, no thermal/memory pressure or display suspend.
The child has a restricted environment (no BLE/OTA secrets), separate process
group and restart cooldown. World handover and supervisor shutdown stop it
and remove its local mailbox. This does not change the ecology's ownership.

The journal exposes evidence(txid) and reconcile(peer,packet) for already
known signed intents only. Reconciliation validates original signatures,
canonical hashes and terminal decision consistency, never creates a new
reservation and never applies a migration. It is still offline, not a
production transaction endpoint. shared_eligibility.preview validates two
committed snapshots and applies a deliberately conservative same-descriptor
policy, including natural mode, open boundary, supported habitat/species,
water quality, unprotected independent adult, active reproduction/territory
and destination capacity/identity checks. candidate=true is not permission:
migrationAllowed and ecologyWrites remain false. This is not the final
cross-biome/depth migration policy or a two-device atomic apply protocol.

Run the focused Python regression command above before use. Supervisor,
Godot and actual network testing remain required. No production default-on,
real ecological transfer, OTA or physical acceptance is implied.


## Batch 07 — actual snapshot transformation and isolated debit/credit rehearsal

The conservative migration preflight now requires recognized structural
mass indices, surface-access habitats and the previously modeled thermal
ranges (orca, blue whale, humpback whale). Only exact compatible descriptors,
natural mode, open boundaries and independent healthy adult founders are
eligible. This is deliberately narrower than the final cross-biome policy.
The pure transform reuses the existing offline same-device migration
algorithm; its original eligibility and storage path are unchanged.

shared_transfer_plan.plan builds validated private snapshot copies,
retains biological UUID, age, genome, health and reserves, verifies source
debit/target credit and digest, gut and body mass conservation, and hashes
both before/after snapshots and regional mass totals into the signed intent
payload. No private full snapshots travel over the guest TLS protocol.

shared_transfer_lab.Lab is a standalone rehearsal database, NOT WorldStore.
Each endpoint uses a separate local key and SQLite database. Prepare records
the exact expected head and proposed snapshot. The target's signed prepared
receipt is required before the source atomically debits its copy and returns
a signed export receipt. The destination verifies export and commit before
atomically crediting its copy and returning a signed import receipt. Source
settlement requires that import receipt. Abort must originate from the source
before debit. Once debited, no timeout abort, recreate or delete is allowed.
Retries replay durable receipts; ambiguous transactions stay reserved.
The lab restricts one unresolved transfer per endpoint, 64 history entries
and 32 MiB of staged snapshot data. It fails closed at capacity without
eviction. It does not defend against restoring/replacing the entire lab DB
or a compromised signing key. Do not use production keys or install this
lab as a service; do not copy full snapshots to untrusted peers.

audit_pair checks exact current lab heads, signatures, compatible phases
and one subject across live copies and in-transit escrow. Digestion reserve,
gut waste and structural mass are counted in transit only until destination
credit. This does not establish conservation of every ecosystem pool, live
cross-device migration, lineage graph transfer, or production power-loss
and backup protection.

    python3 -m unittest discover -s tests -p 'test_shared_transfer_lab.py' -v
    python3 -m unittest discover -s tests -p 'test_world_migration.py' -v

These fixtures use the existing migration test snapshots, not hardware
measurements. Actual execution results must be recorded separately. Production
integration needs an engine reservation/freeze, world snapshot and receipt
atomicity, monotonic activation and restore/rollback fences, trusted
transport and physical two-device acceptance. Do not enable ecology writes.


## Batch 08 — official store maintenance reservation (no export/import)

The new services.shared_world_fence maintenance-only API records a signed
intent's exact local committed snapshot ID/digest, role and intent digest
in the official WorldStore metadata transaction. reserve_active and
cancel_active take the existing master supervisor, manifest and active
world engine locks. The separate maintenance_epoch binds the active
manifest scope and declared owner; it is not a live transport session
epoch. No network command or automatic feature flag can create this
reservation. A caller must provide a locally trusted signed intent and
manifest; the maintenance gate is not migration eligibility or a grant
of ecological write authority.

Normal WorldStore save/reset/repair/restore, same-device migration, managed
world activation, foreground/background supervisor start and shared
observation admission reject an active reservation. A backup containing
the marker is rejected as a restore input. Current stable launcher source
checks all worlds before trial backup and rollback replacement; current
world-set backup/recovery and local checkout switching reject reserved
worlds. An already-installed older stable launcher does NOT gain this
guard from a git pull alone. Do not install or run the reservation API on
production devices until the updated launcher and full regression have
been accepted. No OTA was published.

Only explicit local cancellation against the same unchanged committed
head/digest removes the marker. Cancellation is safe in this version
because no actual export, import, debit or credit can occur. Corrupt or
changed heads retain the fence; do not manually delete metadata. There
is no timeout cancellation, automatic restart of a reserved world or
claim of protection against arbitrary filesystem replacement, old
backups, a cloned device or older executable code. Production cross-device
transactions still require non-rollbackable authority and receipt fences
and actual WorldStore atomic debit/credit integration.

Regression candidates:
    python3 -m unittest discover -s tests -p 'test_shared_world_fence.py' -v
    python3 -m unittest discover -s tests -p 'test_shared*.py' -v
    python3 -m unittest discover -s tests -p 'test_world_migration.py' -v
    godot --headless --path godot --script res://tests/shared_observation_test.gd

The current Godot workflow includes the SHARED suites without adding a
separate workflow. In this development session an isolated SQLite check
of the extracted guard logic passed absent/legacy DB, empty marker table,
valid marker, attached target, malformed marker and explicit marker
removal. This was not execution of the repository suite, actual
reserve_active/cancel_active, signed OTA, hardware or network acceptance.
Full repo clone was unavailable due to DNS resolution and the previous
push workflow query returned no runs. No actual world was reserved.


## Batch 09 — sealed offline apply prototype on disposable WorldStore databases

The new services.shared_offline_apply stages a locally recomputed transfer
plan under the existing stopped-world locks and exact maintenance reservation.
It writes an exclusive owner-only external seal (shared-ownership-seal-v1.json)
and fsyncs the file and directory before recording the stage in the database.
It has a deliberately distinct signature domain from the rehearsal journal.
The target issues a durable prepared receipt; source applies only after
validating it; target applies only after validating the official export
receipt. Each local apply inserts the official snapshot, updates the
migration floor and history, and stores the local and peer receipt in one
SQLite transaction. inspect replays durable evidence against the exact head.
No full world snapshot or official receipt operation is exposed over the
guest transport. No actual user's world was modified or staged.

This prototype is ONLY for disposable stopped-world fixtures, not production
data. It requires explicit DISPOSABLE_STOPPED_WORLD_ONLY confirmation and
has no unseal, timeout cancellation, automatic settlement or restart API.
If the process dies after seal creation but before stage commit, it remains
quarantined. A retained external seal blocks startup, normal save/restore/
reset/repair, same-device migration, sharing and the updated stable launcher
even if the SQLite database is replaced by an earlier copy lacking the
maintenance marker. It is not tamper-proof storage: deletion/rollback of
the whole directory, earlier backups restored elsewhere, cloned media or an
older installed executable remain outside this protection. The new stable
launcher must actually be installed before relying on its check. Do not
manually remove the seal. Offline applied copies must NOT resume simulation.

    python3 -m unittest discover -s tests -p 'test_shared_offline_apply.py' -v

Fixtures exercise actual WorldStore save and transfer code, wrong-domain
receipt rejection, duplicate apply, retained seal across old DB restoration
and an injected SQLite error. They have been authored, NOT run in this
session. Isolated checks of reproduced seal presence guards (normal,
partial file, missing DB, dangling symlink) and actual OpenSSL Ed25519
domain separation passed locally. Full repository clone failed DNS and
the previous push workflow query returned no runs. No integrated suite,
physical device, actual transfer or OTA acceptance is claimed. Next:
run the repository suites, implement independently durable monotonic
ownership/settlement authority and explicit safe restart/restore policy
before removing quarantine or wiring authenticated transaction transport.


## Batch 10 — signed offline settlement and external checkpoint

After both disposable WorldStore copies have applied the B09 transfer,
the source calls shared_offline_apply.settle with the target's official
imported receipt and a separately retained owner-only authority_root.
The target calls settle with the source's final acknowledgement. The
operation rechecks the exact applied head, migration floor and local and
remote proofs under the stopped-world locks. It never removes either
quarantine marker. An acknowledgement is returned only after the local
signed settlement record is published and fsynced. Repeated matching
calls return the same local sequence; conflicts fail closed.

shared_settlement keeps a signed, hash-linked chain of at most 4096
records, one identity per root, with separate per-owner local signatures.
A subject cannot settle another transaction in that root until a genuine
return-migration protocol exists. This is an offline audit ledger, not an
online ownership coordinator. Use distinct authority roots outside both
world directories, and retain all trusted historical peer public keys.
Do not use a different root to bypass a failed audit. A crash during
hard-link publication can leave evidence that requires offline inspection.

checkpoint exports a signed sequence/tip witness. Retain it independently
of the ledger (and of the world backup); verify_checkpoint rejects a
truncated or conflicting prefix when given that retained witness. A
missing/rolled-back witness or deletion of the entire ledger is not
detected by this API alone. No automatic durable peer checkpoint exchange,
hardware monotonic counter, mandatory startup anchor, safe unseal or live
ownership admission is implemented. All offline applied worlds remain
quarantined and must NOT resume simulation. No production keys/data,
network transaction endpoints or OTA were used in this batch.

Regression candidates:
    python3 -m unittest discover -s tests -p 'test_shared_settlement.py' -v
    python3 -m unittest discover -s tests -p 'test_shared_offline_apply.py' -v

Local isolation result: 9 tests passed with actual OpenSSL Ed25519 and
filesystem operations against shared_settlement.py whose git blob hash
matches 4ed0a4be11ee37289bdda31a25a981befca32449. Its required helper
functions were mirrored separately in a temporary test harness, not
the complete repository dependency graph. Tested immutable publication,
receipt rejection, same-subject rejection, idempotent replay on source
and separate target ledger, conflicting head, sequence gap, local record
tamper, external root restrictions, signed checkpoint extension and
truncated-tail/tampered-checkpoint rejection. The repository regression
candidates above were authored but not run. Full repository access via git
failed DNS again; B09 push workflow query returned no runs. No Godot or
device acceptance. Do not treat this test as an integrated migration pass.


## Batch 11 — calibrated physical layout preview

The optional private layout JSON describes actual display chassis positions,
active image dimensions, bezel widths and pixel resolutions in current
orientation. Up to five screens; integer millimetres; bezel order left,
top, right, bottom; origins are top-left chassis corners in the same
coordinate system. Chassis must touch along an edge with positive overlap
and must not overlap; the complete graph must be connected. For example,
two 160x90 mm active panels with 5 mm bezels on all sides have origins
[0,0] and [170,0] for horizontal adjacency. Use actual authenticated
peer fingerprints from local trusted device configuration, never guessed
identities.

The JSON has exactly version=1 and screens; each screen has peer,
originMm, activeMm, bezelMm and pixels. Store as owner-only 0600
outside the repository. Configure NEONOCEAN_SHARED_LAYOUT with its
absolute path (optional), or use the independent manager's --layout.
No automatic discovery of physical dimensions or calibration GUI.
The manager publishes the layout only if the exact live compatible
projection peer set matches the calibration. Invalid/missing config,
member loss or an incompatible peer downgrades to ordinary observation.
The render owner independently validates the normalized rectangles,
peer set and projection expiry; the existing Shift+F6 panel displays
the calibrated arrangement and bezel gaps using a uniform preview scale.
Local panel shows its empty reference region; only remote sample symbols
are drawn. The normalized point maps a source-local 1280x720 sample
into its calibrated rectangle; this is NOT a shared physical camera,
live seam crossing, full-screen scene splicing or synchronized refresh.
No ecology changes or migration. No new iOS control UI or OTA.

Five actual Python tests passed using exact git-blob-matched copies of
services/shared_display.py (8a9904a42007fc22956183e40eac860642d87b5c)
and tests/test_shared_display.py (d6ddeb852804392bb15caea25f4e1a0ecec0018f).
The pure module uses only standard-library dependencies. This is a
focused source-level test, not the full repository suite. Godot
integration cases added but not executed; physical dual/triple-screen
calibration, render performance and hotplug tests remain pending.
Run:
    python3 -m unittest discover -s tests -p 'test_shared_display.py' -v
    godot --headless --path godot --script res://tests/shared_observation_test.gd


## Batch 12 — local calibration editor and mobile geometry preview

On a graphical Raspberry Pi with optional GTK3 bindings installed
(python3-gi and gir1.2-gtk-3.0), use:
    python3 -m tools.shared_calibrate --layout /absolute/private/layout.json

The file must already describe explicitly provisioned device fingerprints.
Its parent directory must be owned by the current user and private (0700);
the file must be 0600. Edit top-left chassis position, active dimensions,
four bezels and actual pixel resolution. The editor validates the existing
physical topology model, previews the measured screen arrangement and
saves only on explicit click. The atomic writer checks the prior geometry
revision under a same-user lock, fsyncs the replacement and directory,
and rejects conflicting edits rather than overwriting another editor.
It cannot establish device trust, add/remove certificates, or switch
ecological authority. The manager reloads the config on its next cycle.

The existing paired shared_status_v1 response optionally includes a
redacted displayLayout object with normalized extent and screens
(local boolean and rect only). The status reader drops expired visitor
projections before the mailbox TTL and omits the layout when a visitor
expires. Invalid geometry or membership fails back to normal status.
The iOS shared status page validates bounds, non-overlap, member count
and exactly one local screen; it shows a read-only calibrated preview
and retains compatibility with devices omitting the optional field.
No device fingerprint or session token is returned in this geometry.
Mobile edits, automatic peer calibration, background event push,
continuous multi-screen camera and synchronized refresh remain pending.

Actual focused test result: 7/7 Python display tests passed (0.009s)
using git-blob-matched module 266e7cbb31c6cf2f2c6b0e17d312f31cd5ed0032
and test aafe646a93c5064f75265965373d4f01948c5d6e. New IPC integration
and iOS decoding tests were authored but not run; GTK/Godot rendering,
Xcode build, actual devices and physical calibration are unverified.
No OTA, no production ecological writes, no changes to user data.


## Batch 13 — sampled observation events and mobile foreground refresh

The existing shared_status_v1 response optionally contains eventFeed:
a random scope-local stream identifier and at most eight consecutive
sampled events. Kinds are members_changed, regions_changed, layout_changed;
IDs derive from stream and sequence. Only aggregate before/after counts or
layout availability flags and sampledAt are exposed; no peer fingerprints,
session tokens, UUIDs, names, or ecological write permissions. The first
sample establishes a baseline, identical state generates no event, and
world scope change or unavailable manager resets the stream. Regions may
change while count stays equal. Events are observations of sampled state,
not a complete connection history, migration receipts, guaranteed delivery,
or APNs/PushServer notifications. The manager's two-second loop can miss
short transitions; restarting loses the in-memory history.

iOS decodes the optional bounded feed without requiring old devices to
provide it, shows recent observations on the shared status page in
English, Simplified Chinese and Traditional Chinese, and polls every
five seconds while the page is visible and the app active. Each read
uses the existing single-flight query lane; visibility, connection
generation and world identity fence late results. Background/disappearance
clears displayed samples and stops scheduled queries. A foreground
freshness check uses local uptime (12-second threshold, checked on
poll or render); a new connection generation requires reopening the
page. No background radio keepalive, guaranteed reconnect, APNs,
durable event history or remote mutation endpoint is introduced.

Focused Python regression: 4/4 passed (0.001s) on exact Git blob copies
of services/shared_events.py 156eea4ac725c74b6f279bd0567fe47db086d575
and tests/test_shared_events.py a9dc398ad125aa4097cbefca3410042c71401c99.
Run python3 -m unittest discover -s tests -p 'test_shared_events.py' -v.
The iOS decoder regression is authored, not executed. Previous B12
push workflow lookup returned no runs; complete integrated suites,
Xcode, BLE/LAN and physical background/resume tests remain unverified.
No OTA or production ecological transfer.


## Batch 14 — owner pause/resume of supervisor-managed observation

The optional shared_control_v1 capability is advertised only when the
supervisor observation service is explicitly provisioned by environment.
The existing owner-authenticated scene lane accepts a scoped read or a
write containing paused and the expected revision. LAN read/write envelopes
are disjoint. The active world is checked under its manifest lock. The
device-wide preference lives in the world master shared-control-v1.json
(0600) and uses atomic replacement, fsync and compare-and-set revision
under an owner-only file lock. Malformed or inaccessible control data
fails closed in the supervisor. Missing preference means unpaused only
within the existing explicit opt-in; it does not provision certificates,
change a network policy or grant ecological writes.

Pause suppresses phone status reads and the supervisor stops its managed
observation child and removes its mailbox on the next lifecycle check.
This is a requested policy change, not proof all peers have disconnected:
in-flight reads, process shutdown, renderer expiry and remote leases can
delay visible separation. No instantaneous disconnect guarantee. A
manually launched independent lab manager is outside this control. Resume
still requires the original policy, health and trust checks; it is not a
guarantee of a connection. Local simulation is not paused. No distributed
ecological transaction can be settled by this preference.

iOS offers Manage shared observation only for a current owner and the
advertised capability, reads the preference before confirmation, submits
the scoped revision once and validates the response. An ambiguous write
is not automatically retried. Old devices omit the control. English,
Simplified Chinese and Traditional Chinese strings and Swift wire
regression candidate were added. This does not implement production
default-on sharing or full ecology safe-leave.

Focused tests: 5/5 passed (0.007s) with exact git blobs for
services/shared_control.py 1619ebda8ee07b66dedd2f5046d0ca9215cb47a1
and tests/test_shared_control.py bf323ff514031e31cc030993da03d147c008c8c3.
The standard-library tests cover persistence, revision conflicts, scope,
unprovisioned/missing owner input, corrupt control and symlinks.
Full authorization dispatch, actual supervisor disconnect, Xcode and
physical BLE/LAN tests remain unverified. SHARED-085 remains open:
existing observe_archive filters production local migration history;
disposable shared_offline receipts are not exposed as actual life history.
No user preference changed, no actual world touched, no OTA.


## Batch 31 — local owner trust management

For an already provisioned private observation policy (existing regular
0600 file in a private owner directory), the local administrator can use:

```sh
python3 -m services.shared_trust_policy --policy /path/to/policy.json inspect
python3 -m services.shared_trust_policy --policy /path/to/policy.json grant --expected REVISION --certificate /path/to/verified-peer.pem
python3 -m services.shared_trust_policy --policy /path/to/policy.json revoke --expected REVISION --peer PEER_FINGERPRINT
```

Inspect returns the policy digest, enabled flag and pinned public identity
fingerprints only, not certificate contents. Verify the peer certificate
out of band before granting. Use the revision from inspect, not a guessed
value. Concurrent edits using this utility serialize under a private
lock; stale revisions fail. External manual editors are not coordinated
by that lock. Revoking the last certificate sets enabled=false; granting
a certificate never enables a disabled policy. Existing provisioning
and explicit enablement remain required. No phone or guest management
endpoint, no automatic enrollment and no ecological write authority.

The managed peer listener and dialer check the current owner policy at
admission and around heartbeat traffic. The manager closes an old policy
generation before reading world state when it observes a change. A
policy replacement can invalidate all links, including unchanged peers;
the manager must establish fresh sessions. This is not instantaneous
network revocation: bytes already in flight, blocking socket reads,
manager scheduling and renderer/remote lease expiry can delay visible
separation. Do not use a manual policy change to settle an ecological
transaction. No production default-on or irreversible cross-device write
is introduced.


## Batch 34 — independent migration outcome witness

New disposable official migration stages require a private authority directory
`shared-migration-authority-v1` beside the local device signing key and
outside the world master. The key directory and this authority must be
retained together when restoring or copying a world database. Each owner
retains one signed immutable claim per subject and one immutable decision,
written and directory-synced before SQLite effect/abort commit. A failed
SQLite commit may therefore leave a decision to retry; it must not be
interpreted as permission to choose the opposite outcome. Inspect exposes
`retainedDecision` separately from the database phase. A staged database
restored from an older backup can replay only the original outcome and
matching peer proof. Existing pre-B34 staged data without this claim is
not silently upgraded by apply/abort/settle. Keep it quarantined.

This is a conservative disposable-world protocol, not a rollback-proof
hardware authority: it cannot protect simultaneous rollback/loss of the
key-side evidence and world files, a copied identity key in another
authority directory, or a malicious owner. Claims are not reusable even
after abort. No automatic claim cleanup, safe unseal, real engine resume,
network apply endpoint, production ecology writes or return migration.
Do not remove files to force an opposite decision or restart.


## Batch 35 — independent startup quarantine

New disposable migration stages publish a signed hold in a private sibling
directory outside the world master, before writing the intra-world seal.
The path is derived from the canonical world path; instance worlds use the
same master-parent boundary as legacy worlds but have distinct path digests.
The stable launcher and application WorldStore guards share that derivation.
Even a partially created hold directory or malformed hold is a quarantine,
not permission to launch. Official migration records must match the signed
external hold exactly before any effect, abort or settlement. A restored
pre-transaction world directory at the same path stays blocked while the
external quarantine is retained.

This is not a restart protocol. Keep the hold, identity-side authority and
world files together; do not relocate the world, delete the hold, or use an
older launcher to bypass it. Simultaneous loss of the external hold and world
evidence, restoring a complete host image, path relocation or older installed
launchers are not protected by this version. Earlier staged test data without
the new hold remains quarantined; do not silently synthesize missing evidence.
Other worlds' path-specific holds are independent. No production defaults
or automatic unseal have changed.


## Batch 40–42 — disposable independent continuation and exact recovery

After both terminal receipts, the one-shot independent release binds the
local terminal snapshot, both public keys and the retained hold. Current
foreground engine startup and exact revision saves can continue under that
permit. Reset, arbitrary restore, second migration, OTA, and production
shared ecology remain forbidden. The terminal anchor is retained despite
normal snapshot pruning. The source may not reintroduce the exported UUID.

Each subsequent save persists one bounded owner-private pending candidate
outside the world master, then publishes a latest-head checkpoint (revision,
digest and pending-candidate digest) before committing SQLite. The
supervisor, while owning the engine lock, can replay only the matching
candidate from its exact predecessor, with its original timestamp and delta
audit setting, using the same atomic WorldStore writer. If SQLite already
matches the checkpoint, recovery is a no-op. A candidate written before
checkpoint publication does not authorize an effect. Missing/corrupt
candidate or unrelated predecessor leaves startup blocked. Keep the
external directory private; it holds actual world contents, not just
metadata. The extra retained candidate is bounded by the snapshot size
limit plus 8192 bytes. No remote read route is added.

A retained checkpoint can reject rollback of the world alone; it is not a
hardware monotonic counter and cannot protect restoring the entire host
including external evidence. The design covers one pending independent save
and does not automatically decide a timed-out network migration or partition
a live shared ecology. Earlier experimental releases without a checkpoint
remain blocked, not silently initialized. Physical power-loss testing and
actual network integration remain required.


## Batch 43 — source timeout and silent observation partition

New disposable source stages retain a signed, immutable local deadline
(default 120 seconds; explicit bound 10–600 seconds). It is independent of
the supplied snapshot age and cannot be renewed by replaying a stage.
A missing deadline blocks fresh export; an old experimental stage can
still be explicitly aborted, or replay a retained decision. Wall-clock
correction can delay or accelerate cancellation of an undecided source,
but cannot reverse a retained export decision. Target never treats its
own timeout as evidence of source abort.

The explicit local owner worker can be invoked using:

```sh
python3 -m services.shared_offline_apply --master <disposable-world-master> \
  --id <transaction-id> --key <existing-local-private-key-path> \
  --peer-public-key <trusted-target-raw-ed25519-public-key-hex> \
  --confirm DISPOSABLE_STOPPED_WORLD_ONLY --max-wait 600 --resume-on-abort
```

It releases all locks between bounded polling attempts. The optional
resume flag issues an independent source permit only after an irreversible
pre-debit source abort; it does not start Godot, install a service, or
authorize a new migration. Source export still requires the signed target
import receipt for release. Target release always needs the appropriate
signed source receipt. On reconnection the owner can deliver the actual
source terminal receipt to `reconcile(..., peer_receipt=...)` on the target.
Neither observation traffic nor a guest can perform that operation.
A late target acknowledgement cannot change an existing source abort
permit or its current checkpoint. This is a narrow exception to the
earlier bilateral-only abort release design; all other release phases
retain bilateral evidence requirements.

The actual observation manager reports independent when its last
authenticated lease expires. A loopback TCP relay regression drops
encrypted bytes without deliberately sending FIN/RST, exercises real
TLS and lease expiry with a shorter CI lease, verifies independent local
WorldStore commits and no replica ownership writes, and reconnects with
a new session token. This does not enable production shared ecology.
The source owner worker is explicitly invoked, not installed as a
default daemon; signed terminal receipts still require an owner-supplied
transport. A prepared target whose source is permanently unreachable
cannot safely choose an outcome. Actual shared-ecology partition,
repeated migration and physical Wi-Fi/engine power-loss tests remain
unimplemented. No automatic release of an already exported source on
timeout, no arbitrary force-abort, and no OTA change.


## Batch 44 — explicit terminal receipt network link

`services.shared_terminal_link` adds a separate mutual TLS 1.3 ALPN
(`neonocean-terminal-v1`) for ONE already staged disposable transaction.
Both local owners explicitly configure their existing device identity,
the exact remote certificate and the same canonical intent. It binds to a
private LAN endpoint, uses bounded 2048-byte messages, and serves only
read-only terminal receipt queries for that intent. It does not advertise
an ecological write capability or accept remote stage/export requests.
The local owner tick verifies the remote receipt before using the existing
reconcile/release executor. Failed network reads do not choose an outcome.
Once released, a read-only consistent current-head validation can return
the original signed terminal receipt even while the foreground engine
holds its locks. The endpoint will refuse a mismatched checkpoint.

Example on each owner (use different local/remote addresses and the
corresponding existing identity and pinned certificate):

```sh
python3 -m services.shared_terminal_link \
  --master <disposable-world-master> --identity-root <identity-root> \
  --intent <canonical-intent-json-file> --peer-cert <pinned-peer-certificate> \
  --network <private-ipv4-subnet> --address <local-ip> --port <local-port> \
  --peer-address <peer-ip> --peer-port <peer-port> \
  --confirm DISPOSABLE_STOPPED_WORLD_ONLY --seconds 600
```

The bounded worker serves and retries terminal queries during its configured
runtime. Start it explicitly on both owners; restarting it does not renew
the immutable source timeout. A source still staged at timeout can issue its
own abort and release. A target only reconciles a signed source outcome;
an exported source only releases after the target import receipt. The
source does not initiate export automatically. The listener can serve
the historical receipt after release without opening a new transaction.

This transport is NOT installed by default, does not discover peers, does
not support repeated migrations or provide live-engine migration,
and cannot resolve a prepared target whose source is permanently lost.
The actual Godot disposable migration integration now delivers export and
import receipts over this link, intentionally loses the target listener
before acknowledgement, retries, then restores/ticks/flushes both worlds.
The supported one-shot path is not yet a distributed live ecology.


## Batch 45 — supervisor-owned recovery and unaffected-world continuation

The supervisor now preflights the retained world authority before renewing
the activation epoch. Manifest commits are similarly fenced while an
unreleased stage exists. Failed launches or unrelated metadata edits must
not invalidate the original signed maintenance epoch. A released world
with an exact pending save may proceed to the existing engine-lock replay.

For explicitly prepared **disposable developer worlds only**, the existing
supervisor can own the terminal worker rather than requiring a separate
CLI process. Set `NEONOCEAN_SHARED_TERMINAL_CONFIG` to an owner-private
(0600), canonical JSON configuration file with these exact fields:
`version` (1), `confirm` (existing disposable confirmation string),
`worldId` (current active ID), `identityRoot` (absolute existing identity
directory), `intent` (the already staged canonical intent object),
`peerCertificate` (the previously pinned PEM string), `network`
(private IPv4 subnet), `address` and `port` (local endpoint),
`peerAddress` and `peerPort` (pinned remote endpoint).
Write canonical JSON using `shared_transaction.canonical`. Do not put
private keys in this file. The supervisor retries within a bounded
600-second startup wait without holding the master lock. After release,
it retains the read-only terminal listener during independent rendering.
A temporarily unavailable bind address does not prevent local timeout
processing. A changed or removed configuration stops the worker; it
does not silently adopt new trust or a new intent. Managed releases and
OTA remain excluded. This does not initiate live migration.

Optional `NEONOCEAN_SHARED_PENDING_BACKGROUND=1` uses the existing
experimental background admission policy during that wait. At most one
other initialized, continue-policy, unfenced world is admitted under
its own engine lock and memory/disk gates. An isolated Godot background
context executes bounded chunks (10 seconds by default) and flushes via
its strict current-head persistence; the active migration world's
snapshot and epoch remain untouched. The extra context retires before
foreground launch. This is reduced/bounded background service, not
real-time multiworld capacity certification, and no extra context is
admitted if memory/disk or existing background exclusions prohibit it.
It does not clear a prepared target's quarantine if its source is
permanently unavailable.


## Batch 46 — discovery, restart and prepared-stage automatic export

For the same explicit disposable terminal configuration, set
`peerAddress` to `"auto"` and `peerPort` to 0 on both owners to use
bounded DNS-SD terminal discovery. Keep the configured local private
IPv4 address, subnet and listen port. The separate
`_neonterminal._tcp` service advertises only a random instance name,
protocol version and terminal-query role; it does not advertise device
IDs, world IDs, intent IDs, receipts or private data. Discovery is an
untrusted address hint, not authorization. All existing TLS pins,
transaction digest and signature checks remain mandatory. A missed
browse or changed peer endpoint cannot prevent local timeout
reconciliation. Both owners need Avahi for actual DNS-SD; explicit
static peer configuration remains supported and does not advertise
this service. Local interface/subnet changes still require local
configuration; no automatic trust or remote configuration changes.

Optional `autoExport: true` on the **source only** authorizes one
already staged, exact local intent to obtain the target's existing
signed prepared receipt over a separate read-only query and invoke
the same local offline executor. Default false preserves manual export.
Neither discovery nor the query creates a new stage, modifies the
snapshot, or grants a guest write capability. The source rechecks its
retained decision and deadline inside the existing apply transaction.
Without a valid prepared receipt or after pre-debit timeout it cannot
export. Subsequent terminal receipt exchange and independent release
follow the existing rules. This is not live-engine migration.

On restarting with a retained independent release, the supervisor
lifecycle validates the configured exact intent and replays an
interrupted candidate under the stopped-world locks BEFORE initializing
the terminal endpoint. This avoids a startup cycle in which endpoint
head validation rejected the very pending save that the engine startup
was supposed to recover. Corrupt or unrelated candidates remain blocked.

The new discovery regression uses mocked Avahi browse/publication
outputs with actual TLS loopback, not physical Avahi/Wi-Fi. The
supervisor still needs an explicit local config and already staged
worlds. Production/managed release admission, repeat migration,
running-engine mutation, and permanently unavailable prepared peer
resolution remain unsupported. Existing physical acceptance gates
are unchanged.


## Batch 47 — independent source continuation while a migrant is in transit

Optional `resumeInTransit: true` in the explicit source-only disposable
supervisor configuration authorizes continuation **after** the source has
durably committed its irreversible export. Default false retains the
bilateral import-confirmation requirement. The new permit is distinctly
signed as `independent_release_in_transit`, binds the exact debited
terminal head, local export receipt and existing target prepared proof,
and retains the external hold, migration floor and latest-head checkpoint.
The source must not reintroduce the exported UUID. This does not authorize
an undecided source, a target, or a second migration to start.

The migrant remains in transit until a valid target import receipt is
obtained. The source can continue local simulation and strict-head saves
even while the target is unreachable. Terminal ticks continue pulling
through the pinned TLS link, including after restart and with the
foreground engine lock held. The late signed import receipt is recorded
in a separate immutable owner-private `delivery.json`, bound to the
original permit, without changing the permit, latest-head checkpoint,
world snapshot or ecology history. State exposes `deliveryPending` to
the local worker; this is not a new production/iOS capability.

The target still requires the signed export receipt and exact reserved
snapshot before importing. If the source is permanently lost before
delivery, the target cannot invent the missing decision. The migrant may
remain in transit indefinitely; the source does not restore it by timeout.
This is single-transaction independent continuation, not concurrent live
mutation of a distributed world. Whole-host rollback, repeated migration,
physical power loss and Wi-Fi performance remain outside this acceptance.
