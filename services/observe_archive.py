"""OBSERVE read-only individual archive over an existing committed snapshot.

No new biological history, inferred causes, pictures, or second life owner.
The outbox is bounded and may have pruned prior events; absence is not proof
of absence. Only presentation-safe fixed event kinds and numeric times leave
the server; no free-form text, partner identity or raw payload.
"""
import math
import json
from .background_events import identity

KINDS=("creature.life.birth","creature.life.arrival","creature.life.milestone",
       "creature.life.courtship","creature.life.brood","creature.life.mutation",
       "creature.life.rest","creature.life.sex_change","creature.life.egg_handoff")
LIMIT=12
def number(x,lo=0,hi=1e15):
    return x if type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi else None

def project(db,data,snapshot_id,uid,record):
    life=data["life"]
    row=life["lineage"].get(uid)
    if row is None and record.get("species_id") is not None:
        row=record
    if not isinstance(row,dict): return None
    resident=next((c for c in data["world"]["creatures"] if c.get("uuid")==uid),None)
    if resident is not None and (row.get("death_at") is not None or row.get("removed_at") is not None):
        return None
    clock=number(life.get("clock"))
    if clock is None: return None
    dead=number(row.get("death_at"))
    removed=number(row.get("removed_at"))
    born=number(row.get("born_at"))
    if dead is not None and removed is not None: return None
    if any(t is not None and t>clock for t in (born,dead,removed)): return None
    state="living" if resident is not None else "deceased" if dead is not None else "migrated" if removed is not None and row.get("migration_to") else "removed" if removed is not None else "unknown"
    current=None
    if resident is not None:
        age=number(resident.get("age_seconds"))
        health=number(resident.get("health"),0,100)
        visual=data["world"].get("visuals",{}).get(uid,{})
        growth=number(visual.get("growth"),0,10) if isinstance(visual,dict) else None
        stage=resident.get("stage")
        if age is not None and health is not None and stage in ("juvenile","adult","elder","subadult"):
            current={"ageSeconds":age,"healthIndex":health,"stage":stage,"growthFactor":growth}
    # SQLite outbox is the existing durable bounded event owner. Pin the
    # snapshot and use ONLY the exact subject, including after death.
    present=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='background_event_outbox'").fetchone()
    if not present: return None
    slots=",".join("?" for _ in KINDS)
    where="snapshot_id<=? AND lower(creature)=? AND life_time>=0 AND life_time<=? AND kind IN ("+slots+")"
    params=(snapshot_id,uid.lower(),clock,*KINDS)
    total=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where,params).fetchone()[0]
    rows=db.execute("SELECT event_key,kind,creature,sequence,life_time FROM background_event_outbox WHERE "+where+" ORDER BY id DESC LIMIT ?",(*params,LIMIT)).fetchall()
    events=[]
    for key,kind,subject,sequence,at in rows:
        if identity(kind,subject,sequence,at) is None or number(at) is None or at>clock:
            continue
        events.append({"kind":kind,"sequence":sequence,"lifeTime":at})
    result={"version":1,"scope":"retained_committed_simulation","lifeClock":clock,
            "state":state,"bornAt":born,"deathAt":dead,"removedAt":removed,
            "ageAtDeath":number(row.get("age_at_death")),
            "arrivedFromWorld":bool(row.get("migration_from")),"departedToWorld":bool(row.get("migration_to")),
            "current":current,"events":events,"retainedTotal":total,"historyComplete":False}
    migration=migration_history(db,snapshot_id,uid,clock)
    if migration is not None:
        result["migrationHistory"]=migration
    shared=migration_history(db,snapshot_id,uid,clock,shared=True)
    if shared is not None:
        result["sharedMigrationHistory"]=shared
    from .observe_migration import read as read_route
    route=read_route(db,snapshot_id,uid)
    if route is not None: result["migrationRoute"]=route
    behavior=behavior_evidence(resident)
    if behavior is not None:
        result["behaviorEvidence"]=behavior
        decision=decision_evidence(data,uid,behavior["action"])
        if decision is not None: result["decisionEvidence"]=decision
    learning=learning_summary(data,uid)
    if learning is not None:
        result["learning"]=learning
    return result


