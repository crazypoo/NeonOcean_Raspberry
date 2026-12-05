# NEON-PUSH-001～040 business closure

## Scope

PUSH is the private, provider-neutral notification business layer between the
committed Raspberry event outbox and a later iOS/APNs adapter. The current
implementation does not claim that an APNs request has reached an iPhone. It
does make the event, subscription, queue, retry, acknowledgement and recovery
semantics deterministic and testable before real-device verification.

The queue stores only a digest of the provider endpoint. Notification payloads
contain a world scope, stable event ID, event kind, snapshot/sequence metadata
and an iOS localization key; they do not contain a creature UUID, provider
token, credential, or ecology command. `ecologyWrites` is always false.

## Plan and implementation ledger

`L` means the Raspberry business logic is implemented in
`services/push_v1.py`; `D` means a real device/provider acceptance is still
required. Every row is implemented as a business contract, but `L` is not a
claim that APNs or iOS background execution has been accepted.

| ID | Scope | State | Implementation |
|---|---|---|---|
| PUSH-001 | versioned event envelope | L | `make_event` / `validate_event` |
| PUSH-002 | stable world-scoped event ID | L | world prefix + 64-hex key |
| PUSH-003 | world epoch binding | L | event/subscription scope validation |
| PUSH-004 | supported event family allowlist | L | unknown kinds fail closed |
| PUSH-005 | snapshot and sequence binding | L | positive snapshot and monotonic source fields |
| PUSH-006 | event expiry | L | bounded 14-day default TTL |
| PUSH-007 | redacted notification payload | L | `notification_payload` |
| PUSH-008 | iOS localization-key contract | L | `loc-key`, locale and route metadata |
| PUSH-009 | device subscription identity | L | stable device/world/platform digest |
| PUSH-010 | iOS sandbox/production separation | L | exact environment enum |
| PUSH-011 | endpoint token privacy | L | endpoint digest only |
| PUSH-012 | per-world subscription | L | world ID and epoch are required |
| PUSH-013 | locale and event filter | L | bounded allowlist |
| PUSH-014 | subscription capacity | L | maximum 32 subscriptions |
| PUSH-015 | idempotent registration | L | same endpoint is a no-op |
| PUSH-016 | CAS rotation and unsubscribe | L | revision-gated `register` / `set_enabled` |
| PUSH-017 | durable event table | L | SQLite `push_events` |
| PUSH-018 | durable delivery table | L | SQLite `push_deliveries` |
| PUSH-019 | committed outbox import | L | `sync_outbox` runs post-commit |
| PUSH-020 | idempotent enqueue | L | event digest conflict detection |
| PUSH-021 | subscription fan-out | L | same-world enabled filters only |
| PUSH-022 | per-subscription ordering | L | older ready delivery blocks later delivery |
| PUSH-023 | observation collapse | L | latest pending membership/layout event wins |
| PUSH-024 | queue limits | L | bounded events, deliveries and claims |
| PUSH-025 | provider-neutral claim | L | endpoint digest + redacted payload |
| PUSH-026 | delivery lease | L | 30-second inflight lease |
| PUSH-027 | at-least-once semantics | L | exact delivery ID replay |
| PUSH-028 | acknowledgement contract | L | success/failure state transition |
| PUSH-029 | exponential retry | L | bounded 5s→1h backoff |
| PUSH-030 | terminal failure | L | six-attempt dead state |
| PUSH-031 | expired lease recovery | L | `sweep` requeues or dead-letters |
| PUSH-032 | event expiry recovery | L | expired pending/inflight deliveries close |
| PUSH-033 | explicit retention cleanup | L | `prune` never runs implicitly |
| PUSH-034 | provider payload locale | L | localized key, no private data |
| PUSH-035 | client event deep-link identity | L | stable event/world metadata |
| PUSH-036 | foreground/in-app compatibility | L | compatible with existing background event IDs |
| PUSH-037 | APNs adapter boundary | L | claim/ack seam, no hidden network call |
| PUSH-038 | delivery status observability | L | bounded public status counters |
| PUSH-039 | worker command | L | `deployment.push_worker` |
| PUSH-040 | real-device acceptance contract | D | APNs, background resume and iOS UI remain device tests |

Business implementation: **40/40 (100%)**. Provider/iPhone acceptance:
**pending real-device verification**, as requested by the owner.

## Usage

Run the focused regression:

```sh
python3 -m unittest tests.test_push_v1 -v
```

Synchronize committed events and inspect/claim provider-neutral deliveries:

```sh
python3 -m deployment.push_worker \
  --push-db /path/private/push.sqlite3 \
  --source-db /path/world/world.sqlite3 \
  --world-id legacy --world-epoch 1 --claim 8
```

The command prints `endpointDigest` and a redacted payload. An APNs adapter
must resolve that digest from its own secure endpoint store, send the payload,
then call `push_v1.acknowledge` with the returned `deliveryId` and
`subscriptionId`. No provider credential or raw token belongs in this
repository's status mailbox.

## Acceptance left for the real device

- APNs provider authentication and sandbox/production routing.
- iOS 17+ permission, token rotation, background delivery and tap routing.
- Offline-to-online replay, duplicate provider callbacks and user-disabled
  notifications on a physical iPhone.
- Raspberry restart/SQLite recovery while a delivery is leased.

These are acceptance activities, not hidden business logic gaps in PUSH-001～040.
