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


def shared_budget(data,source_index,geometry):
    """Optional integrated opportunity, in nutrient index units, not mass.

    Absent means legacy snapshot. Present empty/wrong direction means no
    opportunity. Malformed state fails closed instead of legacy fallback.
    """
    regional=data["regionalEnvironment"]
    if "sharedBoundaryBudget" not in regional: return None
    value=regional["sharedBoundaryBudget"]
    if (not isinstance(value,dict) or set(value)!={"version","direction","rows"}
            or type(value["version"]) not in (int,float) or value["version"]!=1
            or type(value["direction"]) not in (int,float) or value["direction"] not in (-1,0,1)
            or not isinstance(value["rows"],list)):
        raise ValueError("shared boundary integrated budget")
    direction=value["direction"];rows=value["rows"]
    if direction==-1:
        if rows: raise ValueError("shared boundary empty integrated budget")
        return [0.0]*len(geometry)
    if len(rows)!=len(geometry): raise ValueError("shared boundary integrated geometry")
    amounts=[]
    for row,band in zip(rows,geometry):
        if (not isinstance(row,dict) or set(row)!={"id","minDepth","maxDepth","amount"}
                or (row["id"],row["minDepth"],row["maxDepth"])!=band):
            raise ValueError("shared boundary integrated band")
        amounts.append(number(row["amount"],0,10))
    return amounts if direction==source_index else [0.0]*len(geometry)


def validate_snapshot_budget(data):
    """Check persisted opportunity before the snapshot can become authority.

    This does not call cells()/validate(), avoiding a recursive validation
    path. The existing native restore still validates the full water column.
    """
    regional=data.get("regionalEnvironment")
    if not isinstance(regional,dict) or "sharedBoundaryBudget" not in regional: return
    rows=regional.get("waterColumn")
    if not isinstance(rows,list) or not 1<=len(rows)<=8:
        raise ValueError("shared boundary persisted water geometry")
    geometry=[];seen=set()
    for row in rows:
        if not isinstance(row,dict) or not isinstance(row.get("id"),str) or row["id"] in seen:
            raise ValueError("shared boundary persisted band identity")
        top=number(row.get("minDepth"),0,12000);bottom=number(row.get("maxDepth"),0,12000)
        if bottom<=top or (geometry and top!=geometry[-1][2]):
            raise ValueError("shared boundary persisted band geometry")
        seen.add(row["id"]);geometry.append((row["id"],top,bottom))
    shared_budget(data,0,geometry)


def consume_shared_budget(before,after,bands,source_index):
    geometry,_=cells({"data":before})
    amounts=shared_budget(before,source_index,geometry)
    if amounts is None: return
    if len(bands)!=len(amounts) or any(row["amount"]>amount+1e-10 for row,amount in zip(bands,amounts)):
        raise ValueError("shared boundary integrated budget exhausted")
    value=after["regionalEnvironment"]["sharedBoundaryBudget"]
    if value["direction"]!=source_index:
        raise ValueError("shared boundary integrated direction")
    for row,amount,requested in zip(value["rows"],amounts,bands):
        row["amount"]=max(0.,amount-requested["amount"])


