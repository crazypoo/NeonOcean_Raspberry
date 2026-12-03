"""Detached stock-transfer batch for the existing five-pool model.

No world, native engine or network writes. This is an accounting rehearsal,
not food consumption, current-driven flux or a distributed reservation.
"""
import math
import re
from copy import deepcopy

STOCKS = ("phyto", "zoo", "krill", "seaweed", "forage", "benthos")
# First transport pilot: water-column stocks only; no rooted or benthic biomass.
TRANSPORT = ("phyto", "zoo", "krill")
LIMIT = 1000.0
IMPORT_LIMIT = 3600.0
SCALE = 0.014
MAX_REQUESTS = 32
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
RESOURCE = {"stockOpening","stockAdded","stockRemoved","detritusOpening","detritusAdded",
            "detritusScavenged","detritusMineralized","detritusOverflow","gutOverflow","foodConsumed","foodExpired"}
MATERIAL = {"digestOpening","digestIn","digestOut","gutOpening","gutIn","gutOut",
            "mineralOpening","mineralIn","mineralOut","respired","gutExport","mineralExport",
            "removedReserve","bodyInput","totalOpening","externalInput","externalOutput"}


def number(value, maximum=1e15):
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= maximum:
        raise ValueError("shared stock numeric bounds")
    return float(value)


def ledger(value, fields):
    if not isinstance(value, dict) or (set(value) != fields and not (fields==RESOURCE and set(value)==fields|{"detritusExported"})):
        raise ValueError("shared stock ledger schema")
    return {k: number(v) for k, v in value.items()}


def reconcile(data):
    b, e = data["balance"], data["ecology"]
    if b.get("boundaryMode") != "open" or b.get("sixPoolGate", {}).get("mode") != "parallel_calibration":
        raise ValueError("shared stock boundary/model")
    if data["life"]["mode"] != "natural" or e.get("environment_enabled") is not True:
        raise ValueError("shared stock policy")
    if set(b["stocks"]) != set(STOCKS):
        raise ValueError("shared stock inventory")
    stock = math.fsum(number(v, LIMIT) for v in b["stocks"].values())
    detritus = math.fsum(number(row["amount"]) for row in e["detritus"])
    creatures = data["world"]["creatures"]
    pools = {"digest": math.fsum(number(c["digest_mass"]) for c in creatures),
             "gut": math.fsum(number(c["gut_waste"]) for c in creatures),
             "mineral": number(e["nutrients"], 100.0) / SCALE}
    r, m = ledger(b["resourceLedger"], RESOURCE), ledger(b["materialLedger"], MATERIAL)
    total = math.fsum([stock, detritus, *pools.values()])
    def require(actual, expected, tolerance):
        if abs(actual - expected) > tolerance:
            raise ValueError("shared stock conservation")
    require(stock, r["stockOpening"] + r["stockAdded"] - r["stockRemoved"], max(.001, r["stockAdded"]*1e-8))
    require(detritus, r["detritusOpening"] + r["detritusAdded"] - r["detritusScavenged"] -
            r["detritusMineralized"] - r["detritusOverflow"] - r.get("detritusExported",0), max(.001, r["detritusAdded"]*1e-8))
    for k, actual in pools.items():
        require(actual, m[k+"Opening"] + m[k+"In"] - m[k+"Out"], max(.002, m[k+"In"]*1e-8))
    require(total, m["totalOpening"] + m["externalInput"] - m["externalOutput"], max(.005, m["externalInput"]*1e-8))
    return total


def request(value):
    if not isinstance(value, dict) or set(value) != {"id", "stock", "amount"}:
        raise ValueError("shared stock request fields")
    if not isinstance(value["id"], str) or not HEX64.fullmatch(value["id"]) or value["stock"] not in TRANSPORT:
        raise ValueError("shared stock request identity/type")
    amount = number(value["amount"], LIMIT)
    if amount < .001:
        raise ValueError("shared stock minimum amount")
    return {"id": value["id"], "stock": value["stock"], "amount": amount}


