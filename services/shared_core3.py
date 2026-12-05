"""CORE3 durable execution boundary for shared-world actions.

The V2 journal authenticates an ecological event, while the CORE3 ledger
binds that event to the SQLite snapshot that actually committed it.  The
ledger is deliberately stored in the same ``world.sqlite3`` transaction as
the snapshot and the V2 event.  A process crash therefore leaves either no
CORE3 row or a complete ``committed`` row; it cannot leave a successful
ecology write without an execution receipt.

This module does not grant authority.  Admission, ownership, resource and
Native checks remain in the existing V2/native paths.  CORE3 records the
result of those checks and fails closed when a caller claims Native evidence
without supplying it.  Legacy V2 callers are retained as ``reference``
authority until their runtime provides the corresponding Native evidence.
"""

from __future__ import annotations

import hashlib
import json
import math
import sqlite3
import time
from typing import Any, Mapping

from . import shared_contract as wire
from . import shared_transaction as tx

TABLE = "shared_core3_execution"
VERSION = 1
MAX_BYTES = 64 * 1024
MAX_ROWS = 16384
MAX_KIND = 64
PHASE_PREPARED = "prepared"
PHASE_COMMITTED = "committed"
PHASES = (PHASE_PREPARED, PHASE_COMMITTED)

FIELDS = {
    "version",
    "id",
    "requestDigest",
    "eventDigest",
    "kind",
    "subject",
    "source",
    "target",
    "scopeDigest",
    "baseHead",
    "deadline",
    "authority",
    "nativeRequired",
    "nativeDigest",
    "handoffDigest",
}


def _canonical(value: Any) -> bytes:
    return tx.canonical(value)


def _digest(value: Any) -> str:
    return hashlib.sha256(_canonical(value)).hexdigest()


def _optional_hex(value: Any, label: str) -> None:
    if value is not None and not wire.hex64(value):
        raise ValueError("core3 " + label)


def _number(value: Any, label: str, *, positive: bool = False) -> float:
    if type(value) not in (int, float) or not math.isfinite(value):
        raise ValueError("core3 " + label)
    if positive and value <= 0:
        raise ValueError("core3 " + label)
    return float(value)


