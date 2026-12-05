"""Default-on five-ocean provisioning over the existing world transaction.

The universe coordinator never writes an ecological snapshot.  It persists a
small plan, then asks :class:`services.worlds.Worlds` to perform one ordinary
create/switch transaction at a time.  A configured legacy world is adopted as
the selected ocean; an older unclassified world is preserved beside the five
new ocean worlds until its owner supplies only an ocean ID.
"""
import fcntl
import os
import sqlite3
import uuid
from contextlib import contextmanager
from copy import deepcopy
from pathlib import Path

from . import ocean_catalog
from .bootstrap import MODES, config_valid, token, valid_request_id
from .neonpack import atomic_json, strict_json

FILE = "universe-v1.json"
OCEANS = ("pacific", "atlantic", "indian", "arctic", "southern")
MAX_ATTEMPTS = 3


def _defaults():
    rows = ocean_catalog.query({"op": "ocean_catalog"})["oceans"]
    result = {row["id"]: row["defaultBiome"] for row in rows}
    if set(result) != set(OCEANS):
        raise ValueError("universe ocean catalog")
    return result


def _world_id(value):
    return value == "legacy" or valid_request_id(value)


def _base_config(ocean, mode, time_scale):
    config = {
        "catalogVersion": 1,
        "oceanId": ocean,
        "biomeId": _defaults()[ocean],
        "mode": mode,
        "timeScale": time_scale,
        "acceptProvisional": True,
    }
    # This deliberately uses the catalog seed cohort.  The current certified
    # release limit remains authoritative; the 200-resident goal is not enabled.
    config_valid(config)
    return config