def batch(source, target, requests):
    """All-or-nothing per request; deterministic order for an exact head pair.

    An accepted request moves stock, not a feeding/consumption event.
    Rejected requests debit nothing. Never commit these copies to a world.
    """
    before = (reconcile(source), reconcile(target))
    if not isinstance(requests, list) or not 1 <= len(requests) <= MAX_REQUESTS:
        raise ValueError("shared stock batch size")
    rows = [request(v) for v in requests]
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("shared duplicate stock request")
    x, y = deepcopy(source), deepcopy(target)
    a, b = x["balance"], y["balance"]
    # Match native reserve_import window rules, without reopening old windows.
    clock = number(y["ecology"]["clock"])
    window = int(clock / 3600)
    prior = b.get("importWindow")
    if (type(prior) not in (int,float) or not math.isfinite(prior)
            or not 0 <= prior <= window or prior != int(prior)):
        raise ValueError("shared stock import window")
    used = number(b["importUsed"], IMPORT_LIMIT) if prior == window else 0.0
    # Validate even a historical counter rather than masking corruption.
    number(b["importUsed"], IMPORT_LIMIT)
    number(b["stockImported"])
    receipts = []
    moved = []
    for row in sorted(rows, key=lambda r: r["id"]):
        k, n = row["stock"], row["amount"]
        reason = ("insufficient_source" if n > a["stocks"][k] else
                  "target_capacity" if n > LIMIT-b["stocks"][k] else
                  "import_budget" if n > IMPORT_LIMIT-used else None)
        if reason:
            receipts.append({**row, "accepted": False, "reason": reason, "moved": 0.0})
            continue
        a["stocks"][k] -= n
        b["stocks"][k] += n
        a["resourceLedger"]["stockRemoved"] += n
        b["resourceLedger"]["stockAdded"] += n
        a["materialLedger"]["externalOutput"] += n
        b["materialLedger"]["externalInput"] += n
        b["stockImported"] += n
        used += n
        moved.append(n)
        receipts.append({**row, "accepted": True, "reason": None, "moved": n})
    if moved:
        b["importWindow"], b["importUsed"] = window, used
    after = (reconcile(x), reconcile(y))
    amount = math.fsum(moved)
    if any(abs(v-amount) > 1e-8 for v in (before[0]-after[0], after[1]-before[1])):
        raise ValueError("shared stock pair conservation")
    return {"sourceAfter": x, "targetAfter": y, "receipts": receipts,
            "moved": amount, "ecologyWrites": False, "consumptionApplied": False}


def plan(source, target, requests, repo, now=None):
    """Bind an offline batch to exact committed compatible snapshots."""
    from . import shared_runtime as runtime
    from .shared_transfer_plan import hash_snapshot
    left, a = runtime.project(source, repo, now)
    right, b = runtime.project(target, repo, now)
    if a != b:
        raise ValueError("shared stock descriptor mismatch")
    src, dst = source["data"], target["data"]
    before = {"source": hash_snapshot(src), "target": hash_snapshot(dst)}
    result = batch(src, dst, requests)
    # The rehearsal copies intentionally retain old derived native checkpoints.
    # Do not serialize them as authoritative heads or use them for engine restore.
    return {**result, "sourceRevision": left, "targetRevision": right, "before": before,
            "applyAllowed": False}


def prepare(source,target,requests,repo,now=None):
    """Build inventory-validated stock candidates for fenced escrow."""
    from .shared_ledger_gate import require_inventory
    from .world_store import validate
    from .shared_transfer_plan import close, hash_snapshot
    p=plan(source,target,requests,repo,now=now)
    mass=p["moved"]
    if mass<=0:
        raise ValueError("shared stock no accepted transfer")
    for label,snapshot,sign in (("source",source,-1),("target",target,1)):
        before=snapshot["data"]
        after=p[label+"After"]
        require_inventory(before)
        b=after["balance"];m=b["materialLedger"];r=b["resourceLedger"];g=b["sixPoolGate"]
        g["current"]+=sign*mass
        g["input" if sign>0 else "output"]+=mass
        g["residual"]=g["current"]-(g["opening"]+g["input"]-g["output"])
        g["tolerance"]=max(.005,max(abs(g["input"]),abs(g["output"]))*1e-8)
        g["poolChecks"]["stock"]["tolerance"]=max(.001,r["stockAdded"]*1e-8)
        g["poolChecks"]["five"]["tolerance"]=max(.005,m["externalInput"]*1e-8)
        b.pop("sixPoolShadow",None)
        after.pop("commitJournal",None)
        require_inventory(after)
        validate(after)
        if not close(g["current"]-before["balance"]["sixPoolGate"]["current"],sign*mass):
            raise ValueError("shared stock candidate mass delta")
        if any(after[k]!=before[k] for k in ("world","life","ecology","regionalEnvironment")):
            raise ValueError("shared stock unrelated state changed")
        p[label+"AfterDigest"]=hash_snapshot(after)
    return p
