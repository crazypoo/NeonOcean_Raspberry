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


def verify_defense_result(value,plan):
    """Permanent target-authoritative protective result, not a command."""
    from . import shared_group_decision as decision
    roster=decision.defensive_members(plan)
    if (not roster or not isinstance(value,dict) or set(value)!={"protected","threat","contributions","counterState","counter"}
            or value["protected"]!=plan["defense"]["protected"] or value["threat"]!=plan["defense"]["threat"]):
        raise ValueError("cooperative defense receipt identity")
    rows=value["contributions"]
    if not isinstance(rows,list) or len(rows)!=len(roster): raise ValueError("cooperative defense receipt roster")
    expected={r["subject"]:r for r in roster};seen=set();units=0
    for r in rows:
        if (not isinstance(r,dict) or set(r)!={"subject","units"} or r["subject"] not in expected
                or r["subject"] in seen or not contact.numeric(r["units"],0,22400000) or int(r["units"])!=r["units"]):
            raise ValueError("cooperative defense receipt contribution")
        seen.add(r["subject"]);units+=int(r["units"])
    if units>22400000: raise ValueError("cooperative defense receipt total")
    threat=next(m for m in plan["members"] if m["subject"]==value["threat"])
    intercept=any(r["role"]=="intercept" for r in roster)
    state=("applied" if threat["owner"]==plan["target"]["owner"] else "remote_unexecuted") if intercept else "not_requested"
    if value["counterState"]!=state: raise ValueError("cooperative defense counter state")
    counter=value["counter"]
    if state=="applied":
        if (not isinstance(counter,dict) or set(counter)!={"subject","before","after"}
                or counter["subject"]!=threat["subject"] or not contact.numeric(counter["before"],0,100)
                or not contact.numeric(counter["after"],0,counter["before"])):
            raise ValueError("cooperative defense counter receipt")
        expected_after=max(min(counter["before"],45.),counter["before"]-min(4.,units/2000000.))
        if abs(expected_after-counter["after"])>1e-6: raise ValueError("cooperative defense counter damage")
    elif counter is not None: raise ValueError("cooperative remote counter is not an applied receipt")
    return value


def verify_cooperative_terminal(proof,attempt,pins):
    d,b=contact.read_attempt(attempt,pins)
    if b["version"]!=7 or not isinstance(proof,dict):
        raise ValueError("cooperative aggregate terminal receipt")
    body=cap.verify(COOPERATIVE_TERMINAL_DOMAIN,proof,b["target"],pins)
    fields={"version","attemptDigest","aggregate","at","outcome","nativeOutcome","evidenceKey","snapshotId"}
    plan=b["certificate"]["plan"]
    if plan.get("version")==2 and isinstance(body,dict) and body.get("outcome")=="hit":
        fields.add("defenseResult")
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
        if (body["nativeOutcome"] not in ("not_admitted","not_executed")
                or body["nativeOutcome"]=="not_admitted" and body["at"]<contact.cooperative_action_deadline(d,b)):
            raise ValueError("cooperative aggregate terminal premature nonadmission")
    else: raise ValueError("cooperative aggregate terminal outcome")
    if "defenseResult" in body: verify_defense_result(body["defenseResult"],plan)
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
        retained=v2.existing(store.db,terminal_id(ident),TERMINAL_KIND)
        if retained is not None:
            verify_retained_terminal(store.db,retained,auth)
            if retained["snapshotId"]>sid: raise ValueError("cooperative terminal future snapshot")
            body={"version":1,"attemptDigest":cap.hash_value(attempt),"aggregate":ident,
                "at":retained["at"],"outcome":"miss" if retained["outcome"]=="not_executed" else "hit",
                "nativeOutcome":retained["outcome"],"evidenceKey":retained["eventDigest"],"snapshotId":retained["snapshotId"]}
            if "defenseResult" in retained: body["defenseResult"]=retained["defenseResult"]
            proof=cap.signed(COOPERATIVE_TERMINAL_DOMAIN,body,key)
            verify_cooperative_terminal(proof,attempt,pins)
            return proof
        if plan.get("version")==2: return None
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


# Internal target-owned journal record. Created only by the same fenced
# WorldStore save that consumes the admitted intent; never by a wire frame.
TERMINAL_KIND="cooperative_execution"


