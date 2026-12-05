"""Read-only native execution evidence and immutable observer receipts.

A contact_result hit is admission only. This protocol returns evidence
only after an actual target-owned native event is committed. No result
grants feeding, resurrection, migration or any other ecological write.
"""
import json
from . import shared_v2_capsule as cap, shared_contract as wire
from . import shared_settlement as settlement, shared_contact as contact
from . import shared_v2_store as v2, shared_resource_archive as archive

DOMAIN="native-capture-execution-v1"


def death_evidence(db,data,uid,expected,snapshot_id):
    """The same retained native death evidence gates receipts and organic debit."""
    from .world_store import archived_lineage
    row=data["life"]["lineage"].get(uid)
    if row is None: row=archived_lineage(db,uid,data,snapshot_id)
    if row and row.get("sharedCaptureOrigin")==expected and row.get("death_at") is not None and row.get("death_cause")=="predation":
        return {"outcome":"killed","key":cap.hash_value({"domain":DOMAIN,"origin":expected,"deathAt":row["death_at"]})}
    return None

def settlement_evidence(db,data,uid,expected,snapshot_id):
    """Detailed immutable receipt available even after the event ring prunes."""
    from .world_store import archived_lineage
    from .shared_capture_meal import validate_settlement
    if death_evidence(db,data,uid,expected,snapshot_id) is None: return None
    row=data["life"]["lineage"].get(uid)
    if row is None: row=archived_lineage(db,uid,data,snapshot_id)
    value=row.get("sharedCaptureSettlement")
    if value is None: return None
    value=validate_settlement(value)
    if value.get("version")==2:
        if any(t["planRequest"]!=expected["request"] or t["victim"]!=uid for t in value["meals"]):
            raise ValueError("aggregate settlement death binding")
        return value
    tag=value["meal"]
    if (tag["request"],tag["actor"],tag["victim"])!=(expected["request"],expected["actor"],uid):
        raise ValueError("capture settlement death binding")
    return value


def evidence(store,attempt,result,pins):
    from . import background_events as outbox
    d,b=contact.read_attempt(attempt,pins);r=contact.read_result(result,attempt,pins)
    if b["purpose"]!="capture" or r["outcome"]!="hit": return None
    auth=v2.guard(store.root,store.db)
    if (auth["owner"],auth["scope"])!=(b["target"],b["targetScope"]):
        raise ValueError("native execution target authority")
    prior=contact.existing(store.db,"contact_result",b["id"])
    if prior is None or prior["attempt"]!=attempt or prior["result"]!=result:
        raise ValueError("native execution exact admission")
    contact.verify(prior,auth)
    snap=store.load();data=snap["data"];uid=b["victim"]
    expected={"request":b["id"],"actor":b["actor"],"target":uid}
    # Death attribution is retained in lineage, even if the outbox trims.
    death=death_evidence(store.db,data,uid,expected,snap["snapshotId"])
    if death is not None: return death
    columns={x[1] for x in store.db.execute("PRAGMA table_info(background_event_outbox)")}
    if "shared_encounter" not in columns: return None
    raw=outbox.canonical({"version":1,**expected,"outcome":"injured"})
    hits=store.db.execute("SELECT event_key,shared_encounter FROM background_event_outbox WHERE kind='creature.eco.shared_injury' AND creature=? AND shared_encounter=? AND snapshot_id<=? AND recorded_at>=? LIMIT 2",(uid,raw,snap["snapshotId"],r["at"])).fetchall()
    if len(hits)>1: raise ValueError("duplicate native capture execution")
    if not hits: return None
    key,payload=hits[0]
    if not wire.hex64(key) or outbox.decode_encounter(payload,"creature.eco.shared_injury",uid)!={"version":1,**expected,"outcome":"injured"}:
        raise ValueError("native execution event binding")
    return {"outcome":"injured","key":key}

def issue(store,key,attempt,result,pins):
    proof=evidence(store,attempt,result,pins)
    if proof is None: return None
    return cap.signed(DOMAIN,{"version":1,"attemptDigest":cap.hash_value(attempt),
        "admissionDigest":cap.hash_value(result),"evidence":proof},key)

def verify(proof,attempt,result,pins):
    _,b=contact.read_attempt(attempt,pins);r=contact.read_result(result,attempt,pins)
    body=cap.verify(DOMAIN,proof,b["target"],pins)
    if (b["purpose"]!="capture" or r["outcome"]!="hit" or set(body)!={"version","attemptDigest","admissionDigest","evidence"}
            or type(body["version"]) is not int or body["version"]!=1 or body["attemptDigest"]!=cap.hash_value(attempt)
            or body["admissionDigest"]!=cap.hash_value(result)):
        raise ValueError("native execution receipt admission")
    e=body["evidence"]
    if not isinstance(e,dict) or set(e)!={"outcome","key"} or e["outcome"] not in ("injured","killed") or not wire.hex64(e["key"]):
        raise ValueError("native execution receipt evidence")
    return body

