"""Read-only lifecycle evidence for an exact committed migration.

Only the directly receiving owner can attest its latest committed local
state. Absence, loss of connectivity and onward transfer are never death.
No remote damage, corpse creation, ownership change or push delivery.
"""
import math
import secrets
import socket
from pathlib import Path
from . import shared_v2_store as v2, shared_v2_capsule as cap
from . import shared_tls as tls, shared_peer as peer, shared_contract as wire
from .worlds import Worlds
from .world_store import WorldStore
from .shared_transfer_plan import hash_snapshot

REQUEST="resident_lifecycle_query_v2"
DOMAIN="resident-lifecycle-state-v2"
LIMIT=8192
STATES=("alive","dead","departed","superseded","unknown")


def query(capsule,nonce):
    o=capsule["body"]["offer"]["body"]
    return {"kind":REQUEST,"id":o["id"],"digest":cap.hash_value(capsule["body"]["offer"]),"nonce":nonce}


def project(store,auth,capsule,pins):
    from .shared_v2_link import verify_receipt
    body,o=cap.read_capsule(capsule,pins)
    if (o["target"],o["targetScope"])!=(auth["owner"],auth["scope"]):
        raise ValueError("resident lifecycle receiving authority")
    event=v2.existing(store.db,o["id"],"import")
    if event is None or event["capsule"]!=capsule:
        raise ValueError("resident lifecycle committed arrival missing")
    verify_receipt(event["receipt"],capsule,o,pins)
    snap=store.load()
    if not snap or snap["recovered"] is not False or snap["snapshotId"]!=snap["headSnapshotId"]:
        raise ValueError("resident lifecycle head")
    sid,raw,digest=v2.head(store.db)
    if sid!=snap["snapshotId"] or hash_snapshot(snap["data"])!=digest:
        raise ValueError("resident lifecycle checkpoint")
    uid=o["subject"];generation=cap.generation(o)
    latest=v2.latest_roles(v2.events(store.db,verify_resources=False)).get(uid)
    if latest is None or latest[0]<generation: raise ValueError("resident lifecycle history")
    d=snap["data"];live=[c for c in d["world"]["creatures"] if c["uuid"]==uid]
    death=None
    if latest!=(generation,"import"):
        state="departed" if latest[1]=="export" else "superseded"
    else:
        row=d["life"]["lineage"].get(uid)
        evidence="current"
        if row is None:
            row=store.archived_lineage(uid,d,sid);evidence="archive"
        if row is None:
            if live: raise ValueError("resident lifecycle live lineage missing")
            state="unknown"
        else:
            if row.get("uuid")!=uid or row.get("species_id")!=body["creature"]["spec"]["id"]:
                raise ValueError("resident lifecycle lineage identity")
            if row.get("death_at") is not None:
                if live or row.get("removed_at") is not None: raise ValueError("resident lifecycle contradictory death")
                at=row["death_at"];cause=row.get("death_cause")
                age=row.get("age_at_death")
                if (any(type(x) not in (int,float) or not math.isfinite(x) or x<0 for x in (at,age))
                        or not isinstance(cause,str) or not 1<=len(cause)<=64):
                    raise ValueError("resident lifecycle death evidence")
                state="dead"
                death={"at":at,"age":age,"cause":cause,"evidence":evidence,"lineageDigest":cap.hash_value(row)}
            elif len(live)==1 and row.get("removed_at") is None and evidence=="current":
                state="alive"
            elif not live: state="unknown"
            else: raise ValueError("resident lifecycle contradictory state")
    return {"version":2,"id":o["id"],"subject":uid,"capsuleDigest":cap.hash_value(capsule),
            "owner":o["target"],"scope":o["targetScope"],"generation":generation,
            "head":sid,"headDigest":digest,"state":state,"death":death}


