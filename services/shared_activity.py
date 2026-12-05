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


def encounter_import(db,request):
    # A completed local event is a projection, not a transaction retry.
    # Export/refusal/refund/resource records for the request cannot prove
    # an arrival, but must not invalidate unrelated legitimate history.
    row=archive.lookup(db,v2.TABLE,request)
    if row is None: return None
    raw,digest=row
    if v2.sha(raw)!=digest: raise ValueError("shared encounter journal digest")
    event=json.loads(raw)
    if event["id"]!=request: raise ValueError("shared encounter journal identity")
    return event if event["kind"]=="import" else None


def encounter_after_arrival(db,actor,event_sid,arrival):
    # Only the exact imported request may explain the current visit.
    # Legacy rows have no binding: retain their transaction history but
    # do not guess which visit produced an ecological encounter.
    if arrival["kind"]!="import" or arrival["subject"]!=actor: return False
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shared_v2_movement_binding'").fetchone():
        return False
    binding=db.execute("SELECT snapshot_id,subject,kind,event_digest FROM shared_v2_movement_binding WHERE request=?",
                       (arrival["id"],)).fetchone()
    if binding is None: return False
    if tuple(binding[1:])!=(actor,"import",v2.sha(v2.tx.canonical(arrival))):
        raise ValueError("shared encounter movement binding")
    movement=db.execute(
        "SELECT snapshot_id,direction,reason FROM observe_migration_history WHERE uid=? AND snapshot_id<=? ORDER BY snapshot_id DESC LIMIT 1",
        (actor,event_sid)).fetchone()
    return movement is not None and movement[0]<event_sid and tuple(movement)==(binding[0],"arrival","shared_v2")