class Universe:
    def __init__(self, worlds):
        self.worlds = worlds
        self.path = Path(worlds.root) / FILE
        self.lock_path = Path(worlds.root) / "universe.lock"

    @property
    def enabled(self):
        return os.getenv("NEONOCEAN_UNIVERSE", "1") != "0"

    @contextmanager
    def locked(self):
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self.lock_path.open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            yield

    def read(self):
        if not self.path.exists():
            return None
        if self.path.is_symlink() or self.path.stat().st_size > 32768:
            raise ValueError("universe plan file")
        value = strict_json(self.path.read_bytes())
        required = {
            "schemaVersion", "initialRequestId", "selectedOceanId",
            "selectedWorldId", "legacyWorldId", "oceans", "completed",
            "returnRequestId", "returnAttempts", "retryRequestId",
        }
        if not isinstance(value, dict) or set(value) != required or value["schemaVersion"] != 1:
            raise ValueError("universe plan schema")
        if value["selectedOceanId"] not in OCEANS or not _world_id(value["selectedWorldId"]):
            raise ValueError("universe selection")
        if value["legacyWorldId"] is not None and not _world_id(value["legacyWorldId"]):
            raise ValueError("universe legacy world")
        if value["initialRequestId"] is not None and not valid_request_id(value["initialRequestId"]):
            raise ValueError("universe request")
        if value["retryRequestId"] is not None and not valid_request_id(value["retryRequestId"]):
            raise ValueError("universe retry request")
        if not valid_request_id(value["returnRequestId"]):
            raise ValueError("universe return request")
        if type(value["completed"]) is not bool or type(value["returnAttempts"]) is not int or not 0 <= value["returnAttempts"] <= MAX_ATTEMPTS:
            raise ValueError("universe progress")
        rows = value["oceans"]
        if not isinstance(rows, dict) or set(rows) != set(OCEANS):
            raise ValueError("universe five oceans")
        world_ids = []
        for ocean in OCEANS:
            row = rows[ocean]
            if not isinstance(row, dict) or set(row) != {"worldId", "config", "attempts"}:
                raise ValueError("universe ocean row")
            if not _world_id(row["worldId"]) or type(row["attempts"]) is not int or not 0 <= row["attempts"] <= MAX_ATTEMPTS:
                raise ValueError("universe ocean progress")
            config_valid(row["config"])
            if row["config"]["oceanId"] != ocean:
                raise ValueError("universe ocean config")
            world_ids.append(row["worldId"])
        if len(set(world_ids)) != len(OCEANS) or rows[value["selectedOceanId"]]["worldId"] != value["selectedWorldId"]:
            raise ValueError("universe world mapping")
        if value["legacyWorldId"] is not None and value["legacyWorldId"] in world_ids:
            raise ValueError("universe legacy isolation")
        return value

    def _snapshot_config(self, key, manifest):
        snapshot = self.worlds.snapshot(key)
        config = snapshot.get("data", {}).get("bootstrap", {}).get("config")
        if config is None:
            config = manifest["worlds"].get(key, {}).get("config")
        if config is None:
            return snapshot, None
        config_valid(config)
        return snapshot, config

    def _mode_and_scale(self, snapshot):
        life = snapshot.get("data", {}).get("life", {})
        mode = life.get("mode") if life.get("mode") in MODES else "pet"
        scale = life.get("time_scale")
        if type(scale) is not int or not 1 <= scale <= 365:
            scale = 1
        return mode, scale

    def _new_plan(self, ocean_id=None, request_id=None):
        manifest = self.worlds.read()
        if manifest["pending"] or (manifest.get("last") or {}).get("state") == "activating":
            raise ValueError("universe world transition")
        active = manifest["active"]
        snapshot, active_config = self._snapshot_config(active, manifest)
        if not snapshot or snapshot.get("snapshotId") != snapshot.get("headSnapshotId"):
            return None
        if active_config is not None:
            selected = active_config["oceanId"]
            if ocean_id is not None and ocean_id != selected:
                raise ValueError("universe selection conflicts with world")
            selected_world = active
            legacy_world = None
            mode, scale = active_config["mode"], active_config["timeScale"]
        else:
            if ocean_id is None:
                return None
            if ocean_id not in OCEANS:
                raise ValueError("universe ocean")
            selected = ocean_id
            selected_world = None
            legacy_world = active
            mode, scale = self._mode_and_scale(snapshot)

        # Adopt at most one already configured world per basin.  The active
        # configured world always wins; unrelated/duplicate worlds are retained
        # but are never silently made canonical.
        existing = {}
        for key in sorted(manifest["worlds"]):
            if key == active and active_config is not None:
                existing[selected] = (key, deepcopy(active_config))
                continue
            try:
                _, config = self._snapshot_config(key, manifest)
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                continue
            if config is not None and config["oceanId"] not in existing:
                existing[config["oceanId"]] = (key, deepcopy(config))

        used = set(manifest["worlds"]) | set(manifest.get("archived", {}))
        rows = {}
        for ocean in OCEANS:
            if ocean in existing:
                key, config = existing[ocean]
            else:
                key = str(uuid.uuid4())
                while key in used:
                    key = str(uuid.uuid4())
                used.add(key)
                config = _base_config(ocean, mode, scale)
            rows[ocean] = {"worldId": key, "config": config, "attempts": 0}
        if selected_world is None:
            selected_world = rows[selected]["worldId"]
        state = {
            "schemaVersion": 1,
            "initialRequestId": request_id,
            "selectedOceanId": selected,
            "selectedWorldId": selected_world,
            "legacyWorldId": legacy_world,
            "oceans": rows,
            "completed": False,
            "returnRequestId": str(uuid.uuid4()),
            "returnAttempts": 0,
            "retryRequestId": None,
        }
        # Validate the complete persisted representation before publication.
        return state

    def _store_new(self, ocean_id=None, request_id=None):
        with self.locked():
            current = self.read()
            if current is not None:
                return current
            state = self._new_plan(ocean_id, request_id)
            if state is None:
                return None
            atomic_json(self.path, state)
            return self.read()

    def protected_world_ids(self):
        state = self.read()
        return set() if state is None else {row["worldId"] for row in state["oceans"].values()}

    def _inspect(self, state, manifest):
        completed = []
        incomplete = []
        errors = []
        for ocean in OCEANS:
            row = state["oceans"][ocean]
            key = row["worldId"]
            if key not in manifest["worlds"]:
                incomplete.append(ocean)
                continue
            try:
                snapshot, config = self._snapshot_config(key, manifest)
                if not snapshot:
                    incomplete.append(ocean)
                elif snapshot.get("snapshotId") != snapshot.get("headSnapshotId"):
                    errors.append((ocean, "world_head_invalid"))
                elif config != row["config"]:
                    errors.append((ocean, "world_config_mismatch"))
                else:
                    completed.append(ocean)
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                errors.append((ocean, "world_unavailable"))
        return completed, incomplete, errors

    def projection(self, manifest=None):
        enabled = self.enabled
        common = {"version": 1, "defaultOn": True, "enabledOceanIds": list(OCEANS)}
        if not enabled:
            return {**common, "state": "disabled", "completedOceanIds": [], "progress": 0}
        try:
            state = self.read()
            manifest = self.worlds.read() if manifest is None else manifest
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            return {**common, "state": "blocked", "completedOceanIds": [], "progress": 0, "error": "universe_state_unreadable"}
        if state is None:
            try:
                snapshot, config = self._snapshot_config(manifest["active"], manifest)
            except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
                return {**common, "state": "waiting", "completedOceanIds": [], "progress": 0}
            return {**common, "state": "selection_required" if snapshot and config is None else "waiting", "completedOceanIds": [], "progress": 0}
        completed, incomplete, errors = self._inspect(state, manifest)
        mapped = {ocean: state["oceans"][ocean]["worldId"] for ocean in OCEANS}
        current = next((ocean for ocean, key in mapped.items() if key == manifest["active"]), None)
        exhausted = next((ocean for ocean in incomplete if state["oceans"][ocean]["attempts"] >= MAX_ATTEMPTS), None)
        busy = bool(manifest["pending"] or (manifest.get("last") or {}).get("state") == "activating")
        error = errors[0][1] if errors else "retry_exhausted" if exhausted else None
        if error:
            status = "blocked"
        elif state["completed"] and len(completed) == len(OCEANS):
            status = "ready"
        elif len(completed) == len(OCEANS):
            status = "returning"
        else:
            status = "provisioning" if busy or incomplete else "blocked"
        result = {
            **common,
            "state": status,
            "selectedOceanId": state["selectedOceanId"],
            "selectedWorldId": state["selectedWorldId"],
            "currentOceanId": current,
            "worldIds": mapped,
            "completedOceanIds": completed,
            "progress": len(completed),
            "attempts": {ocean: state["oceans"][ocean]["attempts"] for ocean in OCEANS},
            "legacyWorldId": state["legacyWorldId"],
        }
        if error is not None:
            result["error"] = error
        return result

    def _bump(self, ocean=None, returning=False):
        with self.locked():
            state = self.read()
            if state is None:
                raise ValueError("universe plan missing")
            if returning:
                state["returnAttempts"] = min(MAX_ATTEMPTS, state["returnAttempts"] + 1)
            else:
                state["oceans"][ocean]["attempts"] = min(MAX_ATTEMPTS, state["oceans"][ocean]["attempts"] + 1)
            atomic_json(self.path, state)

    def tick(self):
        if not self.enabled:
            return self.projection()
        state = self.read()
        if state is None:
            state = self._store_new()
            if state is None:
                return self.projection()
        manifest = self.worlds.read()
        release = os.getenv("NEONOCEAN_RELEASE_ROOT")
        if manifest["pending"] or (manifest.get("last") or {}).get("state") == "activating" or (release and (Path(release) / "trial.json").exists()):
            return self.projection(manifest)
        completed, incomplete, errors = self._inspect(state, manifest)
        if errors:
            return self.projection(manifest)
        if incomplete:
            ocean = incomplete[0]
            row = state["oceans"][ocean]
            if row["attempts"] >= MAX_ATTEMPTS:
                return self.projection(manifest)
            command = {
                "op": "world_create",
                "requestId": row["worldId"],
                "revision": manifest["revision"],
                "config": row["config"],
                "previewToken": token(row["config"]),
            }
            result = self.worlds.command(command)
            if (result.get("pending") or {}).get("requestId") == row["worldId"]:
                self._bump(ocean=ocean)
            return self.projection()
        if not state["completed"]:
            if manifest["active"] != state["selectedWorldId"]:
                if state["returnAttempts"] >= MAX_ATTEMPTS:
                    return self.projection(manifest)
                command = {
                    "op": "world_switch",
                    "requestId": state["returnRequestId"],
                    "revision": manifest["revision"],
                    "worldId": state["selectedWorldId"],
                }
                result = self.worlds.command(command)
                if (result.get("pending") or {}).get("requestId") == state["returnRequestId"]:
                    self._bump(returning=True)
                return self.projection()
            with self.locked():
                latest = self.read()
                if latest is not None:
                    latest["completed"] = True
                    atomic_json(self.path, latest)
        return self.projection()

    def command(self, command):
        op = command.get("op")
        manifest = self.worlds.read()
        if op == "universe_initialize":
            expected = {"op", "requestId", "revision", "oceanId"}
            if set(command) != expected or not valid_request_id(command.get("requestId")) or command.get("oceanId") not in OCEANS:
                raise ValueError("universe initialize command")
            current = self.read()
            if current is not None:
                if current["initialRequestId"] == command["requestId"] and current["selectedOceanId"] == command["oceanId"]:
                    return self.projection(manifest)
                raise ValueError("universe already initialized")
            if command["revision"] != manifest["revision"] or manifest["pending"] or (manifest.get("last") or {}).get("state") == "activating" or not self.worlds.durable_head(manifest["active"]):
                raise ValueError("universe initialize revision")
            self._store_new(command["oceanId"], command["requestId"])
            return self.tick()
        if op == "universe_retry":
            expected = {"op", "requestId", "revision"}
            if set(command) != expected or not valid_request_id(command.get("requestId")):
                raise ValueError("universe retry command")
            if command["revision"] != manifest["revision"] or manifest["pending"] or (manifest.get("last") or {}).get("state") == "activating":
                raise ValueError("universe retry revision")
            with self.locked():
                state = self.read()
                if state is None or state["completed"]:
                    raise ValueError("universe retry unavailable")
                if state["retryRequestId"] == command["requestId"]:
                    return self.projection(manifest)
                state["retryRequestId"] = command["requestId"]
                for ocean in OCEANS:
                    key = state["oceans"][ocean]["worldId"]
                    if key not in manifest["worlds"] or not self.worlds.snapshot(key):
                        state["oceans"][ocean]["attempts"] = 0
                state["returnAttempts"] = 0
                atomic_json(self.path, state)
            return self.tick()
        raise ValueError("universe operation")
