"""Owner-only, read-only shared transaction activity.

Pages traverse the anchored active and cold journals, not remote observation.
Stable event IDs are suitable for deduplication, but offer-time ordering is
not an incremental push cursor. No write permission or current-residency claim.
"""
import json
import math
import os
import sqlite3
from . import shared_control as control, shared_contract as wire
from . import shared_v2_store as v2, shared_v2_capsule as cap
from . import shared_resource_archive as archive, shared_resource_journal as resource
from . import shared_settlement as settlement, shared_leave_status as leave
from .shared_v2_link import verify_receipt
from .world_store import WorldStore
from .worlds import Worlds

OP="shared_activity_v1"
PAGE=6


def position(row):
    return (-row["issuedAt"],row["id"])


def cursor(value):
    if (not isinstance(value,dict) or set(value)!={"id","issuedAt"} or not wire.hex64(value["id"])
            or type(value["issuedAt"]) not in (int,float) or not math.isfinite(value["issuedAt"])
            or not 0<=value["issuedAt"]<=253402300799):
        raise ValueError("shared activity cursor")
    return value


def page(root,scope,peer_pins,before=None):
    """A consistent local page; no network calls or writer lock."""
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.guard(root,store.db)
        if auth["worldId"]!=scope["worldId"]: raise ValueError("shared activity world")
        owner=auth["owner"];pins={**peer_pins,owner:bytes.fromhex(auth["public"])}
        # Receipts are separate immutable files, not part of the SQLite
        # read transaction. Recheck the anchor before publishing the page.
        opening=v2.ota_anchor(root,store.db)
        rows=[]
        def add(row):
            cursor({"id":row["id"],"issuedAt":row["issuedAt"]})
            if before is not None and position(row)<=position(before): return
            rows.append(row)
            rows.sort(key=position)
            del rows[PAGE+1:]
        # The guard already anchors the full retained journal. Recheck every
        # displayed row against the current approved bilateral keys.
        for event_id,kind,uid,raw,digest,_ in archive.logical_rows(store.db,v2.TABLE):
            if v2.sha(raw)!=digest: raise ValueError("shared activity digest")
            event=json.loads(raw)
            if kind in resource.KINDS:
                b,_,historic=resource.verify(event)
                resource.bind_owner(event,b,historic,auth)
                if any(pins.get(peer)!=pub for peer,pub in historic.items()): continue
                peer=b["target"] if b["source"]==owner else b["source"]
                add({"id":event_id,"request":b["id"],"kind":kind,"peer":peer,"issuedAt":b["issuedAt"],
                     "resource":{"kind":b["kind"],"mass":b["mass"]}})
                continue
            capsule=event["capsule"];o=capsule["body"]["offer"]["body"]
            source=kind in ("export","refund")
            peer=o["target"] if source else o["source"]
            if peer not in peer_pins: continue
            pair={owner:pins[owner],peer:pins[peer]}
            body,o=cap.read_capsule(capsule,pair)
            if (o["source"] if source else o["target"])!=owner or (body["sourceScope"] if source else o["targetScope"])!=auth["scope"]:
                raise ValueError("shared activity resident scope")
            if kind=="import": verify_receipt(event["receipt"],capsule,o,pair)
            if kind in ("refusal","refund"): cap.verify_refusal(capsule,v2.verify_terminal_event(event),pair)
            common={"request":o["id"],"peer":peer,"issuedAt":o["issuedAt"],
                    "resident":{"subject":o["subject"],"species":body["creature"]["spec"]["id"],
                                "generation":v2.event_generation(event)}}
            add({"id":event_id,"kind":"resident_"+kind,**common})
            if kind=="export":
                try: receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+o["id"]+".json"))
                except FileNotFoundError: receipt=None
                if receipt is not None:
                    verify_receipt(receipt,capsule,o,pair)
                    # A later durable receipt is a distinct immutable event.
                    add({"id":cap.hash_value({"domain":"shared-activity-delivery-v1","request":o["id"],"receipt":receipt}),
                         "kind":"resident_delivery",**common})
        if v2.ota_anchor(root,store.db)!=opening:
            raise ValueError("shared activity receipt evidence changed")
        return {"events":rows[:PAGE],"next":{k:rows[PAGE-1][k] for k in ("id","issuedAt")} if len(rows)>PAGE else None}
    finally: store.close()


def command(master,cmd,scope,owner,env=os.environ):
    base={"op","worldId","worldEpoch"}
    if (not isinstance(owner,str) or not owner or not isinstance(cmd,dict) or set(cmd) not in (base,base|{"before"})
            or cmd["op"]!=OP or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items())):
        raise ValueError("shared activity owner request")
    before=cursor(cmd["before"]) if "before" in cmd else None
    result={"version":1,**scope,"ecologyWrites":False}
    from .shared_owner_lifecycle import configured
    try:
        if not configured(env): raise ValueError("shared activity unavailable")
        worlds=Worlds(master)
        if worlds.transitioning() or worlds.context()!=scope: raise ValueError("shared activity activation")
        root=worlds.world_root(scope["worldId"])
        opening=control.read(master);trusted=leave._trusted_pins(root,env)
        value=page(root,scope,trusted[0],before)
        if worlds.transitioning() or worlds.context()!=scope or control.read(master)!=opening or leave._trusted_pins(root,env)!=trusted:
            raise ValueError("shared activity authority changed")
        return {**result,"available":True,**value}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,RecursionError):
        return {**result,"available":False}