def page(root,scope,peer_pins,before=None,*,encounters=False,breeding=False,interactions=False,contacts=False,contact_species=False,native_capture=False):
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
            from . import shared_contact as contact, shared_group_decision as decision
            if kind in decision.COOPERATIVE_KINDS:
                # Only the committed terminal (not a certificate or action
                # bundle) can present an owner-authoritative plan detail.
                if kind==decision.COOPERATIVE_EXECUTION_KIND and native_capture and contact_species and contacts:
                    from . import shared_capture_receipt as execution
                    from .shared_capture_meal import donor_share_details
                    action=v2.existing(store.db,event["aggregate"],decision.COOPERATIVE_ACTIONS_KIND)
                    if action is None: raise ValueError("cooperative detail missing aggregate")
                    if any(pins.get(o)!=bytes.fromhex(p) for o,p in action["pins"].items()): continue
                    plan=execution.verify_retained_terminal(store.db,event,auth,pins)
                    remote=action["remote"];lead=next((r for r in remote if r["role"]=="lead"),remote[0])
                    outcome=event["outcome"]
                    row={"id":event_id,"request":plan["request"],"kind":"contact_miss" if outcome=="not_executed" else "contact_hit",
                        "peer":lead["owner"],"issuedAt":event["at"],"resident":{"subject":lead["subject"],"species":"orca","generation":0},
                        "encounterTarget":plan["target"]["subject"],"contactPurpose":"capture","contactRole":"target",
                        "contactTargetSpecies":plan["target"]["species"],"nativeOutcome":outcome,
                        "cooperativeDetail":{"planRequest":plan["request"],"aggregate":event["aggregate"],
                            "shares":donor_share_details(store,event,action,auth,pins)}}
                    if "defenseResult" in event:
                        row["defenseResult"]=event["defenseResult"]
                        confirmation=v2.existing(store.db,execution.counter_confirmation_id(event["aggregate"]),execution.COUNTER_CONFIRMATION_KIND)
                        if confirmation is not None:
                            execution.verify_counter_confirmation(store.db,confirmation,auth,pins)
                            row["counterResult"]=confirmation["ack"]["counterReceipt"]["body"]
                    add(row)
                continue
            if kind in contact.KINDS:
                attempt,offer,result,historic=contact.verify(event,auth)
                if not contacts or any(pins.get(peer)!=pub for peer,pub in historic.items()): continue
                # School negotiation is not a strike or a completed school.
                # Legacy history contract only understands combat contacts.
                if offer["purpose"] in ("school","territory","group"): continue
                if offer["purpose"] in ("capture","guard") and not (native_capture and contact_species): continue
                actor_species,target_species=contact.offer_pair(offer)
                if not contact_species and actor_species!=contact.species_pair(offer["purpose"])[0]: continue
                peer=offer["target"] if offer["source"]==owner else offer["source"]
                outcome="attempted" if result is None else result["outcome"]
                row={"id":event_id,"request":offer["id"],"kind":"contact_"+outcome,"peer":peer,
                     "issuedAt":attempt["at"] if result is None else result["at"],
                     "resident":{"subject":offer["actor"],"species":actor_species,"generation":0},
                     "encounterTarget":offer["victim"],"contactPurpose":offer["purpose"],
                     "contactRole":"target" if kind=="contact_result" else "source"}
                if contact_species: row["contactTargetSpecies"]=target_species
                if offer["purpose"] in ("capture","guard"):
                    from . import shared_capture_receipt as execution
                    row["nativeOutcome"]="not_admitted" if outcome=="miss" else "unconfirmed"
                    if offer["version"]==7 and result is not None:
                        row["nativeOutcome"]=result["nativeOutcome"]
                        if "defenseResult" in result:
                            row["defenseResult"]=result["defenseResult"]
                        if "counterReceipt" in event:
                            row["counterResult"]=event["counterReceipt"]["body"]
                        elif kind=="contact_ack":
                            legacy=execution.legacy_counter_body(event,auth)
                            if legacy is not None: row["counterResult"]=legacy
                    elif result is not None and outcome=="hit":
                        proof=None
                        if kind=="contact_result":
                            proof=execution.evidence(store,event["attempt"],event["result"],historic)
                        elif kind=="contact_ack":
                            signed=execution.load_receipt(store.root,event,historic)
                            if signed is not None: proof=signed["body"]["evidence"]
                        if proof is not None:
                            row["nativeOutcome"]=proof["outcome"]
                    # No uncommitted mass or certificate is reported as a kill.
                add(row)
                continue
            if kind in resource.KINDS:
                b,_,historic=resource.verify(event)
                resource.bind_owner(event,b,historic,auth)
                if any(pins.get(peer)!=pub for peer,pub in historic.items()): continue
                peer=b["target"] if b["source"]==owner else b["source"]
                row={"id":event_id,"request":b["id"],"kind":kind,"peer":peer,"issuedAt":b["issuedAt"],
                     "resource":{"kind":b["kind"],"mass":b["mass"]}}
                if native_capture:
                    from .shared_capture_meal import bind_offer
                    tag=bind_offer(b)
                    if tag is not None and tag["version"]==2:
                        row["resource"]["captureShare"]={"planRequest":tag["planRequest"],"shareId":tag["shareId"],
                            "actionId":tag["request"],"actor":tag["actor"],"victim":tag["victim"]}
                add(row)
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
        if encounters:
            from . import background_events as outbox
            columns={row[1] for row in store.db.execute("PRAGMA table_info(background_event_outbox)")}
            if "shared_encounter" in columns:
                sid=store.load()["snapshotId"]
                for event_index,key,event_sid,kind,actor,raw,stamp in store.db.execute(
                        "SELECT id,event_key,snapshot_id,kind,creature,shared_encounter,recorded_at FROM background_event_outbox WHERE shared_encounter IS NOT NULL AND snapshot_id<=? ORDER BY id DESC",(sid,)):
                    lifecycle=kind in ("creature.life.brood","creature.life.brood_loss","creature.life.birth")
                    if lifecycle and not breeding: continue
                    purpose={"creature.eco.defense":"defense","creature.social.school":"school","creature.territory.clash":"territory"}.get(kind)
                    if purpose is not None and not interactions: continue
                    evidence=outbox.decode_encounter(raw,kind,actor)
                    if lifecycle and kind!="creature.life.brood":
                        # Retained conception must precede this terminal observation.
                        # Do not infer a birth from courtship or uncorrelated lineage.
                        conception=outbox.canonical({**evidence,"outcome":"conception"})
                        prior=store.db.execute("SELECT snapshot_id FROM background_event_outbox WHERE kind='creature.life.brood' AND creature=? AND shared_encounter=? AND id<? AND snapshot_id<=? ORDER BY id DESC LIMIT 1",
                            (evidence["target"],conception,event_index,event_sid)).fetchone()
                        if prior is None: continue
                        event_sid=prior[0]
                    arrival=encounter_import(store.db,evidence["request"])
                    if arrival is None: continue
                    capsule=arrival["capsule"];offer=capsule["body"]["offer"]["body"]
                    peer=offer["source"]
                    if peer not in peer_pins: continue
                    pair={owner:pins[owner],peer:pins[peer]}
                    body,offer=cap.read_capsule(capsule,pair)
                    verify_receipt(arrival["receipt"],capsule,offer,pair)
                    target=offer.get("pursuitTarget") if kind in ("creature.eco.capture","creature.eco.shared_capture") else offer.get("breedingTarget")
                    if kind in ("creature.eco.capture","creature.eco.shared_capture") and offer.get("interaction",{}).get("kind")=="pursuit":
                        target=offer["interaction"]["target"]
                    if purpose is not None:
                        if offer.get("interaction",{}).get("kind")!=purpose: continue
                        target=offer["interaction"]["target"]
                    if (offer["target"],offer["targetScope"],offer["subject"],target)!=(owner,auth["scope"],evidence["actor"],evidence["target"]):
                        continue
                    # Arrival history is persisted in the same transaction as
                    # the import. Require the outcome to follow an arrival,
                    # not an earlier event carried in the incoming snapshot.
                    if not encounter_after_arrival(store.db,evidence["actor"],event_sid,arrival): continue
                    stamp=outbox.valid_recorded_at(stamp)
                    if stamp is None: continue
                    result={"id":cap.hash_value({"domain":"shared-encounter-v1","eventKey":key,"request":offer["id"]}),
                         "request":offer["id"],"kind":"resident_"+evidence["outcome"],"peer":peer,"issuedAt":stamp,
                         "resident":{"subject":offer["subject"],"species":body["creature"]["spec"]["id"],
                                     "generation":cap.generation(offer)}}
                    if purpose is not None:
                        result["encounterTarget"]=evidence["target"]
                    if lifecycle:
                        result["mother"]=evidence["target"]
                        if kind=="creature.life.birth": result["offspring"]=actor
                    add(result)
        if v2.ota_anchor(root,store.db)!=opening:
            raise ValueError("shared activity receipt evidence changed")
        return {"events":rows[:PAGE],"next":{k:rows[PAGE-1][k] for k in ("id","issuedAt")} if len(rows)>PAGE else None}
    finally: store.close()