def validate_envelope(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate the immutable execution envelope and return a copy."""

    if not isinstance(value, dict) or set(value) != FIELDS:
        raise ValueError("core3 execution envelope")
    if type(value["version"]) is not int or value["version"] != VERSION:
        raise ValueError("core3 execution version")
    for key in ("id", "requestDigest", "eventDigest", "scopeDigest"):
        if not wire.hex64(value[key]):
            raise ValueError("core3 execution " + key)
    if not isinstance(value["kind"], str) or not 1 <= len(value["kind"]) <= MAX_KIND:
        raise ValueError("core3 execution kind")
    if value["subject"] is not None and (not isinstance(value["subject"], str) or len(value["subject"]) > 128):
        raise ValueError("core3 execution subject")
    for key in ("source", "target"):
        _optional_hex(value[key], key)
    if type(value["baseHead"]) is not int or value["baseHead"] <= 0:
        raise ValueError("core3 execution base head")
    _number(value["deadline"], "deadline", positive=True)
    if value["authority"] not in ("native", "reference"):
        raise ValueError("core3 execution authority")
    if type(value["nativeRequired"]) is not bool:
        raise ValueError("core3 execution native requirement")
    _optional_hex(value["nativeDigest"], "native evidence")
    _optional_hex(value["handoffDigest"], "handoff evidence")
    if value["nativeRequired"] and (value["authority"] != "native" or value["nativeDigest"] is None):
        raise ValueError("core3 native evidence required")
    if value["authority"] == "native" and value["nativeDigest"] is None:
        raise ValueError("core3 native authority without evidence")
    raw = _canonical(value)
    if len(raw) > MAX_BYTES:
        raise ValueError("core3 execution envelope size")
    return dict(value)


def create(db: sqlite3.Connection) -> None:
    """Create the additive ledger schema inside the caller's transaction."""

    db.execute(
        f"""CREATE TABLE IF NOT EXISTS {TABLE}(
            id TEXT PRIMARY KEY,
            event_digest TEXT NOT NULL UNIQUE,
            envelope BLOB NOT NULL,
            envelope_digest TEXT NOT NULL,
            base_head INTEGER NOT NULL,
            snapshot_id INTEGER,
            snapshot_digest TEXT,
            phase TEXT NOT NULL CHECK(phase IN ('prepared','committed')),
            created_at REAL NOT NULL,
            committed_at REAL
        )"""
    )
    db.execute(f"CREATE INDEX IF NOT EXISTS {TABLE}_phase ON {TABLE}(phase)")


def envelope_digest(value: Mapping[str, Any]) -> str:
    return _digest(validate_envelope(dict(value)))


def _find(db: sqlite3.Connection, txid: str):
    row = db.execute(
        f"SELECT id,event_digest,envelope,envelope_digest,base_head,snapshot_id,snapshot_digest,phase,created_at,committed_at FROM {TABLE} WHERE id=?",
        (txid,),
    ).fetchone()
    if row is None:
        return None
    try:
        value = json.loads(row[2])
        checked = validate_envelope(value)
    except (json.JSONDecodeError, TypeError, ValueError) as exc:
        raise ValueError("core3 persisted envelope") from exc
    if (
        row[0] != checked["id"]
        or row[1] != checked["eventDigest"]
        or row[3] != envelope_digest(checked)
        or row[4] != checked["baseHead"]
        or row[7] not in PHASES
        or (row[7] == PHASE_PREPARED and (row[5] is not None or row[6] is not None or row[9] is not None))
        or (row[7] == PHASE_COMMITTED and (type(row[5]) is not int or row[5] <= row[4] or not wire.hex64(row[6]) or row[9] is None))
    ):
        raise ValueError("core3 persisted execution integrity")
    return {"id": row[0], "eventDigest": row[1], "envelope": checked, "envelopeDigest": row[3],
            "baseHead": row[4], "snapshotId": row[5], "snapshotDigest": row[6], "phase": row[7],
            "createdAt": row[8], "committedAt": row[9]}


def _event_body(event: Mapping[str, Any]) -> Mapping[str, Any] | None:
    """Find the signed offer body in resident/resource/contact events."""

    if not isinstance(event, dict):
        return None
    for key in ("capsule", "offer", "debit", "attempt", "result", "counterReceipt"):
        value = event.get(key)
        if isinstance(value, dict):
            found = _event_body(value)
            if found is not None:
                return found
            if isinstance(value.get("body"), dict):
                body = value["body"]
                if isinstance(body.get("offer"), dict) and isinstance(body["offer"].get("body"), dict):
                    return body["offer"]["body"]
                if "expiresAt" in body or "source" in body or "target" in body:
                    return body
    if "expiresAt" in event or "source" in event or "target" in event:
        return event
    return None


def _identity(body: Mapping[str, Any] | None, key: str) -> str | None:
    value = None if body is None else body.get(key)
    return value if wire.hex64(value) else None


def _scope_value(event: Mapping[str, Any], scope: Any) -> Any:
    if scope is not None:
        return scope
    for key in ("sourceScope", "targetScope"):
        if isinstance(event.get(key), dict):
            return event[key]
    body = _event_body(event)
    if isinstance(body, dict):
        for key in ("sourceScope", "targetScope"):
            if isinstance(body.get(key), dict):
                return body[key]
    return {"scope": "legacy-shared-v2"}


def _deadline(event: Mapping[str, Any], now: float) -> float:
    body = _event_body(event)
    value = body.get("expiresAt") if isinstance(body, dict) else None
    if type(value) in (int, float) and math.isfinite(value) and value > 0:
        return float(value)
    return now + 30.0


def make_envelope(
    event: Mapping[str, Any],
    base_head: int,
    *,
    request_digest: str | None = None,
    scope: Any = None,
    native_evidence: Any = None,
    handoff_evidence: Any = None,
    native_required: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    """Create a deterministic CORE3 envelope from an existing V2 event."""

    if not isinstance(event, dict) or not wire.hex64(event.get("id")) or not isinstance(event.get("kind"), str):
        raise ValueError("core3 event identity")
    if type(base_head) is not int or base_head <= 0:
        raise ValueError("core3 event base head")
    stamp = time.time() if now is None else _number(now, "clock")
    body = _event_body(event)
    native_digest = None if native_evidence is None else _digest(native_evidence)
    handoff_digest = None if handoff_evidence is None else _digest(handoff_evidence)
    value = {
        "version": VERSION,
        "id": event["id"],
        "requestDigest": request_digest or _digest(event),
        "eventDigest": _digest(event),
        "kind": event["kind"],
        "subject": event.get("subject"),
        "source": _identity(body, "source"),
        "target": _identity(body, "target"),
        "scopeDigest": _digest(_scope_value(event, scope)),
        "baseHead": base_head,
        "deadline": _deadline(event, stamp),
        "authority": "native" if native_digest is not None else "reference",
        "nativeRequired": native_required,
        "nativeDigest": native_digest,
        "handoffDigest": handoff_digest,
    }
    return validate_envelope(value)


def prepare_in_transaction(
    db: sqlite3.Connection,
    envelope: Mapping[str, Any],
    *,
    current_head: int,
    now: float | None = None,
) -> dict[str, Any]:
    """Record the pre-commit boundary while the WorldStore write is open."""

    value = validate_envelope(dict(envelope))
    if type(current_head) is not int or current_head != value["baseHead"]:
        raise ValueError("core3 stale execution head")
    stamp = time.time() if now is None else _number(now, "clock")
    if stamp > value["deadline"]:
        raise ValueError("core3 execution expired")
    create(db)
    pending = db.execute(f"SELECT id FROM {TABLE} WHERE phase=? LIMIT 1", (PHASE_PREPARED,)).fetchone()
    if pending is not None:
        raise ValueError("core3 unresolved execution")
    if db.execute(f"SELECT COUNT(*) FROM {TABLE}").fetchone()[0] >= MAX_ROWS:
        raise ValueError("core3 execution capacity")
    old = _find(db, value["id"])
    digest = envelope_digest(value)
    if old is not None:
        if old["envelopeDigest"] != digest:
            raise ValueError("core3 execution ID conflict")
        if old["phase"] == PHASE_COMMITTED:
            raise ValueError("core3 execution already committed")
        raise ValueError("core3 unresolved execution")
    duplicate = db.execute(f"SELECT id FROM {TABLE} WHERE event_digest=?", (value["eventDigest"],)).fetchone()
    if duplicate is not None:
        raise ValueError("core3 event already committed or staged")
    db.execute(
        f"INSERT INTO {TABLE}(id,event_digest,envelope,envelope_digest,base_head,phase,created_at) VALUES(?,?,?,?,?,?,?)",
        (value["id"], value["eventDigest"], _canonical(value), digest, value["baseHead"], PHASE_PREPARED, stamp),
    )
    return {"id": value["id"], "phase": PHASE_PREPARED, "envelopeDigest": digest}


def commit_in_transaction(
    db: sqlite3.Connection,
    txid: str,
    snapshot_id: int,
    snapshot_digest: str,
    *,
    now: float | None = None,
) -> dict[str, Any]:
    """Close the CORE3 row after the snapshot and event are present."""

    if not wire.hex64(txid) or type(snapshot_id) is not int or snapshot_id <= 0 or not wire.hex64(snapshot_digest):
        raise ValueError("core3 commit receipt")
    row = _find(db, txid)
    if row is None:
        raise ValueError("core3 execution missing")
    if row["phase"] != PHASE_PREPARED:
        if row["phase"] == PHASE_COMMITTED and row["snapshotId"] == snapshot_id and row["snapshotDigest"] == snapshot_digest:
            return row
        raise ValueError("core3 execution phase")
    stored = db.execute("SELECT digest FROM snapshots WHERE id=?", (snapshot_id,)).fetchone()
    if stored is None or stored[0] != snapshot_digest:
        raise ValueError("core3 snapshot binding")
    stamp = time.time() if now is None else _number(now, "clock")
    db.execute(
        f"UPDATE {TABLE} SET snapshot_id=?,snapshot_digest=?,phase=?,committed_at=? WHERE id=? AND phase=?",
        (snapshot_id, snapshot_digest, PHASE_COMMITTED, stamp, txid, PHASE_PREPARED),
    )
    if db.execute("SELECT changes()").fetchone()[0] != 1:
        raise ValueError("core3 commit race")
    return _find(db, txid)


def audit(db: sqlite3.Connection, *, allow_prepared: bool = False) -> list[dict[str, Any]]:
    """Verify every retained execution row and return its public projection."""

    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        return []
    rows = db.execute(f"SELECT id FROM {TABLE} ORDER BY created_at,id").fetchall()
    result = []
    for (txid,) in rows:
        row = _find(db, txid)
        if row is None:
            raise ValueError("core3 missing execution")
        if row["phase"] == PHASE_PREPARED and not allow_prepared:
            raise ValueError("core3 unresolved execution")
        if row["phase"] == PHASE_COMMITTED:
            # A retained execution may outlive the bounded snapshot window;
            # when the row is still present, verify the exact digest.
            snapshot = db.execute("SELECT digest FROM snapshots WHERE id=?", (row["snapshotId"],)).fetchone()
            if snapshot is not None and snapshot[0] != row["snapshotDigest"]:
                raise ValueError("core3 committed snapshot digest")
        result.append({"id": row["id"], "kind": row["envelope"]["kind"], "phase": row["phase"],
                       "baseHead": row["baseHead"], "snapshotId": row["snapshotId"],
                       "authority": row["envelope"]["authority"]})
    return result


def recovery_status(db: sqlite3.Connection) -> dict[str, Any]:
    """Return a fail-closed startup status without mutating the database."""

    rows = audit(db, allow_prepared=True)
    pending = [row for row in rows if row["phase"] == PHASE_PREPARED]
    return {"version": VERSION, "ok": not pending, "pending": pending, "committed": len(rows) - len(pending)}


def require_recovered(db: sqlite3.Connection) -> dict[str, Any]:
    status = recovery_status(db)
    if not status["ok"]:
        raise ValueError("core3 recovery required")
    return status


def handoff_pair(source: Mapping[str, Any], target: Mapping[str, Any]) -> dict[str, Any]:
    """Verify the exact export/import identity shared by two owner ledgers."""

    left = validate_envelope(dict(source))
    right = validate_envelope(dict(target))
    if left["kind"] != "export" or right["kind"] != "import":
        raise ValueError("core3 handoff direction")
    if (left["id"], left["subject"], left["handoffDigest"]) != (right["id"], right["subject"], right["handoffDigest"]):
        raise ValueError("core3 handoff identity")
    if left["source"] != right["target"] or left["target"] != right["source"]:
        raise ValueError("core3 handoff owners")
    return {"version": VERSION, "id": left["id"], "subject": left["subject"],
            "source": left["source"], "target": left["target"], "handoffDigest": left["handoffDigest"]}


def clear(db: sqlite3.Connection) -> None:
    """Clear only as part of the existing explicit destructive reset."""

    if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (TABLE,)).fetchone():
        db.execute(f"DELETE FROM {TABLE}")