def filename(request):
    if not wire.hex64(request): raise ValueError("native execution request identity")
    return "v2-native-capture-"+request+".json"

def load_receipt(root,event,pins):
    _,b,_,_=contact.verify(event)
    if event["kind"]!="contact_ack" or b["purpose"]!="capture": raise ValueError("native execution source role")
    try: proof=settlement.private_read(v2.directory(root)/filename(b["id"]))
    except FileNotFoundError: return None
    verify(proof,event["attempt"],event["result"],pins)
    return proof

def retain(root,event,proof,pins):
    _,b,_,_=contact.verify(event)
    if event["kind"]!="contact_ack" or b["purpose"]!="capture": raise ValueError("native execution source role")
    verify(proof,event["attempt"],event["result"],pins)
    return settlement.put_once(v2.directory(root),filename(b["id"]),proof)

def pending_page(store,remote,pins,cursor="",limit=32):
    # Bounded cursor across active and compressed admission acknowledgments.
    # Never rewrite the journal or invent a failure when evidence is absent.
    query="SELECT id,payload,digest,0 AS cold FROM "+v2.TABLE+" WHERE kind='contact_ack' AND id>?"
    args=[cursor]
    if archive.present(store.db,archive.CONTACT_TABLE):
        query+=" UNION ALL SELECT id,payload,digest,1 AS cold FROM "+archive.CONTACT_TABLE+" WHERE kind='contact_ack' AND id>?"
        args.append(cursor)
    rows=store.db.execute(query+" ORDER BY id LIMIT ?",(*args,limit)).fetchall()
    for id,payload,digest,cold in rows:
        raw=archive.unpack(payload) if cold else payload
        if v2.sha(raw)!=digest: raise ValueError("native execution admission digest")
        event=json.loads(raw)
        _,b,r,_=contact.verify(event)
        if b["version"]!=7 and b["purpose"]=="capture" and b["target"]==remote and r["outcome"]=="hit":
            if load_receipt(store.root,event,pins) is None: return event,id
    return None,rows[-1][0] if len(rows)==limit else ""


COOPERATIVE_TERMINAL_DOMAIN="cooperative-capture-terminal-v1"


def aggregate_id(offer):
    return cap.hash_value({"domain":"cooperative-actions-journal-v1",
        "request":offer["certificate"]["plan"]["request"]})


def verify_cooperative_terminal(proof,attempt,pins):
    d,b=contact.read_attempt(attempt,pins)
    if b["version"]!=7 or not isinstance(proof,dict):
        raise ValueError("cooperative aggregate terminal receipt")
    body=cap.verify(COOPERATIVE_TERMINAL_DOMAIN,proof,b["target"],pins)
    fields={"version","attemptDigest","aggregate","at","outcome","nativeOutcome","evidenceKey","snapshotId"}
    if (not isinstance(body,dict) or set(body)!=fields or type(body["version"]) is not int
            or body["version"]!=1 or body["attemptDigest"]!=cap.hash_value(attempt)
            or body["aggregate"]!=aggregate_id(b) or not contact.numeric(body["at"],d["at"],253402300799)
            or type(body["snapshotId"]) is not int or not 1<=body["snapshotId"]<=2147483646
            or not wire.hex64(body["evidenceKey"])):
        raise ValueError("cooperative aggregate terminal binding")
    if body["outcome"]=="hit":
        if body["nativeOutcome"] not in ("injured","killed"):
            raise ValueError("cooperative aggregate terminal execution evidence")
    elif body["outcome"]=="miss":
        if body["nativeOutcome"]!="not_admitted" or body["at"]<contact.cooperative_action_deadline(d,b):
            raise ValueError("cooperative aggregate terminal premature nonadmission")
    else: raise ValueError("cooperative aggregate terminal outcome")
    return body


