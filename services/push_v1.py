"""PUSH v1: durable, scope-bound notification delivery primitives.

This is the business layer behind PUSH-001..040.  It deliberately stops at a
provider-neutral delivery seam: the local worker can register a private iOS
endpoint, enqueue committed world events, claim a leased payload and record an
acknowledgement, while an APNs adapter remains responsible for the actual
provider request on a device/network that has the required credentials.

The store never grants world or ecology authority.  It stores only a digest of
the provider endpoint, keeps notification payloads redacted, and binds every
event and subscription to one world scope.  Delivery is at-least-once; a
provider must use the returned delivery ID when acknowledging a claim.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
import sqlite3
import time
import uuid
from collections.abc import Iterable, Mapping
from typing import Any

from . import background_events
from . import shared_transaction as tx

VERSION = 1
SCHEMA = "push_v1"
MAX_SUBSCRIPTIONS = 32
MAX_EVENTS = 4096
MAX_DELIVERIES = 32768
MAX_CLAIMS = 32
MAX_ATTEMPTS = 6
LEASE_SECONDS = 30.0
MAX_BACKOFF_SECONDS = 3600.0
EVENT_TTL_SECONDS = 14 * 24 * 60 * 60.0
MAX_PAYLOAD_BYTES = 2048
MAX_KINDS = 32

SUPPORTED_PLATFORMS = frozenset(("ios",))
SUPPORTED_ENVIRONMENTS = frozenset(("sandbox", "production"))
SUPPORTED_LOCALES = frozenset(("en", "zh-Hans", "zh-Hant"))

# These are the event families already retained by the Raspberry outbox and
# the three bounded shared-observation transitions.  Unknown events are never
# silently turned into a push notification.
SUPPORTED_KINDS = frozenset(
    (
        "members_changed",
        "regions_changed",
        "layout_changed",
        "observation_gap",
        "creature.life.birth",
        "creature.life.death",
        "creature.life.brood",
        "creature.life.brood_loss",
        "creature.life.courtship",
        "creature.eco.capture",
        "creature.eco.shared_capture",
        "creature.eco.shared_injury",
        "creature.eco.defense",
        "creature.social.school",
        "creature.territory.clash",
    )
)
COLLAPSIBLE_KINDS = frozenset(
    ("members_changed", "regions_changed", "layout_changed", "observation_gap")
)

SUBSCRIPTION_TABLE = "push_subscriptions"
EVENT_TABLE = "push_events"
DELIVERY_TABLE = "push_deliveries"

_HEX64 = re.compile(r"[0-9a-f]{64}\Z")
_WORLD_ID = re.compile(r"(?:legacy|[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12})\Z")
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[1-5][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}\Z")


def _number(value: Any, label: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("push " + label)
    if positive and value <= 0:
        raise ValueError("push " + label)
    return float(value)


def _world(value: Any) -> str:
    if not isinstance(value, str) or not _WORLD_ID.fullmatch(value):
        raise ValueError("push world")
    return value


def _epoch(value: Any) -> int:
    if type(value) is not int or not 0 <= value <= 2147483646:
        raise ValueError("push world epoch")
    return value


def _uuid(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _UUID.fullmatch(value.lower()) or value != value.lower():
        raise ValueError("push " + label)
    return value


def _hex(value: Any, label: str) -> str:
    if not isinstance(value, str) or not _HEX64.fullmatch(value):
        raise ValueError("push " + label)
    return value


def _now(value: Any) -> float:
    return _number(value, "time", positive=True)


def _canonical(value: Any) -> bytes:
    return tx.canonical(value)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _event_digest(event: Mapping[str, Any]) -> str:
    """Digest only immutable event identity, not the synchronization clock."""

    return _digest(
        {
            key: event[key]
            for key in (
                "version",
                "eventId",
                "worldId",
                "worldEpoch",
                "kind",
                "snapshotId",
                "sequence",
                "lifeTime",
            )
        }
    )


def endpoint_digest(endpoint: str | bytes | bytearray) -> str:
    """Hash an APNs/provider endpoint without retaining the raw token."""

    if isinstance(endpoint, str):
        raw = endpoint.encode("ascii", "strict")
    elif isinstance(endpoint, (bytes, bytearray)):
        raw = bytes(endpoint)
    else:
        raise ValueError("push endpoint")
    if not 8 <= len(raw) <= 4096:
        raise ValueError("push endpoint size")
    return hashlib.sha256(b"NeonOcean-PUSH-endpoint-v1:" + raw).hexdigest()


def subscription_id(device_id: str, world_id: str, world_epoch: int, platform: str) -> str:
    """Return a stable private subscription identity for one device/world."""

    device_id = _uuid(device_id, "device")
    world_id = _world(world_id)
    world_epoch = _epoch(world_epoch)
    if platform not in SUPPORTED_PLATFORMS:
        raise ValueError("push platform")
    return _digest(
        {
            "version": VERSION,
            "deviceId": device_id,
            "worldId": world_id,
            "worldEpoch": world_epoch,
            "platform": platform,
        }
    )


def _kinds(value: Iterable[str] | None) -> list[str]:
    if value is None:
        return sorted(SUPPORTED_KINDS)
    if isinstance(value, (str, bytes)):
        raise ValueError("push event kinds")
    result = sorted(set(value))
    if not 1 <= len(result) <= MAX_KINDS or any(kind not in SUPPORTED_KINDS for kind in result):
        raise ValueError("push event kinds")
    return result


def _event_id(world_id: str, key: str) -> str:
    return world_id + ":" + _hex(key, "event key")


def make_event(
    *,
    event_id: str,
    world_id: str,
    world_epoch: int,
    kind: str,
    snapshot_id: int,
    sequence: int,
    life_time: int | float,
    now: int | float,
    expires_at: int | float | None = None,
) -> dict[str, Any]:
    """Build the redacted, versioned event envelope used by PUSH."""

    world_id = _world(world_id)
    world_epoch = _epoch(world_epoch)
    if not isinstance(event_id, str) or not event_id.startswith(world_id + ":"):
        raise ValueError("push event identity")
    _hex(event_id[len(world_id) + 1 :], "event key")
    if kind not in SUPPORTED_KINDS:
        raise ValueError("push event kind")
    if type(snapshot_id) is not int or snapshot_id <= 0:
        raise ValueError("push snapshot")
    if type(sequence) is not int or not 0 < sequence < 2**53:
        raise ValueError("push sequence")
    created = _number(now, "created", positive=True)
    life_time = _number(life_time, "life time")
    expiry = created + EVENT_TTL_SECONDS if expires_at is None else _number(expires_at, "expiry", positive=True)
    if expiry <= created:
        raise ValueError("push expiry")
    value = {
        "version": VERSION,
        "eventId": event_id,
        "worldId": world_id,
        "worldEpoch": world_epoch,
        "kind": kind,
        "snapshotId": snapshot_id,
        "sequence": sequence,
        "lifeTime": life_time,
        "createdAt": created,
        "expiresAt": expiry,
    }
    validate_event(value)
    return value


def validate_event(value: Mapping[str, Any]) -> dict[str, Any]:
    fields = {
        "version",
        "eventId",
        "worldId",
        "worldEpoch",
        "kind",
        "snapshotId",
        "sequence",
        "lifeTime",
        "createdAt",
        "expiresAt",
    }
    if not isinstance(value, dict) or set(value) != fields or value["version"] != VERSION:
        raise ValueError("push event envelope")
    world_id = _world(value["worldId"])
    _epoch(value["worldEpoch"])
    if not isinstance(value["eventId"], str) or not value["eventId"].startswith(world_id + ":"):
        raise ValueError("push event ID")
    _hex(value["eventId"][len(world_id) + 1 :], "event key")
    if value["kind"] not in SUPPORTED_KINDS:
        raise ValueError("push event kind")
    if type(value["snapshotId"]) is not int or value["snapshotId"] <= 0:
        raise ValueError("push snapshot")
    if type(value["sequence"]) is not int or not 0 < value["sequence"] < 2**53:
        raise ValueError("push sequence")
    life_time = _number(value["lifeTime"], "life time")
    created = _number(value["createdAt"], "created", positive=True)
    expiry = _number(value["expiresAt"], "expiry", positive=True)
    if expiry <= created:
        raise ValueError("push expiry")
    return {**value, "lifeTime": life_time, "createdAt": created, "expiresAt": expiry}


def notification_payload(event: Mapping[str, Any], locale: str = "en") -> dict[str, Any]:
    """Create an APNs-compatible, redacted provider payload.

    ``loc-key`` lets the iOS app localize the title/body.  No creature UUID,
    endpoint token, access credential or ecology command is embedded.
    """

    checked = validate_event(dict(event))
    if locale not in SUPPORTED_LOCALES:
        raise ValueError("push locale")
    kind = checked["kind"]
    payload = {
        "aps": {
            "alert": {
                "title-loc-key": "neonocean.push.title",
                "loc-key": "neonocean.push." + kind.replace(".", "_"),
                "loc-args": [],
            },
            "thread-id": checked["worldId"] + ":" + str(checked["worldEpoch"]),
            "mutable-content": 1,
            "content-available": 1,
        },
        "neonocean": {
            "version": VERSION,
            "eventId": checked["eventId"],
            "worldId": checked["worldId"],
            "worldEpoch": checked["worldEpoch"],
            "kind": kind,
            "snapshotId": checked["snapshotId"],
            "sequence": checked["sequence"],
            "locale": locale,
            "ecologyWrites": False,
        },
    }
    if len(_canonical(payload)) > MAX_PAYLOAD_BYTES:
        raise ValueError("push payload budget")
    return payload


def _collapse_key(event: Mapping[str, Any]) -> str:
    kind = event["kind"]
    scope = event["worldId"] + ":" + str(event["worldEpoch"])
    return scope + ":" + (kind if kind in COLLAPSIBLE_KINDS else event["eventId"])


def create(db: sqlite3.Connection) -> None:
    db.execute(
        f"""CREATE TABLE IF NOT EXISTS {SUBSCRIPTION_TABLE}(
            id TEXT PRIMARY KEY,
            device_id TEXT NOT NULL,
            world_id TEXT NOT NULL,
            world_epoch INTEGER NOT NULL,
            platform TEXT NOT NULL,
            environment TEXT NOT NULL,
            endpoint_digest TEXT NOT NULL,
            locale TEXT NOT NULL,
            event_kinds TEXT NOT NULL,
            enabled INTEGER NOT NULL CHECK(enabled IN (0,1)),
            revision INTEGER NOT NULL,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL,
            last_seen REAL NOT NULL,
            UNIQUE(device_id,world_id,world_epoch,platform)
        )"""
    )
    db.execute(
        f"""CREATE TABLE IF NOT EXISTS {EVENT_TABLE}(
            event_id TEXT PRIMARY KEY,
            world_id TEXT NOT NULL,
            world_epoch INTEGER NOT NULL,
            kind TEXT NOT NULL,
            snapshot_id INTEGER NOT NULL,
            sequence INTEGER NOT NULL,
            life_time REAL NOT NULL,
            created_at REAL NOT NULL,
            expires_at REAL NOT NULL,
            collapse_key TEXT NOT NULL,
            payload TEXT NOT NULL,
            payload_digest TEXT NOT NULL
        )"""
    )
    db.execute(
        f"""CREATE TABLE IF NOT EXISTS {DELIVERY_TABLE}(
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            subscription_id TEXT NOT NULL REFERENCES {SUBSCRIPTION_TABLE}(id),
            event_id TEXT NOT NULL REFERENCES {EVENT_TABLE}(event_id),
            state TEXT NOT NULL CHECK(state IN ('pending','retry','inflight','delivered','dead','superseded','expired')),
            attempts INTEGER NOT NULL,
            next_attempt REAL NOT NULL,
            lease_until REAL,
            last_error TEXT,
            created_at REAL NOT NULL,
            delivered_at REAL,
            UNIQUE(subscription_id,event_id)
        )"""
    )
    db.execute(f"CREATE INDEX IF NOT EXISTS push_delivery_ready ON {DELIVERY_TABLE}(state,next_attempt)")
    db.execute(f"CREATE INDEX IF NOT EXISTS push_delivery_subscription ON {DELIVERY_TABLE}(subscription_id,state)")
    db.execute(f"CREATE INDEX IF NOT EXISTS push_event_expiry ON {EVENT_TABLE}(expires_at)")


def _count(db: sqlite3.Connection, table: str) -> int:
    return int(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])


def register(
    db: sqlite3.Connection,
    *,
    device_id: str,
    world_id: str,
    world_epoch: int,
    platform: str,
    environment: str,
    endpoint: str | bytes | bytearray,
    locale: str = "en",
    event_kinds: Iterable[str] | None = None,
    now: int | float | None = None,
    expected_revision: int | None = None,
) -> dict[str, Any]:
    """Create or rotate one private subscription using optimistic CAS."""

    create(db)
    device_id = _uuid(device_id, "device")
    world_id = _world(world_id)
    world_epoch = _epoch(world_epoch)
    if platform not in SUPPORTED_PLATFORMS or environment not in SUPPORTED_ENVIRONMENTS:
        raise ValueError("push platform/environment")
    if locale not in SUPPORTED_LOCALES:
        raise ValueError("push locale")
    kinds = _kinds(event_kinds)
    stamp = time.time() if now is None else _now(now)
    digest = endpoint_digest(endpoint)
    sid = subscription_id(device_id, world_id, world_epoch, platform)
    row = db.execute(f"SELECT revision,endpoint_digest FROM {SUBSCRIPTION_TABLE} WHERE id=?", (sid,)).fetchone()
    if row is None:
        if _count(db, SUBSCRIPTION_TABLE) >= MAX_SUBSCRIPTIONS:
            raise ValueError("push subscription capacity")
        if expected_revision is not None:
            raise ValueError("push subscription revision")
        revision = 0
        db.execute(
            f"""INSERT INTO {SUBSCRIPTION_TABLE}
                (id,device_id,world_id,world_epoch,platform,environment,endpoint_digest,locale,event_kinds,enabled,revision,created_at,updated_at,last_seen)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (sid, device_id, world_id, world_epoch, platform, environment, digest, locale, json.dumps(kinds), 1, revision, stamp, stamp, stamp),
        )
    else:
        current_revision, current_digest = int(row[0]), row[1]
        current = subscription_status(db, sid)
        changed = any(
            (
                digest != current_digest,
                current["environment"] != environment,
                current["locale"] != locale,
                current["eventKinds"] != kinds,
                not current["enabled"],
            )
        )
        if expected_revision is not None and expected_revision != current_revision:
            raise ValueError("push subscription revision changed")
        if expected_revision is None and changed:
            raise ValueError("push subscription update requires revision")
        revision = current_revision if not changed else current_revision + 1
        db.execute(
            f"""UPDATE {SUBSCRIPTION_TABLE}
                SET environment=?,endpoint_digest=?,locale=?,event_kinds=?,enabled=1,revision=?,updated_at=?,last_seen=?
                WHERE id=? AND revision=?""",
            (environment, digest, locale, json.dumps(kinds), revision, stamp, stamp, sid, current_revision),
        )
        if db.execute("SELECT changes()").fetchone()[0] != 1:
            raise ValueError("push subscription update race")
    return subscription_status(db, sid)


