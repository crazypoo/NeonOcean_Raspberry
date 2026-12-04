"""Conservative automatic stock and boundary offer selection for a pinned pair.

The target requests a bounded amount only when below the pilot low-water
mark and the donor has a surplus. The signed offer causes the engine to
recheck the donor reserve at the exact debit head. No automatic trust.
"""
import math
import secrets
import time
from . import shared_resource_v2 as resource, shared_stock_plan as stock
from . import shared_v2_store as v2, shared_runtime as runtime, shared_v2_capsule as cap
from . import shared_contract as wire, shared_boundary_flux as flux, shared_detritus_plan as organic
from .worlds import Worlds
from .world_store import WorldStore


def choose(data,remote_stocks,id):
    if not wire.hex64(id) or set(remote_stocks)!=set(stock.TRANSPORT):
        raise ValueError("resource auto identity or inventory")
    stock.reconcile(data)
    local=data["balance"]["stocks"]
    b=data["balance"];clock=stock.number(data["ecology"]["clock"])
    window=int(clock/3600)
    prior=b["importWindow"]
    if type(prior) not in (int,float) or not 0<=prior<=window or prior!=int(prior):
        raise ValueError("resource auto import window")
    used=stock.number(b["importUsed"],stock.IMPORT_LIMIT)
    budget=min(resource.AUTO_BATCH,stock.IMPORT_LIMIT-(used if prior==window else 0.0))
    from .shared_feeding_plan import live_stock_targets
    targets=live_stock_targets(data,resource.AUTO_LOW)
    candidates=[]
    for kind in stock.TRANSPORT:
        deficit=max(0.,targets[kind]-stock.number(local[kind],stock.LIMIT))
        surplus=max(0.,stock.number(remote_stocks[kind],stock.LIMIT)-resource.AUTO_RESERVE)
        amount=min(deficit,surplus,budget)
        if amount>=resource.AUTO_MIN:
            candidates.append((deficit,kind,amount))
    if not candidates: return None
    # Admit one minimum-sized portion per eligible stock before assigning
    # remaining capacity to the greatest deficit. One signed transaction
    # retains the existing aggregate mass and import-window limits.
    ranked=sorted(candidates,key=lambda r:(-r[0],r[1]))
    if len(ranked)==1:
        _,kind,amount=ranked[0]
        return [{"id":id,"stock":kind,"amount":amount}]
    allocated={}
    for _,kind,limit in ranked:
        if budget-math.fsum(allocated.values())<resource.AUTO_MIN: break
        allocated[kind]=resource.AUTO_MIN
    for _,kind,limit in ranked:
        if kind not in allocated: continue
        remaining=max(0.,budget-math.fsum(allocated.values()))
        proposed=min(limit,allocated[kind]+remaining)
        other=[v for k,v in allocated.items() if k!=kind]
        # Avoid exceeding the exact signed aggregate cap through rounding.
        if math.fsum([*other,proposed])>budget:
            proposed=math.nextafter(proposed,0.)
        if proposed>=allocated[kind]:
            allocated[kind]=proposed
    rows=[{"id":id if i==0 else cap.hash_value({"domain":"resource-auto-stock-row-v2","offer":id,"stock":kind}),
           "stock":kind,"amount":amount} for i,(kind,amount) in enumerate(allocated.items())]
    if not rows: return None
    return resource.payload("stock",rows,0)[0]


