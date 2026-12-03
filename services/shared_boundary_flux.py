"""Pure cross-region dissolved-index flux preview for owner-local snapshots.

Uses the horizontal finite-volume fraction from water_column.gd / native
water_state.h. Closed by default; this module never commits either pool,
never grants a network peer write access, and does not claim distributed
settlement. A future escrow writer must bind both exact heads and revalidate
the integral and both material ledgers under the owners' engine locks.
"""
import math
from copy import deepcopy
from . import shared_runtime as runtime, shared_transfer_plan as plan
from .world_store import validate

COLUMNS=8
CELL_STEP=320.0
MAX_FRACTION=0.1

def number(x,lo,hi):
    if type(x) not in (int,float) or not math.isfinite(x) or not lo<=x<=hi:
        raise ValueError("shared boundary flux input")
    return float(x)

def cells(snapshot):
    d=snapshot["data"]
    validate(d)
    rows=d["regionalEnvironment"]["waterColumn"]
    if not isinstance(rows,list) or not 1<=len(rows)<=8:
        raise ValueError("shared boundary water column")
    bands=[];values=[];seen=set()
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str) or row["id"] in seen:
            raise ValueError("shared boundary band identity")
        seen.add(row["id"])
        top=number(row["minDepth"],0,12000);bottom=number(row["maxDepth"],0,12000)
        if bottom<=top or (bands and top!=bands[-1][2]): raise ValueError("shared boundary band geometry")
        bands.append((row["id"],top,bottom))
        amount=number(row["nutrients"],0,100)
        weights=row.get("horizontalWeights")
        if not isinstance(weights,list) or len(weights)!=COLUMNS:
            raise ValueError("shared boundary explicit spatial weights required")
        weights=[number(x,0,1) for x in weights]
        if not math.isclose(math.fsum(weights),1,rel_tol=0,abs_tol=1e-8):
            raise ValueError("shared boundary spatial normalization")
        values.append([amount*w for w in weights])
    if not math.isclose(math.fsum(x for row in values for x in row),number(d["ecology"]["nutrients"],0,100),rel_tol=0,abs_tol=1e-7):
        raise ValueError("shared boundary nutrient total")
    return bands,values

def preview(left,right,repo,flow_x,dt,*,now=None):
    """Integrate a single adjacent horizontal face, positive left to right.

    The caller establishes physical adjacency; this does not discover a
    neighbor. The same per-cell step cap is used as the current local solver.
    Returns a conservative proposal, not a new world snapshot.
    """
    flow=number(flow_x,-1000,1000);step=number(dt,0,3600)
    ls,ld=runtime.project(left,repo,now);rs,rd=runtime.project(right,repo,now)
    if ld!=rd or ld["mode"]!="natural":
        raise ValueError("shared boundary incompatible descriptor")
    if any(s["data"]["balance"]["boundaryMode"]!="open" or not s["data"]["ecology"]["environment_enabled"] for s in (left,right)):
        raise ValueError("shared boundary closed or disabled")
    lb,lc=cells(left);rb,rc=cells(right)
    if lb!=rb: raise ValueError("shared boundary different depth bands")
    fraction=min(MAX_FRACTION,abs(flow)*step/CELL_STEP)
    source,target=(lc,rc) if flow>=0 else (rc,lc)
    src_index,dst_index=(COLUMNS-1,0) if flow>=0 else (0,COLUMNS-1)
    proposed=[row[src_index]*fraction for row in source]
    moved=math.fsum(proposed)
    target_total=math.fsum(x for row in target for x in row)
    # Refuse an over-capacity candidate rather than silently changing the
    # scientific flux formula or spilling the remainder.
    if target_total+moved>100+1e-8:
        raise ValueError("shared boundary receiver capacity")
    before=math.fsum(x for grid in (lc,rc) for row in grid for x in row)
    for i,amount in enumerate(proposed):
        source[i][src_index]-=amount
        target[i][dst_index]+=amount
    after=math.fsum(x for grid in (lc,rc) for row in grid for x in row)
    if any(x<0 or not math.isfinite(x) for grid in (lc,rc) for row in grid for x in row) or not math.isclose(before,after,rel_tol=1e-12,abs_tol=1e-8):
        raise ValueError("shared boundary conservation")
    return {"version":1,"candidate":True,"ecologyWrites":False,"settlementAllowed":False,
            "leftHead":ls,"rightHead":rs,"leftDigest":plan.hash_snapshot(left["data"]),
            "rightDigest":plan.hash_snapshot(right["data"]),"fraction":fraction,"movedNutrientIndex":moved,
            "direction":"left_to_right" if flow>=0 else "right_to_left",
            "bands":[{"id":band[0],"amount":amount} for band,amount in zip(lb,proposed)],
            "beforeTotal":before,"afterTotal":after,"leftCells":lc,"rightCells":rc}


