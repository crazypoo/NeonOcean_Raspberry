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
    # Native snapshots may omit the optional zero-valued digest index.
    # The normal engine reads get("digest", 0.0); the mass ledger remains
    # independently checked and is never inferred from this index.
    digest = stock.number(c.get("digest", 0.0), 100)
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


def supply_request(source,target,subject,request_id):
    """Bound an actual stock donation by the native adult whale food demand.

    No individual reserves are written here. The signed stock escrow remains
    the only cross-owner debit/credit authority, and the target's ordinary
    engine can consume the stock or allocate it to other eligible residents.
    """
    if not isinstance(subject,str) or not UID.fullmatch(subject):
        raise ValueError("shared feeding subject")
    stock.reconcile(source);stock.reconcile(target)
    candidates=[c for c in target["world"]["creatures"] if c["uuid"]==subject]
    if len(candidates)!=1 or any(c["uuid"]==subject for c in source["world"]["creatures"]):
        raise ValueError("shared feeding owner conflict")
    c=candidates[0];lineage=target["life"]["lineage"].get(subject)
    if (not isinstance(lineage,dict) or lineage.get("death_at") is not None or lineage.get("removed_at") is not None
            or c["spec"]["id"]!="blue_whale" or "blue_whale" in target["world"]["installed_specs"]
            or c.get("stage")!="adult" or c.get("protected") is not False or c.get("favorite")
            or c.get("companion_name") or c.get("brooding") or c.get("action") not in ("cruise","feed")
            or stock.number(c["health"],100)<75 or stock.number(c["satiety"],100)>=80):
        raise ValueError("shared feeding resident ineligible")
    body=stock.number(c["structural_mass"])
    if body<=0: raise ValueError("shared feeding structural mass")
    demand=max(0.,2.5-stock.number(c.get("digest",0.0),100))*max(.5,math.sqrt(body))/8.
    # A donation is optional, so reduce a new request to the receiver's
    # remaining native import window rather than rejecting usable capacity.
    # Never change an already signed request or relax the current-head gate.
    window=int(stock.number(target["ecology"]["clock"])/3600)
    balance=target["balance"]
    prior=balance["importWindow"]
    if (type(prior) not in (int,float) or not math.isfinite(prior)
            or not 0<=prior<=window or prior!=int(prior)):
        raise ValueError("shared stock import window")
    used=stock.number(balance["importUsed"],stock.IMPORT_LIMIT)
    stock.number(balance["stockImported"])
    remaining=stock.IMPORT_LIMIT-(used if prior==window else 0.)
    amount=min(4.,demand,stock.number(source["balance"]["stocks"]["krill"],stock.LIMIT),
               stock.LIMIT-stock.number(balance["stocks"]["krill"],stock.LIMIT),remaining)
    row=stock.request({"id":request_id,"stock":"krill","amount":amount})
    result=stock.batch(source,target,[row])
    if not result["receipts"][0]["accepted"]:
        raise ValueError("shared feeding supply rejected: "+result["receipts"][0]["reason"])
    return row


def stage_supply(master,left,right,subject,repo,key,pins,*,source_index,owners,epochs,request,confirm,now=None):
    """Stage a stopped-world supply using the existing exact-head escrow.

    This is not a feeding RPC or a guarantee that a particular whale eats.
    Both participants calculate the same bounded donation independently.
    """
    from . import shared_mineral_escrow as escrow
    if type(source_index) is not int or source_index not in (0,1):
        raise ValueError("shared feeding supply direction")
    src,dst=(left,right) if source_index==0 else (right,left)
    row=supply_request(src["data"],dst["data"],subject,request)
    return escrow.stage_stock(master,left,right,repo,[row],key,pins,source_index=source_index,
        owners=owners,epochs=epochs,request=request,confirm=confirm,now=now)
