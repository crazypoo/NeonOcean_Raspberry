"""Owner-local read-only V2 migration audit. Never a network API or recovery command."""
import argparse
import json
from pathlib import Path
from . import shared_v2_store as v2, shared_v2_capsule as cap
from . import shared_tls as tls, shared_settlement as settlement
from .shared_v2_link import verify_receipt
from .world_store import WorldStore
from .worlds import Worlds

HEALTH_CAUSES=frozenset(("heat","cold","salinity","hypoxia","water_quality","starvation","disease","predation","combat","air_deprivation","stress","acclimation","acidification","age"))

def health_history(row):
    """Same bounded cause vocabulary/counters as native/reference Health."""
    import math
    h=row.get("health_history")
    if h is None: return None
    if not isinstance(h,dict) or set(h)!={"damage","burden","recovery","last"}:
        raise ValueError("v2 health evidence shape")
    for key,limit in (("damage",1e9),("burden",100)):
        values=h[key]
        if not isinstance(values,dict) or set(values)-HEALTH_CAUSES or any(type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=limit for v in values.values()):
            raise ValueError("v2 health evidence counter")
    if type(h["recovery"]) not in (int,float) or not math.isfinite(h["recovery"]) or not 0<=h["recovery"]<=1e9 or h["last"] not in HEALTH_CAUSES|{""}:
        raise ValueError("v2 health evidence recovery")
    return h

