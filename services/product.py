"""Pi-side product projections: backups, life passports and local diagnostics.

These endpoints are deliberately read-only.  World backup/recovery remains the
explicit offline operation in :mod:`services.world_backup`; a phone query can
inspect a bounded manifest but cannot copy over a live world or start a restore.
"""

from __future__ import annotations

import hashlib
import os
import uuid
from pathlib import Path
from typing import Any, Mapping

from . import intelligence
from .mesh import Mesh
from .science import Science
from .science_pack import SciencePackRegistry
from .world_backup import allowed_paths, validate_worlds
from .world_store import WorldStore

VERSION = 1
MAX_FILES = 300
MAX_FILE_BYTES = 64 * 1024 * 1024


def _sha256_file(path: Path) -> str:
    before = path.stat().st_size
    if before > MAX_FILE_BYTES:
        raise ValueError("product backup file capacity")
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    if path.stat().st_size != before:
        raise ValueError("product backup file changed")
    return digest.hexdigest()


def _uuid(value: Any) -> str:
    if not isinstance(value, str) or len(value) > 128:
        raise ValueError("product uuid")
    try:
        return str(uuid.UUID(value))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValueError("product uuid") from exc


def status(worlds) -> dict[str, Any]:
    listing = worlds.summary()
    science = Science(worlds.root).status()
    mesh = Mesh(worlds.root).projection()
    cognition = intelligence.status(worlds)
    return {
        "version": VERSION,
        "worlds": listing,
        "science": science,
        "sciencePack": SciencePackRegistry(worlds.root).status(),
        "mesh": mesh,
        "intelligence": cognition,
        "privacy": {
            "hardwareUpload": False,
            "preciseLocationUpload": False,
            "privateFilesUpload": False,
            "diagnosticsLocalOnly": True,
        },
        "ecologyWrites": False,
    }


def backup_manifest(worlds) -> dict[str, Any]:
    state = worlds.read()
    if state["pending"] or (state.get("last") or {}).get("state") == "activating":
        return {"version": VERSION, "state": "blocked_transition", "ecologyWrites": False}
    records = []
    for relative in sorted(allowed_paths(worlds, state)):
        path = worlds.root / relative
        if not path.is_file() or path.is_symlink():
            continue
        if len(records) >= MAX_FILES:
            raise ValueError("product backup manifest capacity")
        records.append({"path": relative, "bytes": path.stat().st_size, "sha256": _sha256_file(path)})
    try:
        validate_worlds(worlds.root)
        validation = "valid"
    except (OSError, ValueError, KeyError, TypeError):
        validation = "blocked"
    return {
        "version": VERSION,
        "state": validation,
        "worldCount": len(state["worlds"]),
        "archivedCount": len(state.get("archived", {})),
        "files": records,
        "includesTrustKeys": False,
        "includesPrivateFiles": False,
        "ecologyWrites": False,
    }


def life_passport(worlds, uid: str) -> dict[str, Any]:
    uid = _uuid(uid)
    manifest = worlds.read()
    snapshot = worlds.snapshot(manifest["active"])
    if not snapshot:
        raise ValueError("product world unavailable")
    data = snapshot["data"]
    creature = next((row for row in data.get("world", {}).get("creatures", []) if row.get("uuid") == uid), None)
    lineage = data.get("life", {}).get("lineage", {}).get(uid)
    if creature is None and lineage is None:
        raise ValueError("product resident unavailable")
    row = creature or lineage
    species = row.get("spec", {}).get("id") if isinstance(row.get("spec"), dict) else row.get("species_id")
    life = data.get("life", {})
    current = {
        "ageSeconds": creature.get("age_seconds"),
        "stage": creature.get("stage"),
        "healthIndex": creature.get("health"),
    } if creature is not None else None
    result = {
        "version": VERSION,
        "worldId": manifest["active"],
        "worldEpoch": manifest.get("activationEpoch", manifest["revision"]),
        "uuid": uid,
        "speciesId": species,
        "state": "living" if creature is not None else "deceased" if lineage.get("death_at") is not None else "removed",
        "bornAt": lineage.get("born_at") if isinstance(lineage, dict) else None,
        "deathAt": lineage.get("death_at") if isinstance(lineage, dict) else None,
        "removedAt": lineage.get("removed_at") if isinstance(lineage, dict) else None,
        "current": current,
        "parentsCount": len(lineage.get("parents", [])) if isinstance(lineage, dict) and isinstance(lineage.get("parents"), list) else 0,
        "childrenCount": len(lineage.get("children", [])) if isinstance(lineage, dict) and isinstance(lineage.get("children"), list) else 0,
        "generation": creature.get("generation") if creature is not None else lineage.get("generation") if isinstance(lineage, dict) else None,
        "birthsTotal": life.get("births"),
        "deathsTotal": life.get("deaths"),
        "historyScope": "committed_world_local",
        "ecologyWrites": False,
    }
    return result


def diagnostics() -> dict[str, Any]:
    try:
        from deployment.diagnostics import collect
        raw = collect()
    except (OSError, ValueError, KeyError, TypeError):
        raw = {}
    performance = raw.get("performance", {}) if isinstance(raw, dict) else {}
    safe = {key: performance[key] for key in ("fps", "memoryBytes", "savedAt", "saveErrors", "saveDurationMs", "timestamp", "quality") if key in performance}
    return {
        "version": VERSION,
        "scope": "local_redacted",
        "performance": safe,
        "hardwareUpload": False,
        "privateFilesUpload": False,
        "ecologyWrites": False,
    }


def query(command: Mapping[str, Any], worlds) -> dict[str, Any]:
    if not isinstance(command, Mapping) or not isinstance(command.get("op"), str):
        raise ValueError("product command")
    op = command["op"]
    if op == "product_status":
        if set(command) != {"op"}:
            raise ValueError("product status fields")
        return status(worlds)
    if op == "product_backup_manifest":
        if set(command) != {"op"}:
            raise ValueError("product backup fields")
        return backup_manifest(worlds)
    if op == "product_life_passport":
        if set(command) != {"op", "uuid"}:
            raise ValueError("product passport fields")
        return life_passport(worlds, command["uuid"])
    if op == "product_diagnostics":
        if set(command) != {"op"}:
            raise ValueError("product diagnostics fields")
        return diagnostics()
    if op == "product_experiment_preview":
        if set(command) != {"op"}:
            raise ValueError("product experiment fields")
        listing = worlds.summary()
        return {
            "version": VERSION,
            "state": "preview_only",
            "worlds": [{"id": row["id"], "config": row.get("config"), "population": row.get("population", 0), "state": row.get("state")} for row in listing["worlds"]],
            "writesAllowed": False,
            "ecologyWrites": False,
        }
    raise ValueError("product operation")

