"""Bounded, deterministic intelligence projections for the Pi authority.

The renderer/ecology engine remains the only writer of cognition, social and
adaptation state.  This module exposes species capabilities and explains
already-committed decisions from a snapshot; it never invents a motive and
never mutates a world.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

from . import observe_archive
from .neonpack import strict_json

VERSION = 1
MAX_COMPARE = 8
MAX_PROFILE_ROWS = 120
SPECIES_RE = re.compile(r"[a-z][a-z0-9_]{0,47}\Z")
DATA_ROOT = Path(__file__).resolve().parents[1] / "godot" / "data"


def _species(value: Any) -> str:
    if not isinstance(value, str) or not SPECIES_RE.fullmatch(value):
        raise ValueError("intelligence species")
    return value


@lru_cache(maxsize=1)
def _catalog() -> dict[str, dict[str, Any]]:
    raw = strict_json((DATA_ROOT / "species.json").read_bytes())
    if not isinstance(raw, list) or not 1 <= len(raw) <= MAX_PROFILE_ROWS:
        raise ValueError("intelligence species catalog")
    result: dict[str, dict[str, Any]] = {}
    for row in raw:
        if not isinstance(row, dict) or not isinstance(row.get("id"), str):
            raise ValueError("intelligence species row")
        sid = _species(row["id"])
        if sid in result:
            raise ValueError("intelligence duplicate species")
        result[sid] = row
    return result


def _profile(row: Mapping[str, Any]) -> dict[str, Any]:
    sid = row["id"]
    shape = row.get("shape")
    air_breather = shape in ("orca", "whale", "dolphin", "seal", "turtle", "humpback", "pilot", "sperm")
    echolocation = shape in ("orca", "whale", "dolphin", "humpback", "pilot", "sperm")
    electroreception = shape in ("shark",) or "shark" in sid
    camouflage = shape in ("squid", "octopus") or "octopus" in sid
    deep_pressure = shape in ("squid", "whale") or "deep" in sid
    cooperative = shape in ("orca", "dolphin", "humpback")
    school = bool(row.get("school"))
    social_style = "family" if cooperative else "school" if school else "solitary"
    senses = ["vision", "lateral_line"]
    if air_breather:
        senses.append("surface_pressure")
    if echolocation:
        senses.append("echolocation")
    if electroreception:
        senses.append("electroreception")
    if camouflage:
        senses.append("chromatic_camouflage")
    if deep_pressure:
        senses.append("pressure_gradient")
    return {
        "version": VERSION,
        "speciesId": sid,
        "shape": shape,
        "schooling": school,
        "senses": sorted(set(senses)),
        "motivationModel": {
            "energy": True,
            "hunger": bool(row.get("food")),
            "threatAvoidance": True,
            "exploration": not (shape in ("phyto", "seaweed", "coral", "anemone")),
            "reproduction": True,
        },
        "socialModel": {
            "style": social_style,
            "cooperativeHunt": cooperative,
            "parentalCare": air_breather or cooperative,
            "boundedRelationshipMemory": 8 if school or cooperative else 4,
        },
        "learningModel": {
            "enabled": True,
            "worldLocal": True,
            "maxRecords": 8,
            "decay": "bounded_world_clock",
            "crossWorldImport": False,
        },
        "hardConstraints": {
            "resourceConservation": True,
            "habitatAdmission": True,
            "lifeMode": True,
            "capacity": True,
        },
        "simulation": {
            "defaultOn": True,
            "model": "bounded_deterministic_reference",
            "nativeOwner": "ecology_engine",
            "scientificStatus": "simulation_approximation",
        },
    }


def profile(species_id: str) -> dict[str, Any]:
    sid = _species(species_id)
    row = _catalog().get(sid)
    if row is None:
        raise ValueError("intelligence unknown species")
    return _profile(row)


def _world_snapshot(worlds):
    if worlds is None:
        return None, None
    manifest = worlds.read()
    if manifest["pending"] or (manifest.get("last") or {}).get("state") == "activating":
        return None, manifest
    snapshot = worlds.snapshot(manifest["active"])
    return snapshot, manifest


def status(worlds=None) -> dict[str, Any]:
    snapshot, manifest = _world_snapshot(worlds)
    if not snapshot:
        return {
            "version": VERSION,
            "available": False,
            "state": "waiting",
            "defaultOn": True,
            "nativeOwner": "ecology_engine",
            "ecologyWrites": False,
        }
    data = snapshot.get("data", {})
    world = data.get("world", {})
    cognition = data.get("cognition")
    adaptation = data.get("adaptation")
    rows = cognition.get("rows", {}) if isinstance(cognition, dict) else {}
    adaptation_rows = adaptation.get("rows", {}) if isinstance(adaptation, dict) else {}
    residents = world.get("creatures", []) if isinstance(world.get("creatures", []), list) else []
    return {
        "version": VERSION,
        "available": True,
        "state": "active",
        "defaultOn": True,
        "worldId": manifest["active"],
        "worldEpoch": manifest.get("activationEpoch", manifest["revision"]),
        "residentCount": len(residents),
        "cognitionResidents": len(rows) if isinstance(rows, dict) else 0,
        "adaptationResidents": len(adaptation_rows) if isinstance(adaptation_rows, dict) else 0,
        "decisionReceipts": len(world.get("observeDecisions", {})) if isinstance(world.get("observeDecisions", {}), dict) else 0,
        "budget": {"maxResidents": 100, "maxMemoryRecordsPerResident": 8, "crossWorldImport": False},
        "nativeOwner": "ecology_engine",
        "ecologyWrites": False,
    }


def explain(worlds, uid: str) -> dict[str, Any]:
    if not isinstance(uid, str) or len(uid) > 128:
        raise ValueError("intelligence uuid")
    snapshot, manifest = _world_snapshot(worlds)
    if not snapshot:
        raise ValueError("intelligence world unavailable")
    data = snapshot.get("data", {})
    resident = next((row for row in data.get("world", {}).get("creatures", []) if row.get("uuid") == uid), None)
    if resident is None:
        raise ValueError("intelligence resident unavailable")
    behavior = observe_archive.behavior_evidence(resident)
    action = behavior.get("action") if behavior else None
    decision = observe_archive.decision_evidence(data, uid, action) if action else None
    learning = observe_archive.learning_summary(data, uid)
    return {
        "version": VERSION,
        "worldId": manifest["active"],
        "worldEpoch": manifest.get("activationEpoch", manifest["revision"]),
        "uuid": uid,
        "speciesId": resident.get("spec", {}).get("id"),
        "action": action,
        "behaviorEvidence": behavior,
        "decisionEvidence": decision,
        "learning": learning,
        "causalClaim": False,
        "scientificStatus": "committed_observation_only",
        "ecologyWrites": False,
    }


def query(command: Mapping[str, Any], worlds=None) -> dict[str, Any]:
    if not isinstance(command, Mapping):
        raise ValueError("intelligence command")
    op = command.get("op")
    if op == "intelligence_status":
        if set(command) != {"op"}:
            raise ValueError("intelligence status fields")
        return status(worlds)
    if op == "intelligence_profile":
        if set(command) != {"op", "speciesId"}:
            raise ValueError("intelligence profile fields")
        return profile(command["speciesId"])
    if op == "intelligence_compare":
        if set(command) != {"op", "speciesIds"} or not isinstance(command["speciesIds"], list) or not 1 <= len(command["speciesIds"]) <= MAX_COMPARE or len(set(command["speciesIds"])) != len(command["speciesIds"]):
            raise ValueError("intelligence compare fields")
        return {"version": VERSION, "profiles": [profile(sid) for sid in command["speciesIds"]], "ecologyWrites": False}
    if op == "intelligence_explain":
        if set(command) != {"op", "uuid"}:
            raise ValueError("intelligence explain fields")
        return explain(worlds, command["uuid"])
    raise ValueError("intelligence operation")