def inspect(master,peer_pins):
    """Require all historical peer keys; a missing pin is not a valid audit.

    The retained latest-head guard and actual signature checks are distinct:
    a matching digest alone does not authenticate a remote receipt.
    """
    worlds=Worlds(master);scope=worlds.context()
    if worlds.transitioning(): raise ValueError("v2 audit world transitioning")
    root=worlds.world_root(scope["worldId"])
    if not v2.present(root): raise ValueError("v2 audit requires enrollment")
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        authority=v2.guard(root,store.db)
        if authority["worldId"]!=scope["worldId"]: raise ValueError("v2 audit world binding")
        owner=authority["owner"]
        pins={**peer_pins,owner:bytes.fromhex(authority["public"])}
        anchor=v2.ota_anchor(root,store.db)
        log=v2.events(store.db)
        snapshot=store.load()
        live={r["uuid"] for r in snapshot["data"]["world"]["creatures"]}
        lineage=snapshot["data"]["life"]["lineage"]
        from . import shared_resource_journal as resource, shared_contact as contact
        rows=[];health=[];resource_rows=[];contact_rows=[];cooperative_rows=[]
        from . import shared_group_decision as cooperative
        for id,kind,uid,digest,*generation in log:
            if kind in cooperative.COOPERATIVE_KINDS:
                event=v2.existing(store.db,id,kind)
                if kind==cooperative.COOPERATIVE_COUNTER_KIND:
                    from .shared_capture_receipt import verify_counter_confirmation
                    plan=verify_counter_confirmation(store.db,event,authority,pins)
                    cooperative_rows.append({"id":id,"request":plan["request"],"kind":plan["kind"],
                        "planDigest":cap.hash_value(plan),"digest":digest,"stage":kind,"writes":False,
                        "counterResult":event["ack"]["counterReceipt"]["body"]})
                    continue
                if kind==cooperative.COOPERATIVE_EXECUTION_KIND:
                    from .shared_capture_receipt import verify_retained_terminal
                    plan=verify_retained_terminal(store.db,event,authority,pins)
                    row={"id":id,"request":plan["request"],"kind":plan["kind"],
                        "planDigest":event["planDigest"],"digest":digest,"stage":kind,"writes":False,
                        "outcome":event["outcome"],"snapshotId":event["snapshotId"]}
                    if "defenseResult" in event: row["defenseResult"]=event["defenseResult"]
                    cooperative_rows.append(row)
                    continue
                plan=cooperative.verify_cooperative_event(event,authority,pins)
                cooperative_rows.append({"id":id,"request":plan["request"],"kind":plan["kind"],
                                         "planDigest":cap.hash_value(plan),"digest":digest,"stage":kind,"writes":False})
                continue
            if kind in contact.KINDS:
                from . import shared_resource_archive as archive
                raw=archive.lookup(store.db,v2.TABLE,id)[0]
                event=json.loads(raw)
                row=contact.audit_record(event,authority,pins)
                if row["purpose"] in ("capture","guard") and event["result"] is not None:
                    from . import shared_capture_receipt as execution
                    # A hit in this journal means admission, not injury.
                    row["admission"]=row.pop("outcome")
                    if row["admission"]=="hit":
                        if kind=="contact_result":
                            row["nativeExecution"]=execution.evidence(store,event["attempt"],event["result"],pins)
                            _,offer=contact.read_attempt(event["attempt"],pins)
                            origin={"request":offer["id"],"actor":offer["actor"],"target":offer["victim"]}
                            native_settlement=execution.settlement_evidence(store.db,snapshot["data"],offer["victim"],origin,snapshot["snapshotId"])
                            if native_settlement is not None: row["nativeSettlement"]=native_settlement
                        elif kind=="contact_ack":
                            _,offer=contact.read_attempt(event["attempt"],pins)
                            if offer["version"]==7:
                                proof=execution.verify_cooperative_terminal(event["result"],event["attempt"],pins)
                                row["nativeExecution"]={"outcome":proof["nativeOutcome"],"key":proof["evidenceKey"]}
                                if "defenseResult" in proof: row["defenseResult"]=proof["defenseResult"]
                            else:
                                proof=execution.load_receipt(store.root,event,pins)
                                row["nativeExecution"]=None if proof is None else proof["body"]["evidence"]
                contact_rows.append({**row,"digest":digest})
                continue
            if kind in resource.KINDS:
                from . import shared_resource_archive as archive
                raw=archive.lookup(store.db,v2.TABLE,id)[0]
                event=json.loads(raw)
                body,_,historical=resource.verify(event)
                if any(pins.get(peer)!=pub for peer,pub in historical.items()):
                    raise ValueError("v2 resource historical peer pin unavailable")
                resource_rows.append({"id":id,"request":body["id"],"kind":kind,
                    "resourceKind":body["kind"],"mass":body["mass"],"digest":digest})
                continue
            event=v2.existing(store.db,id,kind)
            capsule=event["capsule"];body,o=cap.read_capsule(capsule,pins)
            source=kind in ("export","refund")
            if (o["source"] if source else o["target"])!=owner or (body["sourceScope"] if source else o["targetScope"])!=authority["scope"]:
                raise ValueError("v2 audit event authority binding")
            if kind=="import": verify_receipt(event["receipt"],capsule,o,pins)
            if kind in ("refund","refusal"): cap.verify_refusal(capsule,v2.verify_terminal_event(event),pins)
            delivered=id in anchor["receipts"]
            if delivered:
                receipt=settlement.private_read(v2.directory(root)/("v2-delivery-"+id+".json"))
                verify_receipt(receipt,capsule,o,pins)
                if cap.hash_value(receipt)!=anchor["receipts"][id]: raise ValueError("v2 audit receipt changed")
            history=health_history(body["creature"])
            if history is not None: health.append({"uuid":uid,"kind":kind,"eventId":id,"history":history})
            rows.append({"id":id,"kind":kind,"subject":uid,"generation":generation[0] if generation else 0,
                         "digest":digest,"capsuleDigest":cap.hash_value(capsule),"deliveryConfirmed":delivered})
        subjects=[]
        for uid,(generation,role) in sorted(v2.latest_roles(log).items()):
            row=lineage.get(uid)
            # Current lineage always takes precedence over archived history:
            # a returned resident may legitimately retain an old archive row.
            if row is None:
                epoch=snapshot["data"].get("archiveEpoch")
                archived=store.db.execute("SELECT 1 FROM lineage_archive WHERE epoch=? AND uuid=? AND snapshot_id<=?",
                    (epoch,uid,snapshot["snapshotId"])).fetchone() if isinstance(epoch,str) else None
                if archived is not None:
                    row=store.archived_lineage(uid,snapshot["data"],snapshot["snapshotId"])
                    if not isinstance(row,dict) or row.get("uuid")!=uid:
                        raise ValueError("v2 audit archived lineage integrity")
            status="live" if uid in live else ("dead" if row and row.get("death_at") is not None else ("departed" if role=="export" else ("refused" if role=="refusal" else "not_live")))
            subjects.append({"uuid":uid,"generation":generation,"lastRole":role,"localStatus":status})
            current=next((r for r in snapshot["data"]["world"]["creatures"] if r["uuid"]==uid),None)
            history=health_history(current if current is not None else row or {})
            if history is not None:
                health.append({"uuid":uid,"kind":"current" if current is not None else "lineage","head":snapshot["snapshotId"],"history":history})
        if v2.ota_anchor(root,store.db)!=anchor: raise ValueError("v2 audit evidence changed")
        result={"version":1,"worldId":scope["worldId"],"worldEpoch":scope["worldEpoch"],
                "head":anchor["checkpoint"]["head"],"journalDigest":anchor["checkpoint"]["journalDigest"],
                "events":rows,"subjects":subjects,"healthEvidence":health,"cancelledOffers":sorted(anchor["cancellations"]),
                "writes":False,"recoveryAllowed":False}
        if resource_rows: result["resourceEvents"]=resource_rows
        if contact_rows: result["contactEvents"]=contact_rows
        if cooperative_rows: result["cooperativeEvidence"]=cooperative_rows
    finally: store.close()
    if worlds.context()!=scope or worlds.transitioning(): raise ValueError("v2 audit activation changed")
    return result

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--master",type=Path,required=True)
    parser.add_argument("--peer-cert",type=Path,action="append",default=[])
    args=parser.parse_args()
    if len(args.peer_cert)>8: parser.error("too many historical peer certificates")
    certs=[]
    for path in args.peer_cert:
        with path.open("rb") as stream: raw=stream.read(8193)
        if len(raw)>8192: parser.error("certificate budget")
        certs.append(raw.decode("ascii"))
    pins={k:bytes.fromhex(v) for k,v in tls.Trust(certs).pins.items()} if certs else {}
    print(json.dumps(inspect(args.master,pins),sort_keys=True,separators=(",",":")))

if __name__=="__main__": main()