def migration_history(db,sid,uid,clock,*,shared=False):
    # Only committed ownership transactions from this database; do not read
    # other worlds, raw coordinates, or reconstruct an unrecorded journey.
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='observe_migration_history'").fetchone():
        return None
    # Keep the legacy history independent: older clients reject shared_offline.
    filter_sql="reason=\'shared_offline\'" if shared else "reason!=\'shared_offline\'"
    rows=db.execute("SELECT snapshot_id,direction,recorded_at,life_clock,reason FROM observe_migration_history WHERE uid=? AND snapshot_id<=? AND "+filter_sql+" ORDER BY snapshot_id DESC LIMIT 12",(uid,sid)).fetchall()
    if shared and not rows: return None
    if shared and not db.execute("SELECT 1 FROM sqlite_master WHERE type=\'table\' AND name=\'shared_offline_apply_v1\'").fetchone(): return None
    items=[]
    for snapshot,direction,stamp,at,reason in rows:
        allowed=("shared_offline",) if shared else ("manual","seasonal")
        if type(snapshot) is not int or not 0<snapshot<2**53 or direction not in ("arrival","departure") or reason not in allowed or number(stamp,0,253402300799) is None:
            return None
        if at is not None and number(at,0,clock) is None:
            return None
        if items and snapshot>=items[-1]["snapshotId"]: return None
        if shared:
            # This is recorded disposable-world evidence, not proof of live
            # migration or settlement. Correlate with the committed apply row;
            # never export identity, signatures, raw snapshots or peer data.
            from .shared_transaction import intent, canonical, HEX128
            evidence=db.execute("SELECT id,intent,phase,receipt FROM shared_offline_apply_v1 WHERE applied_head=? LIMIT 2",(snapshot,)).fetchall()
            if len(evidence)!=1: return None
            eid,raw,phase,proof=evidence[0]
            try:
                body=intent(json.loads(raw))
                if canonical(body)!=raw or body["id"]!=eid or body["subject"]!=uid: return None
                if phase!=("exported" if direction=="departure" else "imported"): return None
                if not isinstance(proof,str) or not HEX128.fullmatch(proof): return None
            except (ValueError,TypeError): return None
        items.append({"snapshotId":snapshot,"direction":direction,"recordedAt":stamp,"lifeTime":at,"reason":reason})
    return {"scope":"disposable_shared_ownership_transfers" if shared else "committed_local_ownership_transfers",
            "complete":False,"items":items}

def behavior_evidence(resident):
    # Committed action and co-observed facts only. Do not infer motives
    # from current vitals or claim a historical decision was recorded.
    if not isinstance(resident,dict): return None
    action=resident.get("action")
    allowed=("cruise","anchored","escape","pursuit","surface","retreat","feed","courtship","territory","challenge","follow","guard","scavenge","rest","combat_retreat","combat_rest","defend","intervene","nursery")
    if action not in allowed: return None
    fields={k:number(resident.get(k),0,100) for k in ("energy","stress","satiety")}
    if any(v is None for v in fields.values()): return None
    return {"scope":"committed_action_context","action":action,"causal":False,**fields}

DECISION_REASONS={"anchored":("anchored",),"nearby_threat":("escape",),"eligible_prey":("pursuit",),"surface_route":("surface",),"air_due":("surface",),"territory_retreat":("retreat",),"compatible_food":("feed",),"active_pair":("courtship",),"territory_goal":("territory","challenge"),"parental_guard":("guard",),"combat_goal":("combat_retreat","combat_rest","defend","intervene"),"nursery_goal":("nursery",),"baseline_cruise":("cruise",),"nursing_follow":("follow",),"parent_follow":("follow",),"child_guidance":("follow",),"local_ecology_goal":("territory","challenge","retreat","scavenge","guard","follow"),"seasonal_steering":("cruise",),"ice_rest":("cruise",),"environment_refuge":("cruise",),"cognitive_goal":("cruise",),"local_micro_route":("cruise",)}

