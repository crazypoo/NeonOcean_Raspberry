"""Shared closures 4--6: one bounded, read-only runtime gate.

The repository already contains the authenticated observation, membership,
display and release primitives.  This module composes those primitives into a
single status contract for the three remaining vertical slices:

* closure 4: same-LAN membership, partition/rejoin and region ownership;
* closure 5: calibrated stitched presentation and owner phone control;
* closure 6: two/three-device, long-run and release evidence.

The contract is deliberately fail-closed.  A complete observation mesh never
becomes a cross-owner ecology write lease, a calibrated tile never becomes a
migration authority, and a physical evidence manifest never claims acceptance
without the required device/CI artefacts.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from typing import Any, Mapping

from . import shared_contract as wire
from . import shared_display as display

VERSION = 1
IOS_MINIMUM = 17
MAX_NODES = 3
MAX_MESH_MEMBERS = wire.MAX_PEERS + 1
COMMIT = re.compile(r"[0-9a-f]{40}\Z")

PHASE_INDEPENDENT = "independent"
PHASE_PARTITIONED = "partitioned"
PHASE_REJOINING = "rejoining"
PHASE_COHORT_READY = "cohort_ready"
PHASES = {PHASE_INDEPENDENT, PHASE_PARTITIONED, PHASE_REJOINING, PHASE_COHORT_READY}

PHYSICAL_CHECKS = {
    "lan_authenticated_transport",
    "world_restart",
    "power_loss_recovery",
    "signed_resource_ota",
    "signed_software_ota_rollback",
    "feeding",
    "world_switch",
}
SOFTWARE_CHECKS = {"ci", "godot", "native", "ios", "sqlite"}


def _hex(value: Any, label: str) -> str:
    if not wire.hex64(value):
        raise ValueError("shared closure46 " + label)
    return value


def _digest(value: Any) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    ).hexdigest()


def _peers(value: Any, label: str, *, minimum: int = 1, maximum: int = MAX_MESH_MEMBERS) -> list[str]:
    if not isinstance(value, (list, tuple, set)):
        raise ValueError("shared closure46 " + label)
    result = sorted(set(value))
    if not minimum <= len(result) <= maximum:
        raise ValueError("shared closure46 " + label)
    if any(not wire.hex64(peer) for peer in result):
        raise ValueError("shared closure46 " + label)
    return result


def mesh_view(topology: Mapping[str, Any], approved: Any, live: Any, *, membership_epoch: Any = None) -> dict[str, Any]:
    """Annotate an existing observation topology with safe mesh state.

    ``approved`` is the owner-local roster and ``live`` is the set of peers
    that have a fresh authenticated session.  The topology itself remains the
    existing projection topology; only the read-only closure state is added.
    """

    if not isinstance(topology, dict) or topology.get("ecologyWrites") is not False:
        raise ValueError("shared closure46 topology")
    approved_peers = _peers(approved, "approved peers", minimum=1)
    live_peers = _peers(live, "live peers", minimum=0) if live else []
    if not set(live_peers) <= set(approved_peers):
        raise ValueError("shared closure46 live peer outside roster")
    regions = topology.get("regions")
    if not isinstance(regions, list) or {row.get("peer") for row in regions} != set(approved_peers):
        raise ValueError("shared closure46 region roster")
    if len(approved_peers) == 1:
        phase = PHASE_INDEPENDENT
    elif not live_peers:
        phase = PHASE_INDEPENDENT
    elif set(live_peers) != set(approved_peers):
        phase = PHASE_PARTITIONED
    elif membership_epoch is not None and wire.hex64(membership_epoch):
        phase = PHASE_COHORT_READY
    else:
        phase = PHASE_REJOINING
    # The deterministic candidate is a label only.  No coordinator authority
    # is exported and no remote owner is added to a local write set.
    candidate = topology.get("coordinatorCandidate")
    if candidate not in approved_peers:
        raise ValueError("shared closure46 coordinator candidate")
    return {
        "version": VERSION,
        "phase": phase,
        "approvedPeers": approved_peers,
        "livePeers": live_peers,
        "partitioned": phase == PHASE_PARTITIONED,
        "rejoined": phase == PHASE_COHORT_READY,
        "coordinatorCandidate": candidate,
        "coordinatorAuthority": False,
        "membershipEpoch": membership_epoch if wire.hex64(membership_epoch) else None,
        "regionOwners": approved_peers,
        "writeOwners": [],
        "ecologyWrites": False,
        "topologyRevision": _hex(topology.get("revision"), "topology revision"),
    }


def transition(previous: Mapping[str, Any] | None, current: Mapping[str, Any]) -> dict[str, Any]:
    """Describe a safe mesh transition without mutating a world."""

    if not isinstance(current, dict) or current.get("phase") not in PHASES:
        raise ValueError("shared closure46 mesh transition")
    old = None if previous is None else previous.get("phase")
    if old is not None and old not in PHASES:
        raise ValueError("shared closure46 previous phase")
    return {
        "version": VERSION,
        "from": old,
        "to": current["phase"],
        "changed": old != current["phase"],
        "requiresRevalidation": current["phase"] in (PHASE_PARTITIONED, PHASE_REJOINING),
        "ecologyWrites": False,
    }


def display_gate(
    layout_value: Mapping[str, Any],
    topology_value: Mapping[str, Any],
    status: Mapping[str, Any],
    *,
    local_peer: str,
    local_roster: str,
    local_revision: str,
    presented: bool = False,
) -> dict[str, Any]:
    """Gate stitched mode on the complete live cohort and exact layout."""

    if not isinstance(layout_value, dict) or not isinstance(topology_value, dict) or not isinstance(status, dict):
        raise ValueError("shared closure46 display input")
    _hex(local_peer, "display local peer")
    _hex(local_roster, "display roster")
    _hex(local_revision, "display revision")
    model = display.preview(layout_value, topology_value, local_peer)
    if model is None:
        return {"version": VERSION, "mode": "local", "reason": "topology_or_layout", "presented": False, "ecologyWrites": False}
    agreed = display.tile_agreement(model, status, local_roster, local_revision)
    phase = topology_value.get("closure46", {}).get("phase", topology_value.get("phase"))
    if phase != PHASE_COHORT_READY:
        agreed = False
    return {
        "version": VERSION,
        "mode": "stitched" if agreed else "observation",
        "reason": "ready" if agreed else "cohort_or_tile_pending",
        "presented": bool(agreed and presented),
        "layoutRevision": model["revision"],
        "ecologyWrites": False,
    }


def phone_capability(scope: Mapping[str, Any], control_revision: Any, *, background: bool = True) -> dict[str, Any]:
    """Return the iOS 17+ owner-control capability, without granting it."""

    if not isinstance(scope, dict) or set(scope) != {"worldId", "worldEpoch"}:
        raise ValueError("shared closure46 phone scope")
    if not isinstance(scope["worldId"], str) or not scope["worldId"]:
        raise ValueError("shared closure46 phone world")
    if type(scope["worldEpoch"]) is not int or scope["worldEpoch"] < 0:
        raise ValueError("shared closure46 phone epoch")
    if type(control_revision) is not int or control_revision < 0:
        raise ValueError("shared closure46 phone revision")
    return {
        "version": VERSION,
        "minimumIOS": IOS_MINIMUM,
        "scope": dict(scope),
        "controlRevision": control_revision,
        "supportsOwnerPause": True,
        "supportsBackgroundReadback": bool(background),
        "ecologyWrites": False,
    }


def status_summary(value: Mapping[str, Any]) -> dict[str, Any]:
    """Bound the public closure status before it enters the phone mailbox."""

    if not isinstance(value, dict) or set(value) - {
        "version", "phase", "approvedPeers", "livePeers", "partitioned", "rejoined",
        "coordinatorCandidate", "coordinatorAuthority", "membershipEpoch", "regionOwners",
        "writeOwners", "ecologyWrites", "topologyRevision", "display", "phone",
    }:
        raise ValueError("shared closure46 status fields")
    if value.get("version") != VERSION or value.get("ecologyWrites") is not False:
        raise ValueError("shared closure46 status")
    approved = _peers(value.get("approvedPeers"), "status approved", minimum=1)
    live = _peers(value.get("livePeers"), "status live", minimum=0) if value.get("livePeers") else []
    if not set(live) <= set(approved) or value.get("writeOwners") != []:
        raise ValueError("shared closure46 status ownership")
    result = {"version": VERSION, "phase": value["phase"], "members": len(approved),
              "live": len(live), "partitioned": bool(value["partitioned"]),
              "rejoined": bool(value["rejoined"]), "coordinatorAuthority": False,
              "ecologyWrites": False}
    if "display" in value:
        display_value = value["display"]
        if not isinstance(display_value, dict) or display_value.get("ecologyWrites") is not False:
            raise ValueError("shared closure46 display status")
        result["display"] = {"mode": display_value.get("mode"), "presented": bool(display_value.get("presented"))}
    if "phone" in value:
        phone = value["phone"]
        if not isinstance(phone, dict) or phone.get("ecologyWrites") is not False:
            raise ValueError("shared closure46 phone status")
        result["phone"] = {"minimumIOS": phone.get("minimumIOS"), "controlRevision": phone.get("controlRevision")}
    return result


def validate_physical_manifest(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate a real two/three-device acceptance manifest.

    This only validates evidence shape. It cannot manufacture CI, Pi, power
    loss or OTA evidence; callers must supply the recorded artefacts.
    """

    fields = {"version", "raspberryCommit", "iosCommit", "nodes", "durationHours", "checks", "software"}
    if not isinstance(value, dict) or set(value) != fields or value["version"] != VERSION:
        raise ValueError("shared closure46 physical manifest")
    if not COMMIT.fullmatch(value["raspberryCommit"]) or not COMMIT.fullmatch(value["iosCommit"]):
        raise ValueError("shared closure46 physical commit")
    nodes = value["nodes"]
    if not isinstance(nodes, list) or not 2 <= len(nodes) <= MAX_NODES:
        raise ValueError("shared closure46 physical node count")
    identities = set()
    primary = 0
    for node in nodes:
        if not isinstance(node, dict) or set(node) != {"id", "board", "role"}:
            raise ValueError("shared closure46 physical node")
        if not isinstance(node["id"], str) or not node["id"] or node["id"] in identities:
            raise ValueError("shared closure46 physical identity")
        if not isinstance(node["board"], str) or not node["board"] or node["role"] not in ("primary", "peer"):
            raise ValueError("shared closure46 physical board")
        identities.add(node["id"])
        primary += node["role"] == "primary"
    if primary != 1:
        raise ValueError("shared closure46 physical primary")
    hours = value["durationHours"]
    if type(hours) not in (int, float) or not math.isfinite(hours) or hours < 72:
        raise ValueError("shared closure46 physical duration")
    checks = value["checks"]
    if not isinstance(checks, dict) or set(checks) != PHYSICAL_CHECKS or any(v is not True for v in checks.values()):
        raise ValueError("shared closure46 physical checks")
    software = value["software"]
    if not isinstance(software, dict) or set(software) != SOFTWARE_CHECKS or any(v is not True for v in software.values()):
        raise ValueError("shared closure46 software checks")
    return {"version": VERSION, "nodes": len(nodes), "durationHours": float(hours),
            "checks": sorted(checks), "software": sorted(software)}


def release_gate(*, ci_green: bool, godot_green: bool, native_green: bool,
                 ios_green: bool, sqlite_green: bool, physical_manifest: Mapping[str, Any] | None) -> dict[str, Any]:
    """Final software/physical gate; missing evidence remains pending."""

    physical = None
    if physical_manifest is not None:
        physical = validate_physical_manifest(physical_manifest)
    checks = {"ci": ci_green, "godot": godot_green, "native": native_green,
              "ios": ios_green, "sqlite": sqlite_green, "physical": physical is not None}
    return {"version": VERSION, "accepted": all(checks.values()), "checks": checks,
            "physical": physical, "ecologyWrites": False}