def command(master,cmd,scope,owner,env=os.environ):
    base={"op","worldId","worldEpoch"}
    if (not isinstance(owner,str) or not owner or not isinstance(cmd,dict) or set(cmd)-base-{"before","includeBreeding","includeInteractions","includeContacts","includeContactSpecies","includeNativeCapture"} or not base<=set(cmd)
            or cmd["op"] not in (OP,"shared_encounter_history_v1") or any(type(cmd.get(k)) is not type(v) or cmd[k]!=v for k,v in scope.items())):
        raise ValueError("shared activity owner request")
    if "includeBreeding" in cmd and (cmd["op"]!="shared_encounter_history_v1" or cmd["includeBreeding"] is not True):
        raise ValueError("shared breeding history opt-in")
    if "includeInteractions" in cmd and (cmd["op"]!="shared_encounter_history_v1" or cmd["includeInteractions"] is not True):
        raise ValueError("shared interaction history opt-in")
    if "includeContacts" in cmd and (cmd["op"]!="shared_encounter_history_v1" or cmd["includeContacts"] is not True):
        raise ValueError("shared contact history opt-in")
    if "includeContactSpecies" in cmd and (cmd.get("includeContacts") is not True or cmd["includeContactSpecies"] is not True):
        raise ValueError("shared contact species opt-in")
    if "includeNativeCapture" in cmd and (cmd.get("includeContacts") is not True or cmd.get("includeContactSpecies") is not True or cmd["includeNativeCapture"] is not True):
        raise ValueError("native capture history opt-in")
    before=cursor(cmd["before"]) if "before" in cmd else None
    result={"version":1,**scope,"ecologyWrites":False}
    from .shared_owner_lifecycle import configured
    try:
        if not configured(env): raise ValueError("shared activity unavailable")
        worlds=Worlds(master)
        if worlds.transitioning() or worlds.context()!=scope: raise ValueError("shared activity activation")
        root=worlds.world_root(scope["worldId"])
        opening=control.read(master);trusted=leave._trusted_pins(root,env)
        value=page(root,scope,trusted[0],before,encounters=cmd["op"]=="shared_encounter_history_v1",breeding=cmd.get("includeBreeding") is True,interactions=cmd.get("includeInteractions") is True,contacts=cmd.get("includeContacts") is True,contact_species=cmd.get("includeContactSpecies") is True,native_capture=cmd.get("includeNativeCapture") is True)
        if worlds.transitioning() or worlds.context()!=scope or control.read(master)!=opening or leave._trusted_pins(root,env)!=trusted:
            raise ValueError("shared activity authority changed")
        return {**result,"available":True,**value}
    except (OSError,ValueError,TypeError,KeyError,AttributeError,sqlite3.Error,RecursionError):
        return {**result,"available":False}
