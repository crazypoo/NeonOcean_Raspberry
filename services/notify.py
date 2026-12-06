"""Pi-side notification queue adapter over PUSH v1.

The Pi owns subscriptions, committed event fan-out, leases and replay.  APNs
credentials and the provider HTTP request remain outside this repository's
ordinary node.  No operation in this module writes an ecology snapshot.
"""

from __future__ import annotations

import json
import sqlite3
import time
import uuid
from pathlib import Path
from typing import Any, Mapping

from . import push_v1

VERSION = 1
DB_NAME = "push.sqlite3"


def _request_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("notify request id")
    try:
        result = str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("notify request id") from exc
    if result != value.lower():
        raise ValueError("notify request id")
    return result


def _owner(owner: Any) -> None:
    if not isinstance(owner, str) or not owner or len(owner) > 128:
        raise ValueError("notify owner required")


class Notify:
    def __init__(self, root: str | Path, clock=time.time):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / DB_NAME
        self.clock = clock

    def _db(self, create: bool = True) -> sqlite3.Connection | None:
        if self.path.is_symlink():
            raise ValueError("notify database")
        if not create and not self.path.exists():
            return None
        if create:
            db = sqlite3.connect(self.path)
        else:
            db = sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)
        from .sqlite_budget import configure
        configure(db, readonly=not create)
        db.row_factory = sqlite3.Row
        if create:
            push_v1.create(db)
            db.execute("CREATE TABLE IF NOT EXISTS notify_requests(request_id TEXT PRIMARY KEY,digest TEXT NOT NULL,response TEXT NOT NULL,created_at REAL NOT NULL)")
            db.commit()
        return db

    def status(self) -> dict[str, Any]:
        db = self._db(create=False)
        if db is None:
            return {
                "version": VERSION,
                "available": True,
                "provider": "external_apns_not_configured",
                "subscriptions": 0,
                "enabledSubscriptions": 0,
                "events": 0,
                "deliveries": {key: 0 for key in ("pending", "retry", "inflight", "delivered", "dead", "superseded", "expired")},
                "providerCredentialsOnNode": False,
                "ecologyWrites": False,
            }
        try:
            tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
            if not {push_v1.SUBSCRIPTION_TABLE, push_v1.EVENT_TABLE, push_v1.DELIVERY_TABLE} <= tables:
                return {"version": VERSION, "available": True, "provider": "external_apns_not_configured", "subscriptions": 0, "enabledSubscriptions": 0, "events": 0, "deliveries": {key: 0 for key in ("pending", "retry", "inflight", "delivered", "dead", "superseded", "expired")}, "providerCredentialsOnNode": False, "ecologyWrites": False}
            subscriptions, enabled = db.execute(f"SELECT COUNT(*),COALESCE(SUM(enabled),0) FROM {push_v1.SUBSCRIPTION_TABLE}").fetchone()
            deliveries = {state: int(db.execute(f"SELECT COUNT(*) FROM {push_v1.DELIVERY_TABLE} WHERE state=?", (state,)).fetchone()[0]) for state in ("pending", "retry", "inflight", "delivered", "dead", "superseded", "expired")}
            return {
                "version": VERSION,
                "available": True,
                "provider": "external_apns_not_configured",
                "subscriptions": int(subscriptions),
                "enabledSubscriptions": int(enabled),
                "events": int(db.execute(f"SELECT COUNT(*) FROM {push_v1.EVENT_TABLE}").fetchone()[0]),
                "deliveries": deliveries,
                "providerCredentialsOnNode": False,
                "ecologyWrites": False,
            }
        finally:
            db.close()

    def sync_active(self, worlds, *, now: int | float | None = None) -> dict[str, Any]:
        """Synchronize only the currently committed world outbox.

        This is the supervisor-owned local worker seam.  It never sends a
        provider request and never opens the world database for writing.  A
        transition or a changed world fence causes the sidecar transaction to
        roll back, so events cannot be attributed to the wrong world epoch.
        """
        if worlds is None:
            return {"version": VERSION, "state": "unavailable", "ecologyWrites": False}
        state = worlds.read()
        if state["pending"] or (state.get("last") or {}).get("state") == "activating":
            return {"version": VERSION, "state": "blocked_transition", "ecologyWrites": False}
        world_id = state["active"]
        world_epoch = state.get("activationEpoch", state["revision"])
        source = worlds.world_root(world_id) / "world.sqlite3"
        if not source.is_file() or source.is_symlink():
            return {"version": VERSION, "state": "waiting_source", "worldId": world_id, "worldEpoch": world_epoch, "ecologyWrites": False}
        stamp = self.clock() if now is None else now
        db = self._db(create=True)
        try:
            db.execute("BEGIN IMMEDIATE")
            # A normal read-only URI observes committed WAL rows while the
            # engine is alive; immutable mode could incorrectly ignore a
            # committed WAL frame and make the notification projection stale.
            with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True, timeout=2.0) as source_db:
                sync = push_v1.sync_outbox(source_db, db, world_id=world_id, world_epoch=world_epoch, now=stamp)
            sweep = push_v1.sweep(db, now=stamp)
            latest = worlds.read()
            if latest["active"] != world_id or latest.get("activationEpoch", latest["revision"]) != world_epoch or latest["pending"] or (latest.get("last") or {}).get("state") == "activating":
                raise ValueError("notify world context changed")
            db.commit()
            return {"version": VERSION, "state": "synced", "worldId": world_id, "worldEpoch": world_epoch, "sync": sync, "sweep": sweep, "ecologyWrites": False}
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def _replay_or_begin(self, db, command: Mapping[str, Any]):
        request_id = _request_id(command.get("requestId"))
        digest = push_v1._digest({key: command[key] for key in sorted(command) if key != "requestId"})
        row = db.execute("SELECT digest,response FROM notify_requests WHERE request_id=?", (request_id,)).fetchone()
        if row is not None:
            if row[0] != digest:
                raise ValueError("notify request conflict")
            return request_id, digest, json.loads(row[1])
        return request_id, digest, None

    def _finish(self, db, request_id: str, digest: str, result: dict[str, Any]) -> dict[str, Any]:
        db.execute("INSERT INTO notify_requests(request_id,digest,response,created_at) VALUES(?,?,?,?)", (request_id, digest, json.dumps(result, sort_keys=True, separators=(",", ":"), allow_nan=False), float(self.clock())))
        db.execute("DELETE FROM notify_requests WHERE request_id NOT IN (SELECT request_id FROM notify_requests ORDER BY created_at DESC LIMIT 1024)")
        return result

    def _world_allowed(self, worlds, world_id: str, world_epoch: int) -> None:
        if worlds is None:
            return
        state = worlds.read()
        if world_id not in state["worlds"] and world_id not in state.get("archived", {}):
            raise ValueError("notify world unavailable")
        if type(world_epoch) is not int or not 0 <= world_epoch < 2_147_483_647:
            raise ValueError("notify world epoch")

    def command(self, command: Mapping[str, Any], owner: Any = None, worlds=None) -> dict[str, Any]:
        if not isinstance(command, Mapping) or not isinstance(command.get("op"), str):
            raise ValueError("notify command")
        op = command["op"]
        if op == "notify_status":
            if set(command) != {"op"}:
                raise ValueError("notify status fields")
            return self.status()
        if op == "notify_payload_preview":
            if set(command) != {"op", "event", "locale"}:
                raise ValueError("notify payload fields")
            return {"version": VERSION, "payload": push_v1.notification_payload(command["event"], command["locale"]), "ecologyWrites": False}
        _owner(owner)
        db = self._db(create=True)
        try:
            db.execute("BEGIN IMMEDIATE")
            request_id, digest, replay = self._replay_or_begin(db, command)
            if replay is not None:
                db.commit()
                return replay
            if op == "notify_subscription_register":
                fields = {"op", "requestId", "deviceId", "worldId", "worldEpoch", "platform", "environment", "endpoint", "locale", "eventKinds", "expectedRevision"}
                if set(command) != fields:
                    raise ValueError("notify register fields")
                self._world_allowed(worlds, command["worldId"], command["worldEpoch"])
                result = push_v1.register(db, device_id=command["deviceId"], world_id=command["worldId"], world_epoch=command["worldEpoch"], platform=command["platform"], environment=command["environment"], endpoint=command["endpoint"], locale=command["locale"], event_kinds=command["eventKinds"], now=self.clock(), expected_revision=command["expectedRevision"])
            elif op == "notify_subscription_toggle":
                fields = {"op", "requestId", "subscriptionId", "expectedRevision", "enabled"}
                if set(command) != fields:
                    raise ValueError("notify toggle fields")
                result = push_v1.set_enabled(db, command["subscriptionId"], expected_revision=command["expectedRevision"], enabled=command["enabled"], now=self.clock())
            elif op == "notify_claim":
                fields = {"op", "requestId", "limit"}
                if set(command) != fields:
                    raise ValueError("notify claim fields")
                result = {"version": VERSION, "claims": push_v1.claim(db, now=self.clock(), limit=command["limit"]), "ecologyWrites": False}
            elif op == "notify_ack":
                fields = {"op", "requestId", "deliveryId", "subscriptionId", "success", "error"}
                if set(command) != fields:
                    raise ValueError("notify ack fields")
                result = push_v1.acknowledge(db, delivery_id=command["deliveryId"], subscription_id_value=command["subscriptionId"], success=command["success"], now=self.clock(), error=command["error"])
            elif op == "notify_sync_outbox":
                fields = {"op", "requestId", "worldId", "worldEpoch"}
                if set(command) != fields or worlds is None:
                    raise ValueError("notify sync fields")
                self._world_allowed(worlds, command["worldId"], command["worldEpoch"])
                source = worlds.world_root(command["worldId"]) / "world.sqlite3"
                if not source.is_file() or source.is_symlink():
                    raise ValueError("notify source unavailable")
                with sqlite3.connect(source.resolve().as_uri() + "?mode=ro", uri=True) as source_db:
                    result = {"version": VERSION, "sync": push_v1.sync_outbox(source_db, db, world_id=command["worldId"], world_epoch=command["worldEpoch"], now=self.clock()), "ecologyWrites": False}
            else:
                raise ValueError("notify operation")
            self._finish(db, request_id, digest, result)
            db.commit()
            return result
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