def boundary_inventory(data,source_index,*,recipient=None,now=None):
    """Export only bounded facing seam candidates; no resident snapshots."""
    result={"sourceIndex":source_index,"organic":[],"mineral":[]}
    fraction=resource.boundary_fraction(data,source_index)
    stamp=time.time() if now is None else now
    # Only the original predator owner can see this directed offer. Older
    # generic callers omit recipient and never advertise tagged material.
    for index,item in enumerate(data["ecology"]["detritus"]):
        tag=item.get("sharedMeal")
        if not isinstance(tag,dict) or tag.get("recipient")!=recipient or tag.get("phase")!="donor" or tag.get("expiresAt",0)<=stamp: continue
        try: row=organic.particle(item,index,source_index)
        except ValueError: continue
        result["organic"]=[row]
        return result
    if fraction<=0: return result
    # Whole large carcasses cannot share the ordinary four-unit batch.
    # Reserve an exclusive turn for one, rather than letting earlier small
    # particles continually starve it. Small particles retain their old cap.
    total=0.0
    large=None
    for index,item in enumerate(data["ecology"]["detritus"]):
        if "sharedMeal" in item: continue
        try: row=organic.particle(item,index,source_index)
        except ValueError: continue
        if row["kind"]=="carcass" and row["amount"]>resource.AUTO_ORGANIC_MASS:
            if resource.automatic_organic_budget([row],row["amount"]) and (large is None or row["amount"]>large["amount"]):
                large=row
            continue
        if len(result["organic"])>=resource.AUTO_ORGANIC_COUNT: continue
        proposed=result["organic"]+[row]
        if not resource.automatic_organic_budget(proposed,total+row["amount"]): continue
        result["organic"].append(row);total+=row["amount"]
    if large is not None: result["organic"]=[large]
    try:
        geometry,grid=flux.cells({"data":data})
        integrated=flux.shared_budget(data,source_index,geometry)
    except (ValueError,KeyError): return result
    cell=flux.COLUMNS-1 if source_index==0 else 0
    # Keep the original wire-compatible single-debit cap. Integrated
    # opportunity further restricts it; inventory itself consumes nothing.
    rows=[{"id":ident,"minDepth":top,"maxDepth":bottom,
           "amount":min(values[cell]*fraction*.5,integrated[i]) if integrated is not None else values[cell]*fraction*.5}
          for i,((ident,top,bottom),values) in enumerate(zip(geometry,grid))]
    if math.fsum(r["amount"] for r in rows)/stock.SCALE>=resource.AUTO_MINERAL_MIN:
        result["mineral"]=rows
    return result


def validate_boundary(value,source_index):
    if (not isinstance(value,dict) or set(value)!={"sourceIndex","organic","mineral"}
            or type(value["sourceIndex"]) is not int or value["sourceIndex"]!=source_index
            or source_index not in (0,1)):
        raise ValueError("resource boundary inventory")
    for kind in ("organic","mineral"):
        rows=value[kind]
        if not isinstance(rows,list): raise ValueError("resource boundary inventory rows")
        if not rows: continue
        normalized,mass=resource.payload(kind,rows,source_index)
        if normalized!=rows: raise ValueError("resource boundary inventory normalization")
        if kind=="organic" and not resource.automatic_organic_budget(rows,mass):
            raise ValueError("resource boundary inventory organic budget")
        if kind=="mineral" and (mass<resource.AUTO_MINERAL_MIN or math.fsum(r["amount"] for r in rows)>100*min(flux.MAX_FRACTION,4.5*resource.AUTO_MINERAL_STEP/flux.CELL_STEP)):
            raise ValueError("resource boundary inventory mineral budget")
    return value


def receiver_boundary_rows(data,kind,rows):
    """Fit an unsigned proposal to the current receiver's actual capacity.

    Never modify a signed offer/debit or split an organic particle. Mineral
    bands remain in the donor's signed-order geometry, with proportional
    reduction only before the receiver issues its new invitation.
    """
    if not rows: return []
    organic.require_boundary(data)
    if kind=="organic":
        slots=max(0,organic.MAX_PARTICLES-len(data["ecology"]["detritus"]))
        from .shared_capture_meal import available_recipient
        return [r for r in rows if "sharedMeal" not in r["before"] or available_recipient(data,r["before"]["sharedMeal"])][:slots]
    if kind!="mineral": raise ValueError("resource auto boundary class")
    geometry,grid=flux.cells({"data":data})
    if [(r["id"],r["minDepth"],r["maxDepth"]) for r in rows]!=geometry:
        return []
    room=max(0.,100-math.fsum(v for band in grid for v in band))
    # Use the stricter stored scalar too, retaining a tiny arithmetic margin
    # rather than relying on the tolerance of the final ledger validation.
    room=min(room,max(0.,100-stock.number(data["ecology"]["nutrients"],100)))
    total=math.fsum(r["amount"] for r in rows)
    if total<=room: return rows
    room=max(0.,room-1e-9)
    if room/stock.SCALE<resource.AUTO_MINERAL_MIN: return []
    factor=room/total
    fitted=[{**r,"amount":r["amount"]*factor} for r in rows]
    if math.fsum(r["amount"] for r in fitted)/stock.SCALE<resource.AUTO_MINERAL_MIN:
        return []
    return fitted