def terminal_id(aggregate):
    return cap.hash_value({"domain":"cooperative-execution-journal-v1","aggregate":aggregate})


def verify_retained_terminal(db,value,auth=None,pins=None):
    from . import shared_group_decision as decision
    fields={"id","kind","subject","aggregate","planDigest","snapshotId","at","outcome","eventDigest"}
    if isinstance(value,dict) and "defenseResult" in value: fields.add("defenseResult")
    if (not isinstance(value,dict) or set(value)!=fields or value["kind"]!=TERMINAL_KIND
            or not wire.hex64(value["aggregate"]) or not wire.hex64(value["planDigest"])
            or not wire.hex64(value["eventDigest"]) or value["id"]!=terminal_id(value["aggregate"])
            or value["subject"]!="cooperative:"+value["id"]
            or type(value["snapshotId"]) is not int or not 1<=value["snapshotId"]<=2147483646
            or not contact.numeric(value["at"],0,253402300799)
            or value["outcome"] not in ("injured","killed","not_executed")):
        raise ValueError("cooperative retained terminal shape")
    action=v2.existing(db,value["aggregate"],decision.COOPERATIVE_ACTIONS_KIND)
    if action is None: raise ValueError("cooperative retained terminal without admission")
    plan=decision.verify_actions_event(action,auth,pins) if auth is not None or pins is not None else action["plan"]
    if cap.hash_value(plan)!=value["planDigest"] or value["at"]<max(p["body"]["at"] for p in action["actions"].values()):
        raise ValueError("cooperative retained terminal plan binding")
    if (plan.get("version")==2 and value["outcome"]!="not_executed")!=("defenseResult" in value):
        raise ValueError("cooperative retained defense result missing or unexpected")
    if "defenseResult" in value: verify_defense_result(value["defenseResult"],plan)
    return plan


def terminal_candidates(db,current,after,event,now):
    """Derive permanent proof from validated native events, not absence.

    A committed aggregate intent cannot disappear without a terminal event.
    A pruned ring or an interrupted strike therefore fails closed rather
    than inventing an outcome. Legacy admitted intents are unaffected.
    """
    from . import shared_capture_intent as capture, shared_group_decision as decision
    from .shared_resource_journal import enrollment
    old=capture.intents(current);new=capture.intents(after)
    consumed={uid:i for uid,i in old.items() if "aggregate" in i and uid not in new}
    if not consumed: return []
    if event is not None: raise ValueError("cooperative intent cannot be consumed by a wire frame")
    prior=capture.native_events(current)
    events=[e for e in capture.native_events(after) if e not in prior]
    result=[]
    for uid,intent in sorted(consumed.items()):
        aggregate=intent["aggregate"]
        action=v2.existing(db,aggregate,decision.COOPERATIVE_ACTIONS_KIND)
        if action is None: raise ValueError("cooperative execution without aggregate admission")
        plan=decision.verify_actions_event(action,enrollment(db))
        matches=[e for e in events if e.get("uuid")==uid and e.get("sharedAggregate")==aggregate]
        if len(matches)!=1: raise ValueError("cooperative consumed intent requires exactly one terminal event")
        e=matches[0];outcome=e["sharedOutcome"]
        if outcome not in ("injured","killed","not_executed"): raise ValueError("cooperative terminal outcome")
        if v2.existing(db,terminal_id(aggregate),TERMINAL_KIND) is not None:
            raise ValueError("cooperative execution already terminal")
        ident=terminal_id(aggregate)
        terminal={"id":ident,"kind":TERMINAL_KIND,"subject":"cooperative:"+ident,
            "aggregate":aggregate,"planDigest":cap.hash_value(plan),"at":now,
            "outcome":outcome,"eventDigest":cap.hash_value(e)}
        if plan.get("version")==2 and outcome!="not_executed":
            threat=next(m for m in plan["members"] if m["subject"]==plan["defense"]["threat"])
            intercept=any(m["role"]=="intercept" for m in plan["defense"]["members"])
            state=("applied" if threat["owner"]==plan["target"]["owner"] else "remote_unexecuted") if intercept else "not_requested"
            terminal["defenseResult"]=verify_defense_result({"protected":uid,"threat":threat["subject"],
                "contributions":e["sharedStrike"]["defenses"],"counterState":state,"counter":e.get("sharedCounter")},plan)
        result.append(terminal)
    return result


