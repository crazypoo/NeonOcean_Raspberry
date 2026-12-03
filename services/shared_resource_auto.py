"""Conservative stock-only automatic offer selection for a pinned pair.

The target requests a bounded amount only when below the pilot low-water
mark and the donor has a surplus. The signed offer causes the engine to
recheck the donor reserve at the exact debit head. No automatic trust.
"""
import secrets
import time
from . import shared_resource_v2 as resource, shared_stock_plan as stock
from . import shared_v2_store as v2, shared_runtime as runtime
from . import shared_contract as wire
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
    candidates=[]
    for kind in stock.TRANSPORT:
        deficit=max(0.,resource.AUTO_LOW-stock.number(local[kind],stock.LIMIT))
        surplus=max(0.,stock.number(remote_stocks[kind],stock.LIMIT)-resource.AUTO_RESERVE)
        amount=min(deficit,surplus,budget)
        if amount>=resource.AUTO_MIN:
            candidates.append((deficit,kind,amount))
    if not candidates: return None
    _,kind,amount=sorted(candidates,key=lambda r:(-r[0],r[1]))[0]
    return [{"id":id,"stock":kind,"amount":amount}]


def select(master,key,pins,repo,inventory,*,source_index,now=None):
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
        count,pending=v2.resource_capacity(v2.events(store.db,verify_resources=False))
        if count+pending>=v2.MAX_RESOURCE_EVENTS: return None
        id=secrets.token_hex(32)
        rows=choose(snapshot["data"],inventory["stocks"],id)
        result=None if rows is None else resource.offer(snapshot,repo,key,pins,
            source=inventory["source"],source_scope=inventory["sourceScope"],target_scope=auth["scope"],
            activation=activation,id=id,kind="stock",rows=rows,source_index=source_index,now=stamp,auto_stock=True)
    finally: store.close()
    if v2.target_activation(master,scope)!=activation:
        raise ValueError("resource auto target activation changed")
    return result