def _subscription_row(db: sqlite3.Connection, sid: str):
    return db.execute(
        f"SELECT id,device_id,world_id,world_epoch,platform,environment,endpoint_digest,locale,event_kinds,enabled,revision,created_at,updated_at,last_seen FROM {SUBSCRIPTION_TABLE} WHERE id=?",
        (sid,),
    ).fetchone()


def subscription_status(db: sqlite3.Connection, sid: str) -> dict[str, Any]:
    if not isinstance(sid, str) or not _HEX64.fullmatch(sid):
        raise ValueError("push subscription ID")
    row = _subscription_row(db, sid)
    if row is None:
        raise ValueError("push subscription missing")
    kinds = json.loads(row[8])
    if _kinds(kinds) != kinds:
        raise ValueError("push subscription kinds")
    return {
        "version": VERSION,
        "subscriptionId": row[0],
        "deviceId": row[1],
        "worldId": row[2],
        "worldEpoch": row[3],
        "platform": row[4],
        "environment": row[5],
        "endpointDigest": row[6],
        "locale": row[7],
        "eventKinds": kinds,
        "enabled": bool(row[9]),
        "revision": row[10],
        "createdAt": row[11],
        "updatedAt": row[12],
        "lastSeen": row[13],
        "ecologyWrites": False,
    }