def reply(endpoint,sock,request):
    endpoint.require_policy()
    if (not isinstance(request,dict) or set(request)!={"kind","id","digest","nonce"}
            or request["kind"]!=REQUEST or not all(wire.hex64(request[k]) for k in ("id","digest","nonce"))):
        raise ValueError("resident lifecycle query")
    worlds=Worlds(endpoint.master)
    if worlds.transitioning() or worlds.context()!=endpoint.scope: raise ValueError("resident lifecycle activation")
    store=WorldStore(worlds.world_root(endpoint.scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,endpoint.scope,endpoint.key)
        event=v2.existing(store.db,request["id"],"import")
        if event is None: raise ValueError("resident lifecycle arrival unavailable")
        capsule=event["capsule"];_,o=cap.read_capsule(capsule,endpoint.pins)
        if (o["source"],o["target"])!=(endpoint.remote,endpoint.owner) or request!=query(capsule,request["nonce"]):
            raise ValueError("resident lifecycle query authority")
        body=project(store,auth,capsule,endpoint.pins)
        proof=cap.signed(DOMAIN,{**body,"nonce":request["nonce"]},endpoint.key)
    finally: store.close()
    endpoint.require_policy()
    if worlds.transitioning() or worlds.context()!=endpoint.scope: raise ValueError("resident lifecycle activation changed")
    tls.send(sock,proof,LIMIT)


def verify(capsule,proof,pins,nonce):
    _,o=cap.read_capsule(capsule,pins)
    b=cap.verify(DOMAIN,proof,o["target"],pins)
    expected={"version":2,"id":o["id"],"subject":o["subject"],"capsuleDigest":cap.hash_value(capsule),
              "owner":o["target"],"scope":o["targetScope"],"generation":cap.generation(o),"nonce":nonce}
    if (not isinstance(b,dict) or set(b)!=set(expected)|{"head","headDigest","state","death"}
            or any(b[k]!=v for k,v in expected.items()) or not wire.hex64(nonce)
            or type(b["head"]) is not int or b["head"]<=o["head"]
            or not wire.hex64(b["headDigest"]) or b["state"] not in STATES):
        raise ValueError("resident lifecycle proof binding")
    d=b["death"]
    if b["state"]=="dead":
        if (not isinstance(d,dict) or set(d)!={"at","age","cause","evidence","lineageDigest"}
                or d["evidence"] not in ("current","archive") or not wire.hex64(d["lineageDigest"])
                or not isinstance(d["cause"],str) or not 1<=len(d["cause"])<=64
                or any(type(d[k]) not in (int,float) or not math.isfinite(d[k]) or d[k]<0 for k in ("at","age"))):
            raise ValueError("resident lifecycle death proof")
    elif d is not None: raise ValueError("resident lifecycle unexpected death")
    return b


def fetch(master,identity_root,trust,network,address,port,id):
    """Owner-local exact export lookup and authenticated remote observation."""
    from .shared_v2_link import ALPN
    if not wire.hex64(id): raise ValueError("resident lifecycle id")
    ctx,local=tls.context(identity_root,trust,False)
    key,owner,pub=local
    if len(trust.pins)!=1 or owner in trust.pins: raise ValueError("resident lifecycle exact peer")
    remote=next(iter(trust.pins));pins={owner:pub,remote:bytes.fromhex(trust.pins[remote])}
    worlds=Worlds(master);scope=worlds.context()
    if worlds.transitioning(): raise ValueError("resident lifecycle activation")
    store=WorldStore(worlds.world_root(scope["worldId"]),readonly=True)
    try:
        store.db.execute("BEGIN")
        auth=v2.owner_scope(store,scope,key)
        event=v2.existing(store.db,id,"export")
        if event is None: raise ValueError("resident lifecycle export missing")
        capsule=event["capsule"];body,o=cap.read_capsule(capsule,pins)
        if (o["source"],o["target"],body["sourceScope"])!=(owner,remote,auth["scope"]) or v2.existing(store.db,v2.refund_id(capsule),"refund") is not None:
            raise ValueError("resident lifecycle export authority")
    finally: store.close()
    ctx.set_alpn_protocols([ALPN])
    address=peer.private_endpoint(address,network)
    if type(port) is not int or not 1<=port<=65535: raise ValueError("resident lifecycle port")
    nonce=secrets.token_hex(32)
    with socket.create_connection((address,port),timeout=3) as raw:
        with ctx.wrap_socket(raw,server_hostname=None) as sock:
            identity,rpub=trust.identify(sock.getpeercert(binary_form=True))
            if identity!=remote or rpub!=pins[remote] or sock.selected_alpn_protocol()!=ALPN:
                raise ValueError("resident lifecycle TLS identity")
            tls.send(sock,query(capsule,nonce),2048)
            proof=tls.receive(sock,LIMIT)
    verify(capsule,proof,pins,nonce)
    if worlds.transitioning() or worlds.context()!=scope: raise ValueError("resident lifecycle activation changed")
    return proof


def main():
    import argparse
    import ipaddress
    import json
    parser=argparse.ArgumentParser(description=__doc__)
    for name in ("master","identity-root","peer-cert"):
        parser.add_argument("--"+name,type=Path,required=True)
    for name in ("network","address","id"):
        parser.add_argument("--"+name,required=True)
    parser.add_argument("--port",type=int,required=True)
    args=parser.parse_args()
    if args.peer_cert.stat().st_size>8192: parser.error("certificate budget")
    result=fetch(args.master,args.identity_root,tls.Trust([args.peer_cert.read_text()]),
                 ipaddress.IPv4Network(args.network,strict=True),args.address,args.port,args.id)
    print(json.dumps(result,sort_keys=True,separators=(",",":")))


if __name__=="__main__": main()