def candidates(data,inventory,id,source_index,*,boundary=False,rotation=0):
    """Round-robin among admissible resource classes on one owner mailbox."""
    options={"stock":choose(data,inventory["stocks"],id)}
    if boundary and "boundary" in inventory:
        view=validate_boundary(inventory["boundary"],source_index)
        for kind in ("organic","mineral"):
            try: options[kind]=receiver_boundary_rows(data,kind,view[kind])
            except (ValueError,KeyError,TypeError): options[kind]=[]
    order=resource.KINDS
    for kind in order[rotation%len(order):]+order[:rotation%len(order)]:
        rows=options.get(kind)
        if not rows: continue
        body={"kind":kind,"rows":rows,"sourceIndex":source_index,
              "mass":resource.payload(kind,rows,source_index)[1]}
        body["autoStock" if kind=="stock" else "autoBoundary"]=True
        try:
            resource.check_auto_policy(data,body,"admission")
            resource.candidate(data,body,"credit")
        except (ValueError,KeyError): continue
        return kind,rows
    return None


def select(master,key,pins,repo,inventory,*,source_index,now=None,boundary=False):
    stamp=time.time() if now is None else now
    worlds=Worlds(master);scope=worlds.context()
    activation=v2.target_activation(master,scope)
    store=WorldStore(worlds.world_root(scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,scope,key)
        if inventory["target"]!=auth["owner"] or inventory["source"] not in pins or inventory["source"]==auth["owner"]:
            raise ValueError("resource auto peer binding")
        snapshot=store.load()
        _,desc=runtime.project(snapshot,repo,stamp)
        if desc!=inventory["descriptor"] or desc["mode"]!="natural": return None
        log=v2.events(store.db,verify_resources=False)
        count,pending=v2.resource_capacity(log,store.db)
        if count+pending>=v2.MAX_RESOURCE_EVENTS: return None
        # Rotate on retained incoming terminal history, not the mutable
        # active table count. Cold compaction and outgoing transfers must
        # not reset the receiving resource-class scheduler.
        rotation=sum(row[1] in ("resource_credit","resource_refuse") for row in log)
        id=secrets.token_hex(32)
        # Do not let a stale directed particle block otherwise admissible
        # stock/mineral scheduling, including a changed target world scope.
        view=inventory
        if boundary and "boundary" in inventory:
            from .shared_capture_meal import valid
            rows=inventory["boundary"]["organic"]
            filtered=[]
            for row in rows:
                if "sharedMeal" in row["before"]:
                    tag=valid(row["before"]["sharedMeal"])
                    if (tag["recipient"],tag["recipientScope"],tag["donor"],tag["donorScope"])!=(auth["owner"],auth["scope"],inventory["source"],inventory["sourceScope"]) or stamp>=tag["expiresAt"]: continue
                filtered.append(row)
            view={**inventory,"boundary":{**inventory["boundary"],"organic":filtered}}
        selected=candidates(snapshot["data"],view,id,source_index,boundary=boundary,rotation=rotation)
        if selected is None: result=None
        else:
            kind,rows=selected
            result=resource.offer(snapshot,repo,key,pins,
                source=inventory["source"],source_scope=inventory["sourceScope"],target_scope=auth["scope"],
                activation=activation,id=id,kind=kind,rows=rows,source_index=source_index,now=stamp,
                auto_stock=kind=="stock",auto_boundary=kind!="stock")
    finally: store.close()
    if v2.target_activation(master,scope)!=activation:
        raise ValueError("resource auto target activation changed")
    return result
