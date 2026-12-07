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
import shutil
import tempfile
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
MAX_PEER_CONTENT = 512
MAX_RELAY_HOPS = 3
MIN_PEER_LEASE = 5.0
MAX_PEER_LEASE = 24 * 60 * 60.0
MODES = frozenset(("offline", "lan", "mesh"))
PACK_TYPES = frozenset(("science", "neonpack", "software"))
PEER_TRANSPORTS = frozenset(("lan", "mesh"))
PEER_CAPABILITIES = frozenset(("mesh-v1", "science-content-v1", "science-auto-v1", "science-tls-v1", "neonpack-content-v1", "software-content-v1"))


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


def _peer_id(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("mesh peer id")
    try:
        result = str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("mesh peer id") from exc
    if result != value.lower():
        raise ValueError("mesh peer id")
    return result


def _peer_digest(value: Any) -> str:
    if not isinstance(value, str) or len(value) != 64 or any(ch not in "0123456789abcdef" for ch in value):
        raise ValueError("mesh peer identity")
    return value


def _peer_capabilities(value: Any) -> list[str]:
    if not isinstance(value, list) or not 1 <= len(value) <= len(PEER_CAPABILITIES) or len(set(value)) != len(value) or any(item not in PEER_CAPABILITIES for item in value):
        raise ValueError("mesh peer capabilities")
    return sorted(value)


def _peer_content(value: Any) -> list[str]:
    if not isinstance(value, list) or len(value) > MAX_PEER_CONTENT or len(set(value)) != len(value):
        raise ValueError("mesh peer content")
    return sorted(_hash(item) for item in value)


def _peer_record(value: Any) -> dict[str, Any]:
    required = {"identityDigest", "transport", "capabilities", "contentHashes", "firstSeen", "lastSeen", "expiresAt", "status", "verified"}
    if not isinstance(value, dict) or set(value) != required:
        raise ValueError("mesh peer record")
    _peer_digest(value["identityDigest"])
    if value["transport"] not in PEER_TRANSPORTS:
        raise ValueError("mesh peer transport")
    _peer_capabilities(value["capabilities"])
    _peer_content(value["contentHashes"])
    if type(value["firstSeen"]) not in (int, float) or type(value["lastSeen"]) not in (int, float) or type(value["expiresAt"]) not in (int, float) or not 0 < value["firstSeen"] <= value["lastSeen"] <= value["expiresAt"]:
        raise ValueError("mesh peer lease")
    if value["status"] != "observed" or type(value["verified"]) is not bool or value["verified"]:
        raise ValueError("mesh peer trust")
    return value


class Mesh:
    def __init__(self, root: str | Path, clock=time.time):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.path = self.root / FILE
        self.lock_path = self.root / "mesh.lock"
        self.cache_lock_path = self.root / "mesh-cache.lock"
        self.cache_root = self.root / "mesh-content"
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
        for peer_id, row in value["peers"].items():
            _peer_id(peer_id)
            _peer_record(row)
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

    @contextmanager
    def cache_locked(self):
        """Serialize cache writes independently from the metadata lock."""
        self.root.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.cache_lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def _cache_path(self, content_hash: str) -> Path:
        return self.cache_root / _hash(content_hash)

    def _ensure_cache_root(self, *, create: bool = False) -> None:
        """Keep the content cache inside the MESH root.

        A user-provided symlink here would otherwise make an apparently local
        stage write outside the aquarium data directory.  The cache is
        optional, so a malformed directory fails closed rather than being
        repaired or followed.
        """
        if self.cache_root.is_symlink():
            raise ValueError("mesh cache root")
        if self.cache_root.exists() and not self.cache_root.is_dir():
            raise ValueError("mesh cache root")
        if create:
            self.cache_root.mkdir(parents=True, exist_ok=True, mode=0o700)
        if self.cache_root.exists():
            mode = self.cache_root.stat().st_mode & 0o777
            if mode & 0o077:
                raise ValueError("mesh cache permissions")

    def _cached_bytes(self) -> int:
        if not self.cache_root.is_dir() or self.cache_root.is_symlink():
            return 0
        total = 0
        try:
            paths = self.cache_root.iterdir()
            for path in paths:
                if path.is_file() and not path.is_symlink() and len(path.name) == 64:
                    try:
                        total += path.stat().st_size
                    except OSError:
                        continue
        except OSError:
            return total
        return total

    def _cache_entry(self, content_hash: str) -> bool:
        path = self._cache_path(content_hash)
        try:
            return path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_CACHE_BYTES
        except OSError:
            return False

    def touch_cached(self, content_hash: str) -> bool:
        """Record a bounded local access without changing signed metadata.

        The directory's ``lastSeen`` value describes advertisement freshness,
        not use.  A separate file timestamp lets cache pressure protect a
        frequently served blob while keeping the signed content record
        immutable and replay-safe.
        """
        content_hash = _hash(content_hash)
        with self.cache_locked():
            self._ensure_cache_root(create=False)
            path = self._cache_path(content_hash)
            if path.is_symlink() or not path.is_file():
                return False
            try:
                os.utime(path, None)
            except OSError:
                return False
            return True

    def _cache_matches(self, content_hash: str) -> bool:
        path = self._cache_path(content_hash)
        if not self._cache_entry(content_hash):
            return False
        digest = hashlib.sha256()
        try:
            with path.open("rb") as stream:
                while chunk := stream.read(1024 * 1024):
                    digest.update(chunk)
        except OSError:
            return False
        return digest.hexdigest() == content_hash

    def _remove_cached_if_unadvertised(self, content_hash: str) -> bool:
        """Remove one cache blob only after the metadata commit retired it.

        The metadata journal is the authority.  Re-checking it while holding
        the independent cache lock prevents a concurrent stage/advertise from
        losing a freshly committed replacement during revocation cleanup.
        """
        content_hash = _hash(content_hash)
        with self.cache_locked():
            self._ensure_cache_root(create=False)
            try:
                state = self.read()
            except (OSError, ValueError):
                return False
            if content_hash in state.get("content", {}):
                return False
            path = self._cache_path(content_hash)
            if path.is_symlink() or not path.is_file():
                return False
            try:
                path.unlink()
            except OSError:
                return False
            return True

    def _orphan_cache_hashes(self) -> list[str]:
        """Return bounded, digest-shaped cache files not in the directory."""
        self._ensure_cache_root(create=False)
        if not self.cache_root.is_dir():
            return []
        try:
            state = self.read()
        except (OSError, ValueError):
            return []
        advertised = set(state.get("content", {}))
        result = []
        try:
            for path in self.cache_root.iterdir():
                if len(result) >= MAX_CONTENT:
                    break
                if path.is_symlink() or not path.is_file():
                    continue
                try:
                    _hash(path.name)
                except ValueError:
                    continue
                if path.name not in advertised:
                    result.append(path.name)
        except OSError:
            return sorted(result)
        return sorted(result)

    def _cache_eviction_candidates(self, state: Mapping[str, Any], protected: set[str] | None = None) -> list[str]:
        """Return oldest advertised cache entries that may be re-fetched.

        Eviction removes only the local blob.  The signed directory metadata
        remains, so a later peer can re-fetch the same content without making
        a new advertisement or changing the ecology authority.
        """
        protected = set(protected or ())
        rows = []
        for content_hash, row in state.get("content", {}).items():
            if content_hash in protected or not isinstance(row, Mapping):
                continue
            if not self._cache_entry(content_hash):
                continue
            try:
                stamp = float(row.get("lastSeen", 0.0))
            except (TypeError, ValueError):
                stamp = 0.0
            try:
                # Use the newer of signed advertisement freshness and the
                # local access timestamp.  Missing/racing files remain
                # evictable and never block the bounded sweep.
                stamp = max(stamp, float(self._cache_path(content_hash).stat().st_mtime))
            except OSError:
                pass
            rows.append((stamp, content_hash))
        rows.sort(key=lambda item: (item[0], item[1]))
        return [content_hash for _stamp, content_hash in rows]

    def _remove_cached_if_advertised(self, content_hash: str) -> bool:
        """Evict one blob while retaining its signed directory metadata."""
        content_hash = _hash(content_hash)
        with self.cache_locked():
            self._ensure_cache_root(create=False)
            try:
                state = self.read()
            except (OSError, ValueError):
                return False
            if content_hash not in state.get("content", {}):
                return False
            path = self._cache_path(content_hash)
            if path.is_symlink() or not path.is_file():
                return False
            try:
                path.unlink()
            except OSError:
                return False
            return True

    def _evict_to_limit(self, required_bytes: int = 0, protected: set[str] | None = None) -> list[str]:
        """Evict oldest re-fetchable blobs until a pending write fits."""
        if type(required_bytes) is not int or required_bytes < 0:
            return []
        self._ensure_cache_root(create=False)
        try:
            state = self.read()
        except (OSError, ValueError):
            return []
        limit = int(state.get("cacheLimitBytes", 0))
        total = self._cached_bytes()
        need = max(0, total + required_bytes - limit)
        if need <= 0:
            return []
        removed: list[str] = []
        freed = 0
        for content_hash in self._cache_eviction_candidates(state, protected):
            path = self._cache_path(content_hash)
            try:
                size = path.stat().st_size
            except OSError:
                continue
            try:
                path.unlink()
            except OSError:
                continue
            removed.append(content_hash)
            freed += size
            if freed >= need:
                break
        return removed

    def projection(self) -> dict[str, Any]:
        if not self.enabled and not self.path.exists():
            return {
                "version": SCHEMA_VERSION,
                "state": "disabled",
                "defaultOn": True,
                "ecologyWrites": False,
                "nodeId": None,
                "identityDigest": None,
                "mode": "lan",
                "publicShare": False,
                "peerCount": 0,
                "observedPeerCount": 0,
                "contentCount": 0,
                "cachedContentCount": 0,
                "cachedBytes": 0,
                "cacheLimitBytes": 0,
                "transport": "none",
                "relay": {"enabled": False, "maxHops": 0, "requiresPinnedTLS": True},
                "hardwareDataUpload": False,
                "arbitraryProxy": False,
            }
        return self._projection_state(self.read())

    def sweep_expired(self) -> dict[str, Any]:
        """Drop expired leases and reclaim bounded orphan cache files."""
        if not self.enabled:
            projection = self.projection()
            return {**projection, "removed": 0, "revision": self.read().get("revision", 0) if self.path.exists() else 0}
        with self.locked():
            state = self.read()
            now = float(self.clock())
            peers = {peer_id: row for peer_id, row in state["peers"].items() if row["expiresAt"] > now}
            removed = len(state["peers"]) - len(peers)
            if removed:
                state["peers"] = peers
                state["revision"] += 1
                state["updatedAt"] = now
                atomic_json(self.path, state)
            result = {**self._projection_state(state), "revision": state["revision"], "removed": removed}
        orphaned = self._orphan_cache_hashes()
        for content_hash in orphaned:
            self._remove_cached_if_unadvertised(content_hash)
        result["cacheRemoved"] = sum(not self._cache_entry(content_hash) for content_hash in orphaned)
        try:
            state = self.read()
            need = max(0, self._cached_bytes() - int(state.get("cacheLimitBytes", 0)))
            eviction = []
            freed = 0
            if need > 0:
                for content_hash in self._cache_eviction_candidates(state):
                    try:
                        size = self._cache_path(content_hash).stat().st_size
                    except OSError:
                        continue
                    eviction.append(content_hash)
                    freed += size
                    if freed >= need:
                        break
        except (OSError, ValueError):
            eviction = []
        for content_hash in eviction:
            self._remove_cached_if_advertised(content_hash)
        result["cacheEvicted"] = sum(not self._cache_entry(content_hash) for content_hash in eviction)
        result["cachedBytes"] = min(MAX_CACHE_BYTES, self._cached_bytes())
        return result

    def _projection_state(self, state: dict[str, Any]) -> dict[str, Any]:
        if not self.enabled:
            return {
                "version": SCHEMA_VERSION,
                "state": "disabled",
                "defaultOn": True,
                "ecologyWrites": False,
                "nodeId": state["nodeId"],
                "identityDigest": state["identityDigest"],
                "mode": state["mode"],
                "publicShare": state["publicShare"],
                "peerCount": 0,
                "observedPeerCount": 0,
                "contentCount": 0,
                "cachedContentCount": 0,
                "cachedBytes": 0,
                "cacheLimitBytes": state["cacheLimitBytes"],
                "transport": "none",
                "relay": {"enabled": False, "maxHops": 0, "requiresPinnedTLS": True},
                "hardwareDataUpload": False,
                "arbitraryProxy": False,
            }
        mode = state["mode"]
        status = "offline" if mode == "offline" else "lan_ready" if mode == "lan" else "mesh_ready"
        now = float(self.clock())
        active_peers = sum(row["expiresAt"] > now for row in state["peers"].values())
        relay_enabled = mode != "offline"
        return {
            "version": SCHEMA_VERSION,
            "state": status,
            "defaultOn": True,
            "ecologyWrites": False,
            "nodeId": state["nodeId"],
            "identityDigest": state["identityDigest"],
            "mode": mode,
            "publicShare": state["publicShare"],
            "peerCount": active_peers,
            "observedPeerCount": len(state["peers"]),
            "contentCount": len(state["content"]),
            "cachedContentCount": sum(self._cache_entry(key) for key in state["content"]),
            "cachedBytes": min(MAX_CACHE_BYTES, self._cached_bytes()),
            "cacheLimitBytes": state["cacheLimitBytes"],
            "transport": "none" if mode == "offline" else "lan_content_tls" if mode == "lan" else "mesh_content_tls",
            "relay": {"enabled": relay_enabled, "maxHops": MAX_RELAY_HOPS if relay_enabled else 0, "requiresPinnedTLS": True},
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
        # Idempotency receipts are scoped to the authenticated owner as well
        # as the request body. Reusing a UUID from a different control lane
        # must never replay the first lane's result.
        digest = _digest({"owner": owner, "command": {k: command[k] for k in sorted(command) if k != "revision"}})
        with self.locked():
            state = self.read()
            replay = state["requests"].get(request_id)
            if replay is not None:
                if not isinstance(replay, dict) or replay.get("digest") != digest or not isinstance(replay.get("result"), dict):
                    raise ValueError("mesh request conflict")
                return dict(replay["result"])
            if type(revision) is not int or revision != state["revision"]:
                raise ValueError("mesh revision conflict")
            updated = update(dict(state))
            if isinstance(updated, tuple) and len(updated) == 2:
                next_state, result_extra = updated
            else:
                next_state, result_extra = updated, {}
            if not isinstance(next_state, dict) or not isinstance(result_extra, dict):
                raise ValueError("mesh mutation result")
            next_state["revision"] = state["revision"] + 1
            next_state["updatedAt"] = float(self.clock())
            result = {**self._projection_state(next_state), "revision": next_state["revision"], "requestId": request_id}
            result.update(result_extra)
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
                result = {k: result[k] for k in ("version", "state", "nodeId", "mode", "publicShare", "transport", "relay", "hardwareDataUpload", "arbitraryProxy")}
                result["protocols"] = ["mesh-v1", "mesh-relay-v1", "science-content-v1", "science-auto-v1", "science-tls-v1"]
            return result
        if op == "mesh_content_list":
            if set(command) != {"op"}:
                raise ValueError("mesh content query fields")
            if not self.enabled:
                return {"version": SCHEMA_VERSION, "state": "disabled", "content": [], "ecologyWrites": False}
            if not self.path.exists():
                return {"version": SCHEMA_VERSION, "content": [], "ecologyWrites": False}
            state = self.read()
            return {"version": SCHEMA_VERSION, "content": [{"hash": key, **row, "cached": self._cache_entry(key)} for key, row in sorted(state["content"].items())], "ecologyWrites": False}
        if op == "mesh_peers":
            if set(command) != {"op"}:
                raise ValueError("mesh peer query fields")
            if not self.enabled:
                return {"version": SCHEMA_VERSION, "state": "disabled", "peers": [], "ecologyWrites": False}
            if not self.path.exists():
                return {"version": SCHEMA_VERSION, "peers": [], "ecologyWrites": False}
            state = self.read()
            now = float(self.clock())
            peers = []
            for peer_id, row in sorted(state["peers"].items()):
                peers.append({"peerId": peer_id, **row, "active": row["expiresAt"] > now})
            return {"version": SCHEMA_VERSION, "peers": peers, "ecologyWrites": False}
        if op == "mesh_content_reconcile":
            fields = {"op", "peerId", "contentHashes"}
            if set(command) != fields:
                raise ValueError("mesh reconcile fields")
            peer_id = _peer_id(command["peerId"])
            remote = set(_peer_content(command["contentHashes"]))
            if not self.enabled:
                return {
                    "version": SCHEMA_VERSION,
                    "state": "disabled",
                    "peerId": peer_id,
                    "localMissing": [],
                    "peerMissing": [],
                    "relay": {"eligible": False, "maxHops": 0, "requiresPinnedTLS": True, "contentHashes": []},
                    "transferAllowed": False,
                    "ecologyWrites": False,
                }
            state = self.read()
            record = state["peers"].get(peer_id)
            if record is None:
                raise ValueError("mesh peer unavailable")
            local = set(state["content"])
            local_missing = sorted(remote - local)
            peer_missing = sorted(local - remote)
            now = float(self.clock())
            active = record["expiresAt"] > now
            capabilities = set(record["capabilities"])
            relay_capable = (
                active
                and state["mode"] != "offline"
                and "mesh-v1" in capabilities
                and bool(capabilities & {"science-content-v1", "neonpack-content-v1", "software-content-v1"})
            )
            return {
                "version": SCHEMA_VERSION,
                "peerId": peer_id,
                "localMissing": local_missing,
                "peerMissing": peer_missing,
                # A peer observation is never itself a transfer grant.  The
                # route is only eligible; pinned TLS and signed-content gates
                # still decide whether a concrete manifest/chunk request may
                # proceed.
                "relay": {
                    "eligible": relay_capable and bool(local_missing),
                    "maxHops": MAX_RELAY_HOPS if relay_capable else 0,
                    "requiresPinnedTLS": True,
                    "contentHashes": local_missing[:MAX_PEER_CONTENT],
                },
                "transferAllowed": False,
                "ecologyWrites": False,
            }
        if op == "mesh_content_revoke":
            fields = {"op", "requestId", "revision", "contentHash"}
            if set(command) != fields:
                raise ValueError("mesh revoke fields")
            content_hash = _hash(command["contentHash"])

            def update(state):
                content = dict(state["content"])
                removed = content_hash in content
                cache_present = self._cache_entry(content_hash)
                content.pop(content_hash, None)
                return {**state, "content": content}, {"contentHash": content_hash, "removed": removed, "cacheWasPresent": cache_present}

            result = self._mutate(command, owner, update)
            # The metadata mutation is the durable revocation point.  Cleanup
            # is deliberately best-effort and rechecks metadata under the
            # cache lock, so a concurrent replacement cannot be deleted.
            self._remove_cached_if_unadvertised(content_hash)
            # Derive the public flag from current cache state rather than the
            # one-shot unlink return. Replaying the same request therefore
            # returns the same receipt after the blob has already gone.
            result["cachedRemoved"] = bool(result.pop("cacheWasPresent", False)) and not self._cache_entry(content_hash)
            result["cached"] = False
            return result
        if op == "mesh_cache_sweep":
            fields = {"op", "requestId", "revision"}
            if set(command) != fields:
                raise ValueError("mesh cache sweep fields")

            def update(state):
                # Cache files are not part of the JSON revision.  Only report
                # bounded candidates here; deletion happens after the
                # metadata request is durably recorded.  Advertised entries
                # are selected only when the configured byte limit is already
                # exceeded; their directory rows remain available for a later
                # signed re-fetch.
                orphaned = self._orphan_cache_hashes()
                need = max(0, self._cached_bytes() - int(state["cacheLimitBytes"]))
                selected = []
                freed = 0
                if need > 0:
                    for content_hash in self._cache_eviction_candidates(state, set(orphaned)):
                        try:
                            size = self._cache_path(content_hash).stat().st_size
                        except OSError:
                            continue
                        selected.append(content_hash)
                        freed += size
                        if freed >= need:
                            break
                return dict(state), {"orphaned": orphaned, "cacheEviction": selected}

            result = self._mutate(command, owner, update)
            orphaned = list(result.get("orphaned", []))[:MAX_CONTENT]
            for content_hash in orphaned:
                self._remove_cached_if_unadvertised(content_hash)
            # Count the bounded set that is no longer present. This remains
            # replay-stable even though the receipt was persisted before the
            # best-effort filesystem cleanup.
            removed = sum(not self._cache_entry(content_hash) for content_hash in orphaned)
            result["removed"] = removed
            result["orphaned"] = []
            selected = list(result.get("cacheEviction", []))[:MAX_CONTENT]
            for content_hash in selected:
                self._remove_cached_if_advertised(content_hash)
            result["evicted"] = sum(not self._cache_entry(content_hash) for content_hash in selected)
            result["cacheEviction"] = []
            result["cachedBytes"] = min(MAX_CACHE_BYTES, self._cached_bytes())
            return result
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
        if op == "mesh_peer_observe":
            fields = {"op", "requestId", "revision", "peerId", "identityDigest", "transport", "capabilities", "contentHashes", "leaseSeconds"}
            if set(command) != fields:
                raise ValueError("mesh peer observe fields")
            peer_id = _peer_id(command["peerId"])
            identity = _peer_digest(command["identityDigest"])
            if command["transport"] not in PEER_TRANSPORTS:
                raise ValueError("mesh peer transport")
            _peer_capabilities(command["capabilities"])
            _peer_content(command["contentHashes"])
            if type(command["leaseSeconds"]) not in (int, float) or not MIN_PEER_LEASE <= float(command["leaseSeconds"]) <= MAX_PEER_LEASE:
                raise ValueError("mesh peer lease")
            def update(state):
                if state["mode"] == "offline":
                    raise ValueError("mesh offline")
                if peer_id == state["nodeId"]:
                    raise ValueError("mesh self peer")
                peers = dict(state["peers"])
                if peer_id not in peers and len(peers) >= MAX_PEERS:
                    raise ValueError("mesh peer capacity")
                now = float(self.clock())
                previous = peers.get(peer_id)
                peers[peer_id] = {
                    "identityDigest": identity,
                    "transport": command["transport"],
                    "capabilities": _peer_capabilities(command["capabilities"]),
                    "contentHashes": _peer_content(command["contentHashes"]),
                    "firstSeen": previous["firstSeen"] if previous is not None else now,
                    "lastSeen": now,
                    "expiresAt": now + float(command["leaseSeconds"]),
                    "status": "observed",
                    "verified": False,
                }
                return {**state, "peers": peers}
            result = self._mutate(command, owner, update)
            return {**result, "peerId": peer_id, "peerState": "observed", "verified": False}
        if op == "mesh_peer_revoke":
            fields = {"op", "requestId", "revision", "peerId"}
            if set(command) != fields:
                raise ValueError("mesh peer revoke fields")
            peer_id = _peer_id(command["peerId"])
            def update(state):
                peers = dict(state["peers"])
                removed = peer_id in peers
                peers.pop(peer_id, None)
                return {**state, "peers": peers}, {"peerId": peer_id, "removed": removed}
            result = self._mutate(command, owner, update)
            return result
        if op == "mesh_peer_sweep":
            fields = {"op", "requestId", "revision"}
            if set(command) != fields:
                raise ValueError("mesh peer sweep fields")
            def update(state):
                now = float(self.clock())
                peers = {peer_id: row for peer_id, row in state["peers"].items() if row["expiresAt"] > now}
                return {**state, "peers": peers}, {"removed": len(state["peers"]) - len(peers)}
            return self._mutate(command, owner, update)
        raise ValueError("mesh operation")

    def stage_content(self, source: str | Path, content_hash: str, pack_type: str, content_version: str, *, owner: Any, expected_revision: int, request_id: str, public_key: str | Path | None = None, verifier=None) -> dict[str, Any]:
        """Atomically stage one verified aquarium-content blob into the cache.

        Science packs are verified with their Ed25519 public key. Other pack
        types require an explicit verifier; metadata alone is never treated as
        a signature. The cache contains only signed aquarium content.
        """
        self._owner(owner)
        if not self.enabled:
            raise ValueError("mesh disabled")
        if pack_type not in PACK_TYPES:
            raise ValueError("mesh content type")
        # Validate the destination boundary before inspecting or copying an
        # untrusted source.  A symlinked cache is never followed.
        self._ensure_cache_root(create=False)
        content_hash = _hash(content_hash)
        source = Path(source)
        if not source.is_file() or source.is_symlink():
            raise ValueError("mesh content source")
        size = source.stat().st_size
        if not 0 < size <= MAX_CACHE_BYTES:
            raise ValueError("mesh content size")
        if pack_type == "science":
            if public_key is None:
                raise ValueError("mesh science key required")
            from .science_pack import verify_pack
            verified = verify_pack(source, public_key)
            if verified["sha256"] != content_hash or verified["packageVersion"] != content_version:
                raise ValueError("mesh science content identity")
        elif verifier is None or verifier(source) is not True:
            raise ValueError("mesh content verifier required")
        digest = hashlib.sha256()
        with source.open("rb") as stream:
            while chunk := stream.read(1024 * 1024):
                digest.update(chunk)
        if digest.hexdigest() != content_hash:
            raise ValueError("mesh content digest")
        self._ensure_cache_root(create=True)
        destination = self._cache_path(content_hash)
        with self.cache_locked():
            self._ensure_cache_root(create=False)
            changed_cache = False
            if not self._cache_matches(content_hash):
                existing_bytes = 0
                if destination.is_file() and not destination.is_symlink():
                    existing_bytes = destination.stat().st_size
                projected_bytes = self._cached_bytes() - existing_bytes + size
                if projected_bytes > self.read()["cacheLimitBytes"]:
                    # Free only older, still-advertised blobs.  Their signed
                    # directory rows remain, so a later request can fetch
                    # them again; the in-flight target is always protected.
                    self._evict_to_limit(size - existing_bytes, {content_hash})
                    projected_bytes = self._cached_bytes() - existing_bytes + size
                    if projected_bytes > self.read()["cacheLimitBytes"]:
                        raise ValueError("mesh cache capacity")
                fd, temporary = tempfile.mkstemp(prefix=".mesh-content-", suffix=".pending", dir=self.cache_root)
                os.close(fd)
                temporary_path = Path(temporary)
                try:
                    with source.open("rb") as src, temporary_path.open("wb") as dst:
                        shutil.copyfileobj(src, dst, length=1024 * 1024)
                        dst.flush()
                        os.fsync(dst.fileno())
                    os.chmod(temporary_path, 0o600)
                    os.replace(temporary_path, destination)
                    changed_cache = True
                finally:
                    if temporary_path.exists():
                        temporary_path.unlink()
            try:
                result = self.command({"op": "mesh_content_advertise", "requestId": request_id, "revision": expected_revision, "contentHash": content_hash, "packType": pack_type, "bytes": size, "version": content_version, "signed": True}, owner=owner)
            except Exception:
                # The metadata mutation is the commit point.  Do not leave a
                # newly staged blob orphaned when its revision/request fence
                # rejects the advertisement.
                if changed_cache and destination.is_file() and not destination.is_symlink():
                    destination.unlink()
                raise
            return {**result, "cached": True, "cachePath": "mesh-content/" + content_hash}