def decision_evidence(data,uid,action):
    world=data["world"]
    rows=world.get("observeDecisions",{})
    if not isinstance(rows,dict) or len(rows)>1000: return None
    receipt=rows.get(uid)
    if not isinstance(receipt,dict) or set(receipt)!={"action","reason","tick"}: return None
    tick=receipt["tick"]
    runtime=world.get("regionRuntime",{})
    if type(tick) is not int or not 0<=tick<2**53 or not isinstance(runtime,dict) or runtime.get("tick")!=tick+1: return None
    if not isinstance(receipt["reason"],str) or receipt["action"]!=action or action not in DECISION_REASONS.get(receipt["reason"],()): return None
    return {"scope":"selected_steering_branch","action":action,"reason":receipt["reason"],"tick":tick}

def learning_summary(data,uid):
    # The canonical cognition owner stores bounded, world-local memory.
    # Missing/evicted records are not evidence that learning never occurred.
    from . import cognition_contract as contract
    section=data.get("cognition")
    if section is None:
        return None
    try:
        contract.validate(section,data["world"],data["ecology"])
        rows=section["rows"].get(uid,{})
        summary={}
        for row in rows.values():
            kind=row["kind"]
            count=int(row["count"])
            summary[kind]=summary.get(kind,0)+count
        return {"scope":"retained_world_local_memory","complete":False,
                "items":[{"kind":k,"retainedCount":v} for k,v in sorted(summary.items())]}
    except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
        return None


def growth_sample(data,sid,stamp,uid):
    clock=number(data["life"].get("clock"))
    saved=number(stamp,0,253402300799)
    row=next((c for c in data["world"]["creatures"] if c.get("uuid")==uid),None)
    if row is None or clock is None or saved is None:
        return None
    age=number(row.get("age_seconds"))
    health=number(row.get("health"),0,100)
    stage=row.get("stage")
    visual=data["world"].get("visuals",{}).get(uid,{})
    factor=number(visual.get("growth"),0,10) if isinstance(visual,dict) else None
    if age is None or health is None or stage not in ("juvenile","subadult","adult","elder"):
        return None
    return {"snapshotId":sid,"savedAt":saved,"lifeClock":clock,"ageSeconds":age,
            "stage":stage,"healthIndex":health,"growthFactor":factor}


def retained_growth(store,pinned,uid):
    # Reuse the three retained official snapshots, not an independent
    # recording database. At most two prior payload reads, 16 MiB each.
    # Stop at a recovery/migration floor; never stitch unrelated branches.
    import hashlib
    from .world_store import MAX_BYTES,RETAIN,validate
    from .neonpack import strict_json
    db=store.db
    data=pinned["data"]
    sid=pinned["snapshotId"]
    row=data["life"]["lineage"].get(uid)
    if not isinstance(row,dict):
        return None
    epoch=data.get("archiveEpoch")
    floor=max((int(x[0]) for x in db.execute("SELECT value FROM metadata WHERE key IN ('migration_floor','recovery_floor')")),default=0)
    rows=db.execute("SELECT id,saved_at,payload,digest FROM snapshots WHERE id<? AND id>=? ORDER BY id DESC LIMIT ?",(sid,floor,min(2,RETAIN-1))).fetchall()
    samples=[]
    head=growth_sample(data,sid,pinned["savedAt"],uid)
    if head is not None:
        samples.append(head)
    previous_clock=number(data["life"].get("clock"))
    if previous_clock is None:
        return None
    identity_fields=("species_id","born_at","generation","parents")
    for prior_id,stamp,raw,digest in rows:
        try:
            if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=digest:
                break
            old=strict_json(raw)
            validate(old)
            old_row=old["life"]["lineage"].get(uid)
            if old.get("archiveEpoch")!=epoch or not isinstance(old_row,dict) or any(old_row.get(k)!=row.get(k) for k in identity_fields):
                break
            clock=number(old["life"].get("clock"))
            if clock is None or clock>previous_clock:
                break
            previous_clock=clock
            point=growth_sample(old,prior_id,stamp,uid)
            if point is None:
                break
            if samples and point["ageSeconds"]>samples[-1]["ageSeconds"]:
                break
            samples.append(point)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
            break
    return {"scope":"retained_snapshot_samples","complete":False,"samples":list(reversed(samples))}