def set_enabled(
    db: sqlite3.Connection,
    sid: str,
    *,
    expected_revision: int,
    enabled: bool,
    now: int | float | None = None,
) -> dict[str, Any]:
    create(db)
    if type(expected_revision) is not int or expected_revision < 0 or type(enabled) is not bool:
        raise ValueError("push subscription change")
    stamp = time.time() if now is None else _now(now)
    row = _subscription_row(db, sid)
    if row is None or row[10] != expected_revision:
        raise ValueError("push subscription revision changed")
    db.execute(
        f"UPDATE {SUBSCRIPTION_TABLE} SET enabled=?,revision=?,updated_at=?,last_seen=? WHERE id=? AND revision=?",
        (int(enabled), expected_revision + 1, stamp, stamp, sid, expected_revision),
    )
    if db.execute("SELECT changes()").fetchone()[0] != 1:
        raise ValueError("push subscription update race")
    return subscription_status(db, sid)


def make_event_from_outbox(
    row: Mapping[str, Any], *, world_id: str, world_epoch: int, now: int | float
) -> dict[str, Any]:
    """Convert one committed background outbox row without copying its UUID."""

    required = {"eventKey", "snapshotId", "kind", "sequence", "lifeTime"}
    if not isinstance(row, dict) or not required <= set(row):
        raise ValueError("push outbox row")
    return make_event(
        event_id=_event_id(_world(world_id), row["eventKey"]),
        world_id=world_id,
        world_epoch=world_epoch,
        kind=row["kind"],
        snapshot_id=row["snapshotId"],
        sequence=row["sequence"],
        life_time=row["lifeTime"],
        now=now,
    )


