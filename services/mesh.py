"""Bounded NeonOcean MESH identity and content-directory contract.

This module intentionally does not open sockets, proxy arbitrary traffic or
publish hardware metadata.  It persists only a node identity digest, an
explicit local sharing mode and signed-content metadata.  Transport and
Genesis/relay services can consume this projection later without changing the
ecology authority boundary.
"""

from __future__ import annotations

import hashlib
import fcntl
import os
import secrets
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Mapping

from .neonpack import atomic_json, canonical, strict_json

FILE = "mesh-v1.json"
SCHEMA_VERSION = 1
MAX_PEERS = 128
MAX_CONTENT = 512
MAX_REQUESTS = 256
MAX_CACHE_BYTES = 512 * 1024 * 1024
MODES = frozenset(("offline", "lan", "mesh"))
PACK_TYPES = frozenset(("science", "neonpack", "software"))


def _request_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("mesh request id")
    try:
        result = str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("mesh request id") from exc
    if result != value.lower():
        raise ValueError("mesh request id")
    return result


def _digest(value: Any) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()


def _hash(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError("mesh content hash")
    return value


class Mesh:
    def __init__(self, root: str | Path, clock=time.time):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / FILE
        self.lock_path = self.root / "mesh.lock"
        self.clock = clock

    @property
    def enabled(self) -> bool:
        return os.getenv("NEONOCEAN_MESH", "1") != "0"

    def _new(self) -> dict[str, Any]:
        identity = secrets.token_bytes(32)
        return {
            "schemaVersion": SCHEMA_VERSION,
            "revision": 0,
            "nodeId": str(uuid.uuid4()),
            "identityDigest": hashlib.sha256(b"NeonOcean-MESH-identity-v1:" + identity).hexdigest(),
            "mode": "lan",
            "publicShare": False,
            "cacheLimitBytes": 64 * 1024 * 1024,
            "peers": {},
            "content": {},
            "requests": {},
            "updatedAt": float(self.clock()),
        }

    def read(self) -> dict[str, Any]:
        if not self.path.exists():
            value = self._new()
            atomic_json(self.path, value)
            return value
        if self.path.is_symlink() or self.path.stat().st_size > 256 * 1024:
            raise ValueError("mesh state file")
        value = strict_json(self.path.read_bytes())
        required = {"schemaVersion", "revision", "nodeId", "identityDigest", "mode", "publicShare", "cacheLimitBytes", "peers", "content", "requests", "updatedAt"}
        if not isinstance(value, dict) or set(value) != required or value["schemaVersion"] != SCHEMA_VERSION:
            raise ValueError("mesh state schema")
        try:
            node_id = str(uuid.UUID(value["nodeId"]))
        except (ValueError, AttributeError, TypeError) as exc:
            raise ValueError("mesh node id") from exc
        if node_id != value["nodeId"].lower() or not isinstance(value["identityDigest"], str) or len(value["identityDigest"]) != 64 or any(ch not in "0123456789abcdef" for ch in value["identityDigest"]):
            raise ValueError("mesh identity")
        if value["mode"] not in MODES or type(value["publicShare"]) is not bool or type(value["revision"]) is not int or value["revision"] < 0:
            raise ValueError("mesh config")
        if type(value["cacheLimitBytes"]) is not int or not 0 <= value["cacheLimitBytes"] <= MAX_CACHE_BYTES:
            raise ValueError("mesh cache limit")
        if not isinstance(value["peers"], dict) or len(value["peers"]) > MAX_PEERS or not isinstance(value["content"], dict) or len(value["content"]) > MAX_CONTENT or not isinstance(value["requests"], dict) or len(value["requests"]) > MAX_REQUESTS:
            raise ValueError("mesh directory capacity")
        for key, row in value["content"].items():
            _hash(key)
            if not isinstance(row, dict) or set(row) != {"packType", "bytes", "version", "signed", "lastSeen"} or row["packType"] not in PACK_TYPES or type(row["bytes"]) is not int or not 0 < row["bytes"] <= MAX_CACHE_BYTES or not isinstance(row["version"], str) or not row["version"] or type(row["signed"]) is not bool:
                raise ValueError("mesh content entry")
        for request_id, row in value["requests"].items():
            _request_id(request_id)
            if not isinstance(row, dict) or set(row) != {"digest", "result"} or not isinstance(row["digest"], str) or len(row["digest"]) != 64 or any(ch not in "0123456789abcdef" for ch in row["digest"]) or not isinstance(row["result"], dict):
                raise ValueError("mesh request receipt")
        return value

    @contextmanager
    def locked(self):
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def projection(self) -> dict[str, Any]:
        if not self.enabled and not self.path.exists():
            return {"version": SCHEMA_VERSION, "state": "disabled", "defaultOn": True, "ecologyWrites": False, "nodeId": None, "mode": "lan", "publicShare": False, "peerCount": 0, "contentCount": 0}
        return self._projection_state(self.read())

    def _projection_state(self, state: dict[str, Any]) -> dict[str, Any]:
        if not self.enabled:
            return {"version": SCHEMA_VERSION, "state": "disabled", "defaultOn": True, "ecologyWrites": False, "nodeId": state["nodeId"], "mode": state["mode"], "publicShare": state["publicShare"], "peerCount": 0, "contentCount": 0}
        mode = state["mode"]
        status = "offline" if mode == "offline" else "lan_ready" if mode == "lan" else "mesh_ready"
        return {
            "version": SCHEMA_VERSION,
            "state": status,
            "defaultOn": True,
            "ecologyWrites": False,
            "nodeId": state["nodeId"],
            "identityDigest": state["identityDigest"],
            "mode": mode,
            "publicShare": state["publicShare"],
            "peerCount": len(state["peers"]),
            "contentCount": len(state["content"]),
            "cacheLimitBytes": state["cacheLimitBytes"],
            "transport": "none" if mode == "offline" else "lan_metadata_only" if mode == "lan" else "mesh_transport_pending",
            "hardwareDataUpload": False,
            "arbitraryProxy": False,
        }

    @staticmethod
    def _owner(owner: Any) -> None:
        if not isinstance(owner, str) or not owner or len(owner) > 128:
            raise ValueError("mesh owner required")

    def _mutate(self, command: Mapping[str, Any], owner: Any, update) -> dict[str, Any]:
        self._owner(owner)
        if not self.enabled:
            raise ValueError("mesh disabled")
        request_id = _request_id(command.get("requestId"))
        revision = command.get("revision")
        digest = _digest({k: command[k] for k in sorted(command) if k != "revision"})
        with self.locked():
            state = self.read()
            replay = state["requests"].get(request_id)
            if replay is not None:
                if not isinstance(replay, dict) or replay.get("digest") != digest or not isinstance(replay.get("result"), dict):
                    raise ValueError("mesh request conflict")
                return dict(replay["result"])
            if type(revision) is not int or revision != state["revision"]:
                raise ValueError("mesh revision conflict")
            next_state = update(dict(state))
            next_state["revision"] = state["revision"] + 1
            next_state["updatedAt"] = float(self.clock())
            result = {**self._projection_state(next_state), "revision": next_state["revision"], "requestId": request_id}
            requests = dict(state["requests"])
            requests[request_id] = {"digest": digest, "result": result}
            while len(requests) > MAX_REQUESTS:
                requests.pop(next(iter(requests)))
            next_state["requests"] = requests
            atomic_json(self.path, next_state)
            return result

    def command(self, command: Mapping[str, Any], owner: Any = None) -> dict[str, Any]:
        if not isinstance(command, Mapping):
            raise ValueError("mesh command")
        op = command.get("op")
        if op in ("mesh_status", "mesh_announce"):
            if set(command) != {"op"}:
                raise ValueError("mesh query fields")
            result = self.projection()
            if op == "mesh_announce":
                result = {k: result[k] for k in ("version", "state", "nodeId", "mode", "publicShare", "transport", "hardwareDataUpload", "arbitraryProxy")}
                result["protocols"] = ["mesh-v1", "science-content-v1"]
            return result
        if op == "mesh_content_list":
            if set(command) != {"op"}:
                raise ValueError("mesh content query fields")
            if not self.path.exists():
                return {"version": SCHEMA_VERSION, "content": [], "ecologyWrites": False}
            state = self.read()
            return {"version": SCHEMA_VERSION, "content": [{"hash": key, **row} for key, row in sorted(state["content"].items())], "ecologyWrites": False}
        if op == "mesh_configure":
            fields = {"op", "requestId", "revision", "mode", "publicShare", "cacheLimitBytes"}
            if set(command) != fields or command["mode"] not in MODES or type(command["publicShare"]) is not bool or type(command["cacheLimitBytes"]) is not int or not 0 <= command["cacheLimitBytes"] <= MAX_CACHE_BYTES:
                raise ValueError("mesh configure fields")
            if command["publicShare"] and command["mode"] != "mesh":
                raise ValueError("mesh public mode")
            return self._mutate(command, owner, lambda state: {**state, "mode": command["mode"], "publicShare": command["publicShare"], "cacheLimitBytes": command["cacheLimitBytes"]})
        if op == "mesh_content_advertise":
            fields = {"op", "requestId", "revision", "contentHash", "packType", "bytes", "version", "signed"}
            if set(command) != fields or command["packType"] not in PACK_TYPES or type(command["bytes"]) is not int or not 0 < command["bytes"] <= MAX_CACHE_BYTES or not isinstance(command["version"], str) or not command["version"] or type(command["signed"]) is not bool:
                raise ValueError("mesh content advertise fields")
            content_hash = _hash(command["contentHash"])
            if not command["signed"]:
                raise ValueError("mesh content must be signed")
            def update(state):
                content = dict(state["content"])
                if content_hash not in content and len(content) >= MAX_CONTENT:
                    raise ValueError("mesh content capacity")
                content[content_hash] = {"packType": command["packType"], "bytes": command["bytes"], "version": command["version"], "signed": True, "lastSeen": float(self.clock())}
                return {**state, "content": content}
            return self._mutate(command, owner, update)
        raise ValueError("mesh operation")