def prepare(left,right,repo,flow_x,dt,*,now=None):
    """Construct exact ledger-compatible candidate heads for one face.

    Index units are converted to mineral mass using the engine's existing
    nutrient scale. No reservation, signed authority, database write or
    native restore is implied. Never publish these as committed snapshots.
    """
    from .shared_ledger_gate import require_inventory
    from .shared_stock_plan import SCALE
    proposal=preview(left,right,repo,flow_x,dt,now=now)
    candidates=[]
    moved=proposal["movedNutrientIndex"]/SCALE
    forward=proposal["direction"]=="left_to_right"
    for label,snapshot,grid,sign in (("left",left,proposal["leftCells"],-1 if forward else 1),
                                      ("right",right,proposal["rightCells"],1 if forward else -1)):
        before=snapshot["data"]
        require_inventory(before)
        after=deepcopy(before)
        if moved==0:
            candidates.append(after)
            continue
        column=after["regionalEnvironment"]["waterColumn"]
        for row,values in zip(column,grid):
            total=math.fsum(values)
            row["nutrients"]=total
            if total>0:
                row["horizontalWeights"]=[value/total for value in values]
            # Zero-mass bands retain their original normalized weights.
        total=math.fsum(row["nutrients"] for row in column)
        if not 0<=total<=100:
            raise ValueError("shared boundary candidate capacity")
        after["ecology"]["nutrients"]=total
        balance=after["balance"]
        ledger=balance["materialLedger"]
        direction="In" if sign>0 else "Out"
        ledger["mineral"+direction]+=moved
        ledger["externalInput" if sign>0 else "externalOutput"]+=moved
        gate=balance["sixPoolGate"]
        gate["current"]+=sign*moved
        gate["input" if sign>0 else "output"]+=moved
        gate["residual"]=gate["current"]-(gate["opening"]+gate["input"]-gate["output"])
        gate["tolerance"]=max(.005,max(abs(gate["input"]),abs(gate["output"]))*1e-8)
        gate["poolChecks"]["mineral"]["tolerance"]=max(.002,ledger["mineralIn"]*1e-8)
        gate["poolTolerance"]=max(gate["poolChecks"][k]["tolerance"] for k in ("digest","gut","mineral"))
        gate["poolChecks"]["five"]["tolerance"]=max(.005,ledger["externalInput"]*1e-8)
        # Preserve pre-existing residuals and all unrelated ledger counters.
        # Obsolete derived snapshots must be regenerated by the engine.
        balance.pop("sixPoolShadow",None)
        after.pop("commitJournal",None)
        require_inventory(after)
        validate(after)
        _,actual=cells({"data":after})
        if any(not plan.close(x,y) for actual_row,wanted_row in zip(actual,grid) for x,y in zip(actual_row,wanted_row)):
            raise ValueError("shared boundary candidate spatial mismatch")
        if not plan.close((total-before["ecology"]["nutrients"])/SCALE,sign*moved):
            raise ValueError("shared boundary candidate mineral delta")
        candidates.append(after)
    x,y=candidates
    if not plan.close(left["data"]["balance"]["sixPoolGate"]["current"]+right["data"]["balance"]["sixPoolGate"]["current"],
                      x["balance"]["sixPoolGate"]["current"]+y["balance"]["sixPoolGate"]["current"]):
        raise ValueError("shared boundary candidate pair conservation")
    return {**proposal,"leftAfter":x,"rightAfter":y,"movedMineralMass":moved,
            "leftAfterDigest":plan.hash_snapshot(x),"rightAfterDigest":plan.hash_snapshot(y),
            "applyAllowed":False,"nativeRestoreVerified":False}
