"""Read-only aggregate gate for the complete SHARED-001..100 ledger.

The individual shared services own their protocol and runtime invariants.  This
module is the final, deliberately boring, aggregation layer: it reads the
versioned progress ledger, groups the 100 original task IDs into six vertical
closures, and optionally validates an evidence bundle before a release can be
accepted.

It does not promote a task, write a world, enroll a peer, or infer hardware
acceptance from a passing unit test.  ``P`` and ``O`` remain blockers in strict
mode, and a release evidence bundle must contain the physical two/three-device
and iOS/CI/native/Godot/SQLite evidence required by ``shared_closure46``.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any, Mapping

from . import shared_closure46

VERSION = 1
TASK_IDS = tuple(range(1, 101))
TASK_COUNT = len(TASK_IDS)
STATE_VALUES = frozenset(("V", "I", "P", "O"))
STATE_WEIGHTS = {"V": 1.0, "I": 1.0, "P": 0.5, "O": 0.0}

# The six closures are intentionally vertical rather than six arbitrary
# batches.  A task belongs to exactly one closure and the ranges cover all
# original IDs without changing their meaning.
CLOSURES = (
    ("closure1", "identity_protocol_admission", 1, 20),
    ("closure2", "topology_ownership_migration", 21, 40),
    ("closure3", "transaction_ecology_ledger", 41, 60),
    ("closure4", "partition_recovery_lifecycle", 61, 70),
    ("closure5", "display_phone_runtime", 71, 90),
    ("closure6", "physical_release_acceptance", 91, 100),
)

EVIDENCE_FIELDS = frozenset(
    ("version", "ci", "godot", "native", "ios", "sqlite", "physicalManifest")
)

_TABLE_ROW = re.compile(r"^\|\s*(\d{3})\s*\|")


def _default_progress_path() -> Path:
    return Path(__file__).resolve().parents[1] / "docs" / "NEON_SHARED_001_100_PROGRESS.md"


def _digest(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _table_states(text: str) -> dict[int, str]:
    """Parse only the first Markdown task table, not historical batch prose."""

    result: dict[int, str] = {}
    in_table = False
    for line in text.splitlines():
        if line.startswith("| ID | Original task | State |"):
            in_table = True
            continue
        if not in_table:
            continue
        if not line.startswith("|"):
            break
        if line.startswith("|---"):
            continue
        match = _TABLE_ROW.match(line)
        if not match:
            break
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        if len(cells) < 3:
            raise ValueError("shared full gate task row")
        task_id = int(match.group(1))
        state = cells[2]
        if task_id in result or state not in STATE_VALUES:
            raise ValueError("shared full gate task state")
        result[task_id] = state
    expected = set(TASK_IDS)
    if set(result) != expected:
        missing = sorted(expected - set(result))
        extra = sorted(set(result) - expected)
        raise ValueError(f"shared full gate task coverage missing={missing} extra={extra}")
    return result


def read_progress(path: str | Path | None = None) -> tuple[dict[int, str], dict[str, Any]]:
    """Read and validate the canonical 001..100 progress table."""

    source = _default_progress_path() if path is None else Path(path)
    raw = source.read_bytes()
    states = _table_states(raw.decode("utf-8"))
    return states, {"path": str(source), "sha256": _digest(raw)}


def counts(states: Mapping[int, str]) -> dict[str, int]:
    if not states or any(not isinstance(task_id, int) or task_id < 1 or value not in STATE_VALUES
                         for task_id, value in states.items()):
        raise ValueError("shared full gate state coverage")
    tally = Counter(states.values())
    return {key: int(tally.get(key, 0)) for key in ("V", "I", "P", "O")}


def score(states: Mapping[int, str]) -> dict[str, float | int]:
    tally = counts(states)
    weighted = sum(tally[key] * STATE_WEIGHTS[key] for key in ("V", "I", "P", "O"))
    return {
        "weightedPoints": weighted,
        "weightedPercent": weighted,
        "strictVerified": tally["V"],
        "strictPercent": tally["V"],
    }


def _closure_row(states: Mapping[int, str], name: str, label: str, start: int, end: int) -> dict[str, Any]:
    subset = {task_id: states[task_id] for task_id in range(start, end + 1)}
    state_counts = counts(subset)
    weighted = sum(state_counts[key] * STATE_WEIGHTS[key] for key in ("V", "I", "P", "O"))
    return {
        "id": name,
        "scope": label,
        "firstTask": start,
        "lastTask": end,
        "tasks": end - start + 1,
        "counts": state_counts,
        "weightedPoints": weighted,
        "weightedPercent": weighted / (end - start + 1) * 100.0,
        "strictVerified": state_counts["V"],
        "strictComplete": state_counts["V"] == end - start + 1,
        "ecologyWrites": False,
    }


def validate_evidence(value: Mapping[str, Any]) -> dict[str, Any]:
    """Validate an externally recorded release evidence bundle.

    Booleans are intentionally exact ``bool`` values.  Strings such as
    ``"passed"`` or a missing physical manifest cannot accidentally satisfy a
    hard release gate.
    """

    if not isinstance(value, dict) or set(value) != EVIDENCE_FIELDS or value["version"] != VERSION:
        raise ValueError("shared full gate evidence fields")
    for key in ("ci", "godot", "native", "ios", "sqlite"):
        if type(value[key]) is not bool:
            raise ValueError("shared full gate evidence boolean")
    manifest = value["physicalManifest"]
    if manifest is not None:
        # Validate the complete evidence now, but retain the original manifest
        # so a later release-gate call can bind the exact recorded commits and
        # device rows rather than a reduced summary.
        shared_closure46.validate_physical_manifest(manifest)
    return {
        "version": VERSION,
        "ci": value["ci"],
        "godot": value["godot"],
        "native": value["native"],
        "ios": value["ios"],
        "sqlite": value["sqlite"],
        "physicalManifest": value["physicalManifest"],
    }


def release_report(evidence: Mapping[str, Any] | None) -> dict[str, Any]:
    if evidence is None:
        return {
            "state": "not_supplied",
            "accepted": False,
            "checks": {key: False for key in ("ci", "godot", "native", "ios", "sqlite", "physical")},
            "ecologyWrites": False,
        }
    checked = validate_evidence(evidence)
    gate = shared_closure46.release_gate(
        ci_green=checked["ci"],
        godot_green=checked["godot"],
        native_green=checked["native"],
        ios_green=checked["ios"],
        sqlite_green=checked["sqlite"],
        physical_manifest=evidence["physicalManifest"],
    )
    return {"state": "accepted" if gate["accepted"] else "blocked", **gate}


def report(path: str | Path | None = None, *, evidence: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return the complete read-only report for the canonical task ledger."""

    states, source = read_progress(path)
    tally = counts(states)
    totals = score(states)
    closures = [
        _closure_row(states, name, label, start, end)
        for name, label, start, end in CLOSURES
    ]
    blockers = [task_id for task_id in TASK_IDS if states[task_id] != "V"]
    release = release_report(evidence)
    accepted = not blockers and release["accepted"]
    return {
        "version": VERSION,
        "tasks": TASK_COUNT,
        "source": source,
        "counts": tally,
        **totals,
        "blockingTaskIds": blockers,
        "closures": closures,
        "release": release,
        "accepted": accepted,
        "readOnly": True,
        "ecologyWrites": False,
    }


def strict_ready(value: Mapping[str, Any]) -> bool:
    """Return whether both every task and the hard release gate are complete."""

    return bool(value.get("accepted") is True and value.get("ecologyWrites") is False)


def load_evidence(path: str | Path) -> dict[str, Any]:
    raw = Path(path).read_text(encoding="utf-8")
    value = json.loads(raw)
    return validate_evidence(value)