def validate_history(cmd,context):
    """Explicit snapshot-fenced page. Every filter is a fixed presentation kind."""
    from .background_events import valid_request_id
    keys={"op","uuid","offset","limit","kind"}
    scope=set(context)
    allowed=keys|scope|{"snapshotId","timezone"}
    if set(cmd)-allowed or not keys<=set(cmd) or cmd["op"]!="observe_history_v1":
        raise ValueError("observe history envelope")
    if any(cmd.get(k)!=v or type(cmd.get(k)) is not type(v) for k,v in context.items()):
        raise ValueError("observe history scope")
    uid=cmd["uuid"]
    if not isinstance(uid,str) or not valid_request_id(uid.lower()):
        raise ValueError("observe history UUID")
    off,limit=cmd["offset"],cmd["limit"]
    if type(off) is not int or not 0<=off<=4096 or type(limit) is not int or not 1<=limit<=LIMIT:
        raise ValueError("observe history page")
    if cmd["kind"] not in ("all",*KINDS):
        raise ValueError("observe history kind")
    calendar_zone(cmd.get("timezone","UTC"))
    if ("snapshotId" in cmd and (type(cmd["snapshotId"]) is not int or not 0<cmd["snapshotId"]<2**53)) or (off and "snapshotId" not in cmd):
        raise ValueError("observe history snapshot")

def calendar_zone(value):
    from zoneinfo import ZoneInfo,ZoneInfoNotFoundError
    import re
    if not isinstance(value,str) or len(value)>64 or not re.fullmatch(r"[A-Za-z0-9_+\-]+(?:/[A-Za-z0-9_+\-]+)*",value):
        raise ValueError("observe timezone")
    try: return ZoneInfo(value)
    except ZoneInfoNotFoundError as exc: raise ValueError("observe timezone") from exc