def issue_cooperative_terminal(store,key,attempt,pins,now):
    """Read only the fenced, committed target state; never execute an action.

    No admission after its actual deadline is possible. For admitted plans,
    absence of an event is not proof of a miss (the outbox may have pruned
    an injury). Return None in that case rather than inventing a terminal.
    """
    from . import shared_group_decision as decision, background_events as outbox
    d,b=contact.read_attempt(attempt,pins)
    if b["version"]!=7: raise ValueError("cooperative aggregate terminal request")
    auth=v2.guard(store.root,store.db)
    if (auth["owner"],auth["scope"])!=(b["target"],b["targetScope"]):
        raise ValueError("cooperative terminal target authority")
    snap=store.load()
    if snap["recovered"] or snap["snapshotId"]!=snap["headSnapshotId"]:
        raise ValueError("cooperative terminal recovered head")
    data=snap["data"];sid=snap["snapshotId"];ident=aggregate_id(b)
    value=v2.existing(store.db,ident,decision.COOPERATIVE_ACTIONS_KIND)
    evidence=None
    if value is None or value["actions"].get(b["actor"])!=attempt:
        if now<contact.cooperative_action_deadline(d,b): return None
        if value is not None: decision.verify_actions_event(value,auth)
        evidence={"outcome":"not_admitted","key":cap.hash_value({"domain":"cooperative-nonadmission-v1",
            "aggregate":ident,"attempt":cap.hash_value(attempt)})}
    else:
        plan=decision.verify_actions_event(value,auth)
        if value["certificate"]!=b["certificate"] or any(value["pins"].get(o)!=p.hex() for o,p in pins.items()):
            raise ValueError("cooperative terminal trust binding")
        remote=value["remote"];lead=next((r for r in remote if r["role"]=="lead"),remote[0])
        uid=plan["target"]["subject"]
        expected={"request":plan["request"],"actor":lead["subject"],"target":uid}
        terminal=settlement_evidence(store.db,data,uid,expected,sid)
        if terminal is not None:
            if (terminal.get("version")!=2 or terminal["aggregate"]!=ident
                    or not any(t["request"]==b["id"] and t["actor"]==b["actor"] for t in terminal["meals"])):
                raise ValueError("cooperative terminal settlement binding")
            evidence={"outcome":"killed","key":cap.hash_value(terminal)}
        else:
            columns={x[1] for x in store.db.execute("PRAGMA table_info(background_event_outbox)")}
            if "shared_encounter" in columns:
                raw=outbox.canonical({"version":1,**expected,"outcome":"injured"})
                rows=store.db.execute("SELECT event_key,shared_encounter FROM background_event_outbox WHERE kind='creature.eco.shared_injury' AND creature=? AND shared_encounter=? AND snapshot_id<=? AND recorded_at>=? LIMIT 2",
                    (uid,raw,sid,max(p["body"]["at"] for p in value["actions"].values()))).fetchall()
                if len(rows)>1: raise ValueError("cooperative duplicate native injury")
                if rows:
                    key_id,payload=rows[0]
                    if not wire.hex64(key_id) or outbox.decode_encounter(payload,"creature.eco.shared_injury",uid)!={"version":1,**expected,"outcome":"injured"}:
                        raise ValueError("cooperative terminal injury binding")
                    evidence={"outcome":"injured","key":key_id}
    if evidence is None: return None
    body={"version":1,"attemptDigest":cap.hash_value(attempt),"aggregate":ident,"at":now,
        "outcome":"miss" if evidence["outcome"]=="not_admitted" else "hit",
        "nativeOutcome":evidence["outcome"],"evidenceKey":evidence["key"],"snapshotId":sid}
    proof=cap.signed(COOPERATIVE_TERMINAL_DOMAIN,body,key)
    verify_cooperative_terminal(proof,attempt,pins)
    return proof


def cooperative_pending_page(store,remote,pins,cursor="",limit=32):
    """Resume unacknowledged paid actions across active and cold V2 rows."""
    query="SELECT id,payload,digest,0 AS cold FROM "+v2.TABLE+" WHERE kind='contact_attempt' AND id>?"
    args=[cursor]
    if archive.present(store.db,archive.CONTACT_TABLE):
        query+=" UNION ALL SELECT id,payload,digest,1 AS cold FROM "+archive.CONTACT_TABLE+" WHERE kind='contact_attempt' AND id>?"
        args.append(cursor)
    rows=store.db.execute(query+" ORDER BY id LIMIT ?",(*args,limit)).fetchall()
    for ident,payload,digest,cold in rows:
        raw=archive.unpack(payload) if cold else payload
        if v2.sha(raw)!=digest: raise ValueError("cooperative recovery action digest")
        event=json.loads(raw)
        _,b,_,historical=contact.verify(event)
        if b["version"]==7 and b["target"]==remote and historical==pins and contact.existing(store.db,"contact_ack",b["id"]) is None:
            return event,ident
    return None,rows[-1][0] if len(rows)==limit else ""