COUNTER_DOMAIN="cooperative-counter-execution-v1"
COUNTER_TTL=120.


def counter_authority(attempt,terminal,pins):
    d,b=contact.read_attempt(attempt,pins)
    if b["version"]!=7 or b["purpose"]!="capture": return None
    result=verify_cooperative_terminal(terminal,attempt,pins)
    defense=result.get("defenseResult")
    if not defense or defense["counterState"]!="remote_unexecuted" or defense["threat"]!=b["actor"]:
        return None
    plan=b["certificate"]["plan"]
    threat=next(m for m in plan["members"] if m["subject"]==b["actor"])
    if (threat["owner"],threat["scope"])!=(b["source"],b["sourceScope"]):
        raise ValueError("cooperative counter owner")
    return {"aggregate":result["aggregate"],"subject":b["actor"],"owner":b["source"],
        "scope":b["sourceScope"],"authorization":cap.hash_value(terminal),
        "units":sum(int(r["units"]) for r in defense["contributions"]),
        "issuedAt":result["at"],"expiresAt":result["at"]+COUNTER_TTL}


def counter_candidate(current,authority,now,*,same_residency=True):
    from copy import deepcopy
    if not contact.numeric(now,authority["issuedAt"],253402300799):
        raise ValueError("cooperative counter clock")
    body={**authority,"at":now,"status":"unavailable","before":None,"after":None}
    if now>=authority["expiresAt"]:
        return current,{**body,"status":"expired"}
    row=next((r for r in current["world"]["creatures"] if r["uuid"]==authority["subject"]),None)
    if (not same_residency or row is None or row["spec"]["id"]!="orca" or not contact.compatible(current,"capture")
            or not contact.numeric(row.get("health"),.001,100)
            or row.get("protected") or row.get("favorite") or row.get("companion_name")
            or row.get("brooding") or row.get("partner_uuid")):
        return current,body
    before=float(row["health"])
    closing=max(min(before,45.),before-min(4.,authority["units"]/2000000.))
    after=deepcopy(current);after.pop("commitJournal",None)
    target=next(r for r in after["world"]["creatures"] if r["uuid"]==authority["subject"])
    target["health"]=closing
    after["world"].get("lifeSummaries",{}).pop(target["uuid"],None)
    return after,{**body,"status":"applied","before":before,"after":closing}


def counter_same_residency(db,attempt,authority):
    """Do not strike a new visit of the same UUID after an owner transfer.

    Movement bindings are retained independently of the hot snapshot ring.
    The signed action's opening head precedes the counter authorization.
    """
    table=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='shared_v2_movement_binding'").fetchone()
    if table is None: return True
    head=attempt["body"]["transition"]["head"]
    return db.execute("SELECT 1 FROM shared_v2_movement_binding WHERE subject=? AND snapshot_id>? LIMIT 1",
        (authority["subject"],head)).fetchone() is None


def legacy_counter_body(ack,auth=None):
    # A retained ACK with no execution receipt cannot prove whether a
    # historical binary applied a counter. Never mutate ecology or invent
    # before/after health. This deterministic read projection is backed by
    # the existing immutable ACK; the coordinator retains the signed result.
    _,b,_,pins=contact.verify(ack,auth)
    if ack["kind"]!="contact_ack" or "counterReceipt" in ack or b["version"]!=7:
        return None
    authority=counter_authority(ack["attempt"],ack["result"],pins)
    if authority is None: return None
    return {**authority,"at":authority["issuedAt"],"status":"legacy_unconfirmed","before":None,"after":None}


def recover_counter_ack(ack,key,auth):
    if "counterReceipt" in ack: return ack
    body=legacy_counter_body(ack,auth)
    if body is None: return None
    result={**ack,"counterReceipt":cap.signed(COUNTER_DOMAIN,body,key)}
    contact.verify(result,auth)
    return result