def local_candidate(data,bands,*,source_index,direction):
    """Apply a bounded, exact band payload to the current local facing cell.

    This is a pure candidate, not a debit proof or an authorization to
    credit. The caller must retain exact signed mass in durable escrow.
    """
    from .shared_ledger_gate import require_inventory
    from .shared_stock_plan import SCALE
    if (type(source_index) is not int or source_index not in (0,1)
            or direction not in ("debit","credit","refund") or not isinstance(bands,list)):
        raise ValueError("shared boundary local identity")
    if (data["balance"]["boundaryMode"]!="open" or data["ecology"]["environment_enabled"] is not True
            or data["life"]["mode"]!="natural"):
        raise ValueError("shared boundary closed or disabled")
    require_inventory(data)
    geometry,grid=cells({"data":data})
    if len(bands)!=len(geometry):
        raise ValueError("shared boundary band count")
    amounts=[]
    for row,band in zip(bands,geometry):
        if not isinstance(row,dict) or set(row)!={"id","minDepth","maxDepth","amount"} or (row["id"],row["minDepth"],row["maxDepth"])!=band:
            raise ValueError("shared boundary band binding")
        amounts.append(number(row["amount"],0,100*MAX_FRACTION))
    if math.fsum(amounts)>100*MAX_FRACTION+1e-10:
        raise ValueError("shared boundary batch fraction")
    moved=math.fsum(amounts)/SCALE
    credit=direction in ("credit","refund");sign=1 if credit else -1
    cell=(0 if source_index==0 else COLUMNS-1) if direction=="credit" else (COLUMNS-1 if source_index==0 else 0)
    after=deepcopy(data)
    if moved==0:
        return {"data":after,"mass":0,"direction":direction,"ecologyWrites":False}
    if credit:
        if math.fsum(x for row in grid for x in row)+math.fsum(amounts)>100+1e-8:
            raise ValueError("shared boundary receiver capacity")
    elif any(amount>row[cell]*MAX_FRACTION+1e-10 for row,amount in zip(grid,amounts)):
        raise ValueError("shared boundary donor cell fraction")
    for row,amount in zip(grid,amounts):
        row[cell]+=sign*amount
    if any(x<0 or not math.isfinite(x) for row in grid for x in row):
        raise ValueError("shared boundary local cell underflow")
    column=after["regionalEnvironment"]["waterColumn"]
    for row,values in zip(column,grid):
        total=math.fsum(values)
        row["nutrients"]=total
        if total>0:
            row["horizontalWeights"]=[value/total for value in values]
    total=math.fsum(row["nutrients"] for row in column)
    if not 0<=total<=100:
        raise ValueError("shared boundary candidate capacity")
    after["ecology"]["nutrients"]=total
    balance=after["balance"];ledger=balance["materialLedger"]
    ledger["mineralIn" if credit else "mineralOut"]+=moved
    ledger["externalInput" if credit else "externalOutput"]+=moved
    gate=balance["sixPoolGate"]
    gate["current"]+=sign*moved
    gate["input" if credit else "output"]+=moved
    gate["residual"]=gate["current"]-(gate["opening"]+gate["input"]-gate["output"])
    gate["tolerance"]=max(.005,max(abs(gate["input"]),abs(gate["output"]))*1e-8)
    gate["poolChecks"]["mineral"]["tolerance"]=max(.002,ledger["mineralIn"]*1e-8)
    gate["poolTolerance"]=max(gate["poolChecks"][k]["tolerance"] for k in ("digest","gut","mineral"))
    gate["poolChecks"]["five"]["tolerance"]=max(.005,ledger["externalInput"]*1e-8)
    balance.pop("sixPoolShadow",None);after.pop("commitJournal",None)
    require_inventory(after);validate(after)
    _,actual=cells({"data":after})
    if any(not plan.close(x,y) for actual_row,wanted_row in zip(actual,grid) for x,y in zip(actual_row,wanted_row)):
        raise ValueError("shared boundary candidate spatial mismatch")
    if not plan.close((total-data["ecology"]["nutrients"])/SCALE,sign*moved):
        raise ValueError("shared boundary candidate mineral delta")
    return {"data":after,"mass":moved,"direction":direction,"ecologyWrites":False}


def prepare(left,right,repo,flow_x,dt,*,now=None):
    """Construct exact ledger-compatible candidate heads for one face."""
    proposal=preview(left,right,repo,flow_x,dt,now=now)
    source_index=0 if proposal["direction"]=="left_to_right" else 1
    geometry,_=cells(left)
    bands=[{"id":ident,"minDepth":top,"maxDepth":bottom,"amount":row["amount"]}
           for (ident,top,bottom),row in zip(geometry,proposal["bands"])]
    candidates=[]
    for i,snapshot in enumerate((left,right)):
        result=local_candidate(snapshot["data"],bands,source_index=source_index,
            direction="debit" if i==source_index else "credit")
        candidates.append(result["data"])
    x,y=candidates
    if not plan.close(left["data"]["balance"]["sixPoolGate"]["current"]+right["data"]["balance"]["sixPoolGate"]["current"],
                      x["balance"]["sixPoolGate"]["current"]+y["balance"]["sixPoolGate"]["current"]):
        raise ValueError("shared boundary candidate pair conservation")
    return {**proposal,"leftAfter":x,"rightAfter":y,"movedMineralMass":result["mass"],
            "leftAfterDigest":plan.hash_snapshot(x),"rightAfterDigest":plan.hash_snapshot(y),
            "applyAllowed":False,"nativeRestoreVerified":False}
