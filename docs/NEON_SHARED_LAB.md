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