def verify_counter_receipt(proof,attempt,terminal,pins):
    authority=counter_authority(attempt,terminal,pins)
    if authority is None: raise ValueError("counter not authorized")
    body=cap.verify(COUNTER_DOMAIN,proof,authority["owner"],pins)
    if (not isinstance(body,dict) or set(body)!=set(authority)|{"at","status","before","after"}
            or any(body[k]!=v for k,v in authority.items())
            or not contact.numeric(body["at"],authority["issuedAt"],253402300799)):
        raise ValueError("counter exact authority binding")
    status=body["status"]
    if status=="applied":
        if (body["at"]>=authority["expiresAt"] or not contact.numeric(body["before"],.001,100)
                or not contact.numeric(body["after"],0,body["before"])
                or abs(body["after"]-max(min(body["before"],45.),body["before"]-min(4.,authority["units"]/2000000.)))>1e-9):
            raise ValueError("counter native damage binding")
    elif status in ("expired","unavailable"):
        if body["before"] is not None or body["after"] is not None or (status=="expired")!=(body["at"]>=authority["expiresAt"]):
            raise ValueError("counter terminal state")
    elif status=="legacy_unconfirmed":
        if body["at"]!=authority["issuedAt"] or body["before"] is not None or body["after"] is not None:
            raise ValueError("counter historical uncertainty binding")
    else: raise ValueError("counter unknown result")
    return body


COUNTER_CONFIRMATION_KIND="cooperative_counter_confirmation"


def counter_confirmation_id(aggregate):
    return cap.hash_value({"domain":"cooperative-counter-confirmation-v1","aggregate":aggregate})


def counter_confirmation_event(ack):
    _,b,_,pins=contact.verify(ack)
    if ack["kind"]!="contact_ack" or "counterReceipt" not in ack:
        raise ValueError("counter requires committed source acknowledgement")
    body=verify_counter_receipt(ack["counterReceipt"],ack["attempt"],ack["result"],pins)
    ident=counter_confirmation_id(body["aggregate"])
    return {"id":ident,"kind":COUNTER_CONFIRMATION_KIND,"subject":"cooperative:"+ident,"ack":ack}


def verify_counter_confirmation(db,value,auth=None,pins=None):
    from . import shared_group_decision as decision
    if not isinstance(value,dict) or set(value)!={"id","kind","subject","ack"} or counter_confirmation_event(value["ack"])!=value:
        raise ValueError("counter confirmation identity")
    ack=value["ack"];_,b,r,historical=contact.verify(ack)
    if auth is not None and (auth["owner"],auth["scope"],auth["public"])!=(b["target"],b["targetScope"],historical[b["target"]].hex()):
        raise ValueError("counter confirmation target authority")
    if pins is not None and any(pins.get(o)!=p for o,p in historical.items()):
        raise ValueError("counter confirmation pins")
    terminal=v2.existing(db,terminal_id(r["aggregate"]),TERMINAL_KIND)
    action=v2.existing(db,r["aggregate"],decision.COOPERATIVE_ACTIONS_KIND)
    if terminal is None or action is None or action["actions"].get(b["actor"])!=ack["attempt"]:
        raise ValueError("counter confirmation exact committed action")
    plan=verify_retained_terminal(db,terminal,auth)
    if (terminal["outcome"]!=r["nativeOutcome"] or terminal["eventDigest"]!=r["evidenceKey"]
            or terminal["snapshotId"]!=r["snapshotId"] or terminal["at"]!=r["at"]
            or terminal.get("defenseResult")!=r.get("defenseResult")):
        raise ValueError("counter confirmation exact committed terminal")
    return plan


def pending_counter_confirmation(store,remote,cursor=""):
    """Target-side bounded round-robin over permanent native results."""
    rows=store.db.execute("SELECT id,payload,digest FROM "+v2.TABLE+
        " WHERE kind=? AND id>? ORDER BY id LIMIT 32",(TERMINAL_KIND,cursor)).fetchall()
    for ident,raw,digest in rows:
        if v2.sha(raw)!=digest: raise ValueError("counter recovery terminal digest")
        terminal=json.loads(raw)
        defense=terminal.get("defenseResult",{})
        if defense.get("counterState")!="remote_unexecuted" or v2.existing(store.db,counter_confirmation_id(terminal["aggregate"]),COUNTER_CONFIRMATION_KIND) is not None:
            continue
        from . import shared_group_decision as decision
        action=v2.existing(store.db,terminal["aggregate"],decision.COOPERATIVE_ACTIONS_KIND)
        if action is None: raise ValueError("counter recovery aggregate")
        attempt=action["actions"].get(defense["threat"])
        if attempt is None: raise ValueError("counter recovery threat action")
        if attempt["body"]["offer"]["body"]["source"]==remote:
            return attempt,ident
    return None,rows[-1][0] if len(rows)==32 else ""
