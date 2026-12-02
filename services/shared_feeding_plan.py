"""Offline cross-region feeding rehearsal; never an engine write or permit.

First pilot: an adult built-in blue whale consuming transported krill.
Reject overflow instead of simulating mineral layers or adaptation.
"""
import math
import re
from . import shared_stock_plan as stock

UID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\Z")


def feed(source, target, subject, request):
    """Use the actual reference feed formula on detached snapshot copies."""
    if not isinstance(subject, str) or not UID.fullmatch(subject):
        raise ValueError("shared feeding subject")
    row = stock.request(request)
    if row["stock"] != "krill" or row["amount"] > 4.0:
        raise ValueError("shared feeding pilot amount or diet")
    before = stock.reconcile(source), stock.reconcile(target)
    residents = [c for c in target["world"]["creatures"] if c["uuid"] == subject]
    if len(residents) != 1 or any(c["uuid"] == subject for c in source["world"]["creatures"]):
        raise ValueError("shared feeding owner conflict")
    c = residents[0]
    lineage = target["life"]["lineage"].get(subject)
    if not isinstance(lineage, dict) or lineage.get("death_at") is not None or lineage.get("removed_at") is not None:
        raise ValueError("shared feeding inactive resident")
    if (c["spec"]["id"] != "blue_whale" or "blue_whale" in target["world"]["installed_specs"]
            or c.get("stage") != "adult" or c.get("protected") is not False
            or c.get("favorite") or c.get("companion_name") or c.get("brooding")
            or c.get("action") not in ("cruise", "feed")
            or stock.number(c["health"], 100) < 75
            or stock.number(c["satiety"], 100) >= 80):
        raise ValueError("shared feeding resident ineligible")
    body = stock.number(c["structural_mass"])
    if body <= 0:
        raise ValueError("shared feeding structural mass")
    factor = 8.0 / max(.5, math.sqrt(max(.001, body)))
    digest = stock.number(c["digest"], 100)
    reserve = stock.number(c["digest_mass"])
    gut = stock.number(c["gut_waste"], 25)
    efficiency = stock.number(c["spec"].get("metabolism", {}).get("assimilation", .75), 1)
    mass = row["amount"]
    assimilated = min(mass * efficiency, max(0., 100.-digest) / factor)
    waste = mass - assimilated
    if assimilated <= 0 or waste > 25.-gut:
        raise ValueError("shared feeding reserve capacity")
    moved = stock.batch(source, target, [row])
    if not moved["receipts"][0]["accepted"]:
        raise ValueError("shared feeding transfer rejected: " + moved["receipts"][0]["reason"])
    x, y = moved["sourceAfter"], moved["targetAfter"]
    b = y["balance"]
    receiver = next(v for v in y["world"]["creatures"] if v["uuid"] == subject)
    # The transfer is credited to target stock, then consumed locally.
    # No second external input: this is feed(..., external=false).
    b["stocks"]["krill"] -= mass
    b["resourceLedger"]["stockRemoved"] += mass
    receiver["digest"] = digest + assimilated * factor
    receiver["digest_mass"] = reserve + assimilated
    receiver["gut_waste"] = gut + waste
    b["materialLedger"]["digestIn"] += assimilated
    b["materialLedger"]["gutIn"] += waste
    b["consumed"] = stock.number(b["consumed"]) + mass
    after = stock.reconcile(x), stock.reconcile(y)
    if any(abs(v-mass) > 1e-8 for v in (before[0]-after[0], after[1]-before[1])):
        raise ValueError("shared feeding conservation")
    if abs(b["stocks"]["krill"]-target["balance"]["stocks"]["krill"]) > 1e-8:
        raise ValueError("shared feeding target stock residual")
    return {"sourceAfter": x, "targetAfter": y, "receipt": {
        "requestId": row["id"], "subject": subject, "stock": "krill",
        "mass": mass, "assimilated": assimilated, "gut": waste},
        "applyAllowed": False, "ecologyWrites": False, "consumptionApplied": False}


def plan(source, target, subject, request, repo, now=None):
    from . import shared_runtime as runtime
    from .shared_transfer_plan import hash_snapshot
    from .world_migration import validate_body_index
    left, a = runtime.project(source, repo, now)
    right, b = runtime.project(target, repo, now)
    if a != b:
        raise ValueError("shared feeding descriptor mismatch")
    src, dst = source["data"], target["data"]
    if validate_body_index(src) is None or validate_body_index(dst) is None:
        raise ValueError("shared feeding structural ledger required")
    result = feed(src, dst, subject, request)
    return {**result, "sourceRevision": left, "targetRevision": right,
            "before": {"source": hash_snapshot(src), "target": hash_snapshot(dst)}}