def _subscription_matches(row: tuple[Any, ...], kind: str) -> bool:
    if not row[9]:
        return False
    kinds = json.loads(row[8])
    return kind in kinds


def enqueue(db: sqlite3.Connection, event: Mapping[str, Any], *, now: int | float | None = None) -> dict[str, Any]:
    """Persist one event and fan it out to eligible subscriptions atomically."""

    create(db)
    checked = validate_event(dict(event))
    stamp = time.time() if now is None else _now(now)
    # Store the validated event envelope once.  The claim path renders the
    # notification using each subscription's locale, so one world event does
    # not leak the default locale to every device.
    raw_payload = _canonical(checked).decode("utf-8")
    digest = _event_digest(checked)
    old = db.execute(f"SELECT payload_digest FROM {EVENT_TABLE} WHERE event_id=?", (checked["eventId"],)).fetchone()
    inserted = old is None
    if old is not None and old[0] != digest:
        raise ValueError("push event identity conflict")
    if old is None:
        if _count(db, EVENT_TABLE) >= MAX_EVENTS:
            raise ValueError("push event capacity")
        db.execute(
            f"""INSERT INTO {EVENT_TABLE}
                (event_id,world_id,world_epoch,kind,snapshot_id,sequence,life_time,created_at,expires_at,collapse_key,payload,payload_digest)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                checked["eventId"],
                checked["worldId"],
                checked["worldEpoch"],
                checked["kind"],
                checked["snapshotId"],
                checked["sequence"],
                checked["lifeTime"],
                checked["createdAt"],
                checked["expiresAt"],
                _collapse_key(checked),
                raw_payload,
                digest,
            ),
        )
    subscriptions = db.execute(
        f"SELECT id,device_id,world_id,world_epoch,platform,environment,endpoint_digest,locale,event_kinds,enabled,revision,created_at,updated_at,last_seen FROM {SUBSCRIPTION_TABLE} WHERE world_id=? AND world_epoch=?",
        (checked["worldId"], checked["worldEpoch"]),
    ).fetchall()
    created = 0
    for sub in subscriptions:
        if not _subscription_matches(sub, checked["kind"]):
            continue
        existing_delivery = db.execute(
            f"SELECT 1 FROM {DELIVERY_TABLE} WHERE subscription_id=? AND event_id=?",
            (sub[0], checked["eventId"]),
        ).fetchone()
        if existing_delivery is None and _count(db, DELIVERY_TABLE) >= MAX_DELIVERIES:
            raise ValueError("push delivery capacity")
        cursor = db.execute(
            f"""INSERT OR IGNORE INTO {DELIVERY_TABLE}
                (subscription_id,event_id,state,attempts,next_attempt,lease_until,last_error,created_at,delivered_at)
                VALUES(?,?,?,0,?,NULL,NULL,?,NULL)""",
            (sub[0], checked["eventId"], "pending", stamp, stamp),
        )
        created += cursor.rowcount
        if checked["kind"] in COLLAPSIBLE_KINDS:
            db.execute(
                f"""UPDATE {DELIVERY_TABLE} SET state='superseded',last_error='collapsed',lease_until=NULL
                    WHERE subscription_id=? AND event_id IN
                    (SELECT event_id FROM {EVENT_TABLE} WHERE collapse_key=? AND event_id<>?)
                    AND state IN ('pending','retry')""",
                (sub[0], _collapse_key(checked), checked["eventId"]),
            )
    return {"version": VERSION, "eventId": checked["eventId"], "inserted": inserted, "deliveriesCreated": created, "ecologyWrites": False}


def sync_outbox(
    source_db: sqlite3.Connection,
    push_db: sqlite3.Connection,
    *,
    world_id: str,
    world_epoch: int,
    now: int | float | None = None,
) -> dict[str, int]:
    """Import committed rows from the existing background outbox.

    This is intentionally explicit and post-commit.  A push queue cannot make
    an uncommitted ecology event visible, and a push failure cannot roll back a
    saved world.
    """

    _world(world_id)
    _epoch(world_epoch)
    stamp = time.time() if now is None else _now(now)
    create(push_db)
    if not source_db.execute(
        "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (background_events.TABLE,)
    ).fetchone():
        return {"enqueued": 0, "existing": 0, "skipped": 0}
    rows = source_db.execute(
        "SELECT event_key,snapshot_id,kind,sequence,life_time FROM background_event_outbox ORDER BY id LIMIT ?",
        (background_events.LIMIT,),
    ).fetchall()
    result = {"enqueued": 0, "existing": 0, "skipped": 0}
    for event_key, snapshot_id, kind, sequence, life_time in rows:
        if kind not in SUPPORTED_KINDS:
            result["skipped"] += 1
            continue
        try:
            event = make_event_from_outbox(
                {"eventKey": event_key, "snapshotId": snapshot_id, "kind": kind, "sequence": sequence, "lifeTime": life_time},
                world_id=world_id,
                world_epoch=world_epoch,
                now=stamp,
            )
        except ValueError:
            result["skipped"] += 1
            continue
        outcome = enqueue(push_db, event, now=stamp)
        result["enqueued" if outcome["inserted"] else "existing"] += 1
    return result


def _ready_state(state: str) -> bool:
    return state in ("pending", "retry")


def _backoff(attempts: int) -> float:
    return min(MAX_BACKOFF_SECONDS, 5.0 * (2 ** max(0, attempts - 1)))


def _claim_row(db: sqlite3.Connection, row: tuple[Any, ...], now: float) -> dict[str, Any]:
    delivery_id, sid, event_id, attempts, locale, environment, endpoint = row
    payload_raw = db.execute(f"SELECT payload FROM {EVENT_TABLE} WHERE event_id=?", (event_id,)).fetchone()
    if payload_raw is None:
        raise ValueError("push event missing")
    event = json.loads(payload_raw[0])
    if not isinstance(event, dict):
        raise ValueError("push payload")
    payload = notification_payload(event, locale)
    return {
        "version": VERSION,
        "deliveryId": delivery_id,
        "subscriptionId": sid,
        "eventId": event_id,
        "attempt": attempts,
        "environment": environment,
        "locale": locale,
        "endpointDigest": endpoint,
        "payload": payload,
        "leaseUntil": now + LEASE_SECONDS,
        "ecologyWrites": False,
    }


def claim(db: sqlite3.Connection, *, now: int | float | None = None, limit: int = 1) -> list[dict[str, Any]]:
    """Claim ordered, ready deliveries under a short local lease."""

    create(db)
    stamp = time.time() if now is None else _now(now)
    if type(limit) is not int or not 1 <= limit <= MAX_CLAIMS:
        raise ValueError("push claim limit")
    savepoint = None
    if db.in_transaction:
        # The caller may be composing PUSH with the post-commit worker's
        # transaction.  Keep that transaction intact while still making the
        # claim changes atomic within a private savepoint.
        savepoint = "push_claim"
        db.execute("SAVEPOINT " + savepoint)
    else:
        db.execute("BEGIN IMMEDIATE")
    try:
        # Recovery is part of claiming, not a separate operator-only step.
        # This prevents an expired older delivery from blocking newer events
        # forever when the worker restarts between sweep intervals.
        sweep(db, now=stamp)
        # Expired leases may be reclaimed; terminal attempts are handled by
        # sweep, so an old provider response cannot create a second success.
        rows = db.execute(
            f"""SELECT d.id,d.subscription_id,d.event_id,d.attempts,s.locale,s.environment,s.endpoint_digest
                FROM {DELIVERY_TABLE} d JOIN {SUBSCRIPTION_TABLE} s ON s.id=d.subscription_id
                JOIN {EVENT_TABLE} e ON e.event_id=d.event_id
                WHERE s.enabled=1 AND e.expires_at>? AND d.attempts<?
                  AND ((d.state IN ('pending','retry') AND d.next_attempt<=?)
                       OR (d.state='inflight' AND d.lease_until IS NOT NULL AND d.lease_until<=?))
                  AND NOT EXISTS(
                    SELECT 1 FROM {DELIVERY_TABLE} older
                    JOIN {EVENT_TABLE} oe ON oe.event_id=older.event_id
                    WHERE older.subscription_id=d.subscription_id
                      AND older.id<d.id
                      AND older.state IN ('pending','retry','inflight')
                      AND oe.expires_at>?
                  )
                ORDER BY d.id LIMIT ?""",
            (stamp, MAX_ATTEMPTS, stamp, stamp, stamp, limit),
        ).fetchall()
        result = []
        for row in rows:
            delivery_id, _, _, attempts, *_ = row
            next_attempt = int(attempts) + 1
            db.execute(
                f"UPDATE {DELIVERY_TABLE} SET state='inflight',attempts=?,lease_until=?,last_error=NULL WHERE id=?",
                (next_attempt, stamp + LEASE_SECONDS, delivery_id),
            )
            result.append(_claim_row(db, (*row[:3], next_attempt, *row[4:]), stamp))
        if savepoint is None:
            db.commit()
        else:
            db.execute("RELEASE SAVEPOINT " + savepoint)
        return result
    except Exception:
        if savepoint is None:
            db.rollback()
        else:
            db.execute("ROLLBACK TO SAVEPOINT " + savepoint)
            db.execute("RELEASE SAVEPOINT " + savepoint)
        raise


def acknowledge(
    db: sqlite3.Connection,
    *,
    delivery_id: int,
    subscription_id_value: str,
    success: bool,
    now: int | float | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Commit a provider result; failed claims remain retryable."""

    create(db)
    if type(delivery_id) is not int or delivery_id <= 0 or not _HEX64.fullmatch(subscription_id_value) or type(success) is not bool:
        raise ValueError("push acknowledgement")
    if error is not None and (not isinstance(error, str) or len(error) > 256):
        raise ValueError("push acknowledgement error")
    stamp = time.time() if now is None else _now(now)
    row = db.execute(
        f"SELECT state,attempts,event_id FROM {DELIVERY_TABLE} WHERE id=? AND subscription_id=?",
        (delivery_id, subscription_id_value),
    ).fetchone()
    if row is None:
        raise ValueError("push delivery missing")
    state, attempts, event_id = row
    if state == "delivered":
        return {"version": VERSION, "deliveryId": delivery_id, "state": state, "eventId": event_id, "idempotent": True, "ecologyWrites": False}
    if state in ("dead", "superseded", "expired"):
        return {"version": VERSION, "deliveryId": delivery_id, "state": state, "eventId": event_id, "idempotent": True, "ecologyWrites": False}
    if state != "inflight":
        raise ValueError("push acknowledgement state")
    if success:
        db.execute(
            f"UPDATE {DELIVERY_TABLE} SET state='delivered',lease_until=NULL,last_error=NULL,delivered_at=? WHERE id=? AND subscription_id=? AND state='inflight'",
            (stamp, delivery_id, subscription_id_value),
        )
        if db.execute("SELECT changes()").fetchone()[0] != 1:
            raise ValueError("push acknowledgement race")
        result_state = "delivered"
    else:
        if attempts >= MAX_ATTEMPTS:
            result_state = "dead"
            next_attempt = stamp
        else:
            result_state = "retry"
            next_attempt = stamp + _backoff(attempts)
        db.execute(
            f"UPDATE {DELIVERY_TABLE} SET state=?,next_attempt=?,lease_until=NULL,last_error=? WHERE id=? AND subscription_id=? AND state='inflight'",
            (result_state, next_attempt, error or "provider_failure", delivery_id, subscription_id_value),
        )
        if db.execute("SELECT changes()").fetchone()[0] != 1:
            raise ValueError("push acknowledgement race")
    return {"version": VERSION, "deliveryId": delivery_id, "state": result_state, "eventId": event_id, "attempt": attempts, "ecologyWrites": False}


def sweep(db: sqlite3.Connection, *, now: int | float | None = None) -> dict[str, int]:
    """Requeue expired leases and close expired events without deleting proof."""

    create(db)
    stamp = time.time() if now is None else _now(now)
    requeued = db.execute(
        f"""UPDATE {DELIVERY_TABLE} SET state=CASE WHEN attempts>=? THEN 'dead' ELSE 'retry' END,
                next_attempt=?,lease_until=NULL,last_error=CASE WHEN attempts>=? THEN 'attempt_limit' ELSE 'lease_expired' END
            WHERE state='inflight' AND lease_until IS NOT NULL AND lease_until<=?""",
        (MAX_ATTEMPTS, stamp, MAX_ATTEMPTS, stamp),
    ).rowcount
    expired = db.execute(
        f"""UPDATE {DELIVERY_TABLE} SET state='expired',lease_until=NULL,last_error='event_expired'
            WHERE state IN ('pending','retry','inflight') AND event_id IN
              (SELECT event_id FROM {EVENT_TABLE} WHERE expires_at<=?)""",
        (stamp,),
    ).rowcount
    return {"requeued": int(requeued), "expired": int(expired)}


def prune(db: sqlite3.Connection, *, before: int | float, limit: int = 256) -> dict[str, int]:
    """Explicit maintenance only; never runs during claim or enqueue."""

    create(db)
    stamp = _now(before)
    if type(limit) is not int or not 1 <= limit <= 4096:
        raise ValueError("push prune limit")
    rows = db.execute(
        f"SELECT event_id FROM {EVENT_TABLE} WHERE expires_at<? AND event_id NOT IN (SELECT event_id FROM {DELIVERY_TABLE} WHERE state IN ('pending','retry','inflight')) ORDER BY expires_at LIMIT ?",
        (stamp, limit),
    ).fetchall()
    for (event_id,) in rows:
        db.execute(f"DELETE FROM {DELIVERY_TABLE} WHERE event_id=?", (event_id,))
        db.execute(f"DELETE FROM {EVENT_TABLE} WHERE event_id=?", (event_id,))
    return {"events": len(rows)}


def status(db: sqlite3.Connection) -> dict[str, Any]:
    create(db)
    subscriptions = db.execute(
        f"SELECT COUNT(*),COALESCE(SUM(enabled),0) FROM {SUBSCRIPTION_TABLE}"
    ).fetchone()
    delivery_counts = {
        state: int(db.execute(f"SELECT COUNT(*) FROM {DELIVERY_TABLE} WHERE state=?", (state,)).fetchone()[0])
        for state in ("pending", "retry", "inflight", "delivered", "dead", "superseded", "expired")
    }
    return {
        "version": VERSION,
        "subscriptions": int(subscriptions[0]),
        "enabledSubscriptions": int(subscriptions[1]),
        "events": _count(db, EVENT_TABLE),
        "deliveries": delivery_counts,
        "ecologyWrites": False,
    }