def history_page(db,data,sid,cmd,saved_at=None):
    clock=number(data["life"].get("clock"))
    if clock is None:
        return None
    uid,off,limit,kind=(cmd[k] for k in ("uuid","offset","limit","kind"))
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='background_event_outbox'").fetchone():
        return None
    selected=KINDS if kind=="all" else (kind,)
    slots=",".join("?" for _ in selected)
    # Exclude out-of-clock rows both from counts and paging; restores and
    # imports must not make a future event look like a current observation.
    where="snapshot_id<=? AND lower(creature)=? AND life_time>=0 AND life_time<=? AND kind IN ("+slots+")"
    args=(sid,uid.lower(),clock,*selected)
    total=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where,args).fetchone()[0]
    if not 0<=off<=total<=4096:
        raise ValueError("observe history offset")
    from .background_events import valid_recorded_at
    columns={r[1] for r in db.execute("PRAGMA table_info(background_event_outbox)")}
    has_recorded="recorded_at" in columns
    has_occurred="occurred_at" in columns
    column="recorded_at" if has_recorded else "NULL"
    occurrence="occurred_at" if has_occurred else "NULL"
    raw=db.execute("SELECT kind,creature,sequence,life_time,"+column+","+occurrence+" FROM background_event_outbox WHERE "+where+" ORDER BY id DESC LIMIT ? OFFSET ?",(*args,limit,off)).fetchall()
    rows=[]
    for k,subject,seq,at,recorded,occurred in raw:
        if identity(k,subject,seq,at) is None or number(at) is None:
            return None
        item={"kind":k,"sequence":seq,"lifeTime":at}
        stamp=valid_recorded_at(recorded)
        if stamp is not None and valid_recorded_at(saved_at) is not None and stamp<=saved_at:
            item["recordedAt"]=stamp
        actual=valid_recorded_at(occurred)
        if actual is not None and valid_recorded_at(saved_at) is not None and actual<=saved_at and (stamp is None or actual<=stamp):
            item["occurredAt"]=actual
        rows.append(item)
    # This is elapsed simulation-clock activity, not calendar-day events,
    # biological age, or complete lifetime totals. Older events can be pruned.
    windows={}
    for days in (1,7,30):
        windows[str(days)]=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where+" AND life_time>=?",(*args,max(0,clock-days*86400))).fetchone()[0]
    result={"version":1,"scope":"retained_committed_simulation","uuid":uid,
            "kind":kind,"offset":off,"limit":limit,"total":total,"nextOffset":off+len(rows) if off+len(rows)<total else None,
            "events":rows,"lifeClock":clock,"simulationWindows":windows,"historyComplete":False}
    if has_recorded and valid_recorded_at(saved_at) is not None:
        from datetime import datetime,timedelta
        zone=calendar_zone(cmd.get("timezone","UTC"))
        day=datetime.fromtimestamp(saved_at,zone).replace(hour=0,minute=0,second=0,microsecond=0)
        week=day-timedelta(days=day.weekday()) if day.year>1 else day
        month=day.replace(day=1)
        known=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where+" AND recorded_at BETWEEN 0 AND ?",(*args,saved_at)).fetchone()[0]
        counts={name:db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where+" AND recorded_at BETWEEN ? AND ?",(*args,start.timestamp(),saved_at)).fetchone()[0] for name,start in (("day",day),("week",week),("month",month))}
        result["recordedCalendar"]={"timezone":zone.key,"basis":"first_retained_commit","asOf":saved_at,"known":known,"unknown":total-known,"counts":counts}
        if has_occurred:
            valid=" AND occurred_at BETWEEN 0 AND ? AND (recorded_at IS NULL OR occurred_at<=recorded_at)"
            actual_known=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where+valid,(*args,saved_at)).fetchone()[0]
            actual_counts={name:db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE "+where+valid+" AND occurred_at>=?",(*args,saved_at,start.timestamp())).fetchone()[0] for name,start in (("day",day),("week",week),("month",month))}
            result["occurrenceCalendar"]={"timezone":zone.key,"basis":"runtime_event_creation","asOf":saved_at,"known":actual_known,"unknown":total-actual_known,"counts":actual_counts}
    return result

def query_history(root,cmd,context):
    from .world_store import WorldStore
    validate_history(cmd,context)
    if not (root/"world.sqlite3").is_file():
        return {"available":False,"version":1,"error":"unavailable"}
    store=WorldStore(root,readonly=True)
    try:
        store.db.execute("BEGIN")
        snap=store.load()
        if not snap or snap.get("recovered") or snap["snapshotId"]!=snap["headSnapshotId"]:
            return {"available":False,"version":1,"error":"unavailable"}
        sid=snap["snapshotId"]
        if cmd.get("snapshotId",sid)!=sid:
            return {"available":False,"version":1,"error":"snapshot_changed"}
        uid=cmd["uuid"]
        data=snap["data"]
        if uid not in data["life"]["lineage"] and store.archived_lineage(uid,data,sid) is None:
            return {"available":False,"version":1,"error":"unavailable"}
        page=history_page(store.db,data,sid,cmd,snap["savedAt"])
        if page is None:
            return {"available":False,"version":1,"error":"unavailable"}
        return dict(page,available=True,snapshotId=sid,savedAt=snap["savedAt"],recovered=False,**context)
    finally:
        store.close()
