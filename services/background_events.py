"""Bounded committed life-event outbox. No delivery, push or speculative events."""
import hashlib
import math
import re
from .neonpack import canonical
import uuid

def valid_request_id(value):
    try: return str(uuid.UUID(value))==value
    except (ValueError,TypeError,AttributeError): return False

LIMIT=4096
TABLE="background_event_outbox"

def table(schema):
    if schema not in ("main","target"): raise ValueError("outbox schema")
    return schema+"."+TABLE

def create(db,schema="main"):
    db.execute("CREATE TABLE IF NOT EXISTS "+table(schema)+"(id INTEGER PRIMARY KEY AUTOINCREMENT,event_key TEXT UNIQUE NOT NULL,snapshot_id INTEGER NOT NULL,kind TEXT NOT NULL,creature TEXT NOT NULL,sequence INTEGER NOT NULL,life_time REAL NOT NULL)")
    if "recorded_at" not in {r[1] for r in db.execute("PRAGMA "+schema+".table_info("+TABLE+")")}:
        db.execute("ALTER TABLE "+table(schema)+" ADD COLUMN recorded_at REAL")
    if "occurred_at" not in {r[1] for r in db.execute("PRAGMA "+schema+".table_info("+TABLE+")")}:
        db.execute("ALTER TABLE "+table(schema)+" ADD COLUMN occurred_at REAL")
    if "shared_encounter" not in {r[1] for r in db.execute("PRAGMA "+schema+".table_info("+TABLE+")")}:
        db.execute("ALTER TABLE "+table(schema)+" ADD COLUMN shared_encounter BLOB")
    db.execute("CREATE INDEX IF NOT EXISTS "+schema+".background_event_identity ON "+TABLE+"(kind,lower(creature),sequence,life_time)")

    db.execute("CREATE TABLE IF NOT EXISTS "+schema+".background_event_cursor(singleton INTEGER PRIMARY KEY CHECK(singleton=1),epoch TEXT NOT NULL,floor INTEGER NOT NULL)")
    db.execute("INSERT OR IGNORE INTO "+schema+".background_event_cursor VALUES(1,?,?)",(uuid.uuid4().hex,0))

def high_water(db,schema="main"):
    table(schema)
    row=db.execute("SELECT seq FROM "+schema+".sqlite_sequence WHERE name=?",(TABLE,)).fetchone()
    return int(row[0]) if row else 0

def rotate(db,schema="main"):
    table(schema)
    db.execute("UPDATE "+schema+".background_event_cursor SET epoch=?,floor=? WHERE singleton=1",(uuid.uuid4().hex,high_water(db,schema)))

def identity(kind,uid,seq,at):
    if not isinstance(kind,str) or not kind.startswith("creature.") or len(kind)>100 or not isinstance(uid,str) or not valid_request_id(uid.lower()) or type(seq) is not int or not 0<seq<2**63 or type(at) not in (int,float) or not math.isfinite(at) or at<0: return None
    return hashlib.sha256(canonical({"type":kind,"uuid":uid.lower(),"sequence":seq,"life_time":at})).hexdigest()

def trim(db,schema="main"):
    name=table(schema)
    removed=db.execute("SELECT MAX(id) FROM "+name+" WHERE id NOT IN (SELECT id FROM "+name+" ORDER BY id DESC LIMIT ?)",(LIMIT,)).fetchone()[0]
    if removed is not None:
        db.execute("UPDATE "+schema+".background_event_cursor SET floor=MAX(floor,?) WHERE singleton=1",(removed,))
        db.execute("DELETE FROM "+name+" WHERE id<=?",(removed,))

def restore_history(db,source,source_sid,new_sid):
    # Foreign backup branch: copy retained committed rows, never later events.
    # Snapshot IDs in the new database are local; bind imported rows to the
    # restored snapshot but preserve stable event keys for client deduplication.
    if db is source: raise ValueError("foreign outbox source required")
    rows=[]
    if source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone():
        column="recorded_at" if "recorded_at" in {r[1] for r in source.execute("PRAGMA table_info("+TABLE+")")} else "NULL"
        occurrence="occurred_at" if "occurred_at" in {r[1] for r in source.execute("PRAGMA table_info("+TABLE+")")} else "NULL"
        encounter="shared_encounter" if "shared_encounter" in {r[1] for r in source.execute("PRAGMA table_info("+TABLE+")")} else "NULL"
        rows=source.execute("SELECT event_key,kind,creature,sequence,life_time,"+column+","+occurrence+","+encounter+" FROM "+TABLE+" WHERE snapshot_id<=? ORDER BY id DESC LIMIT ?",(source_sid,LIMIT)).fetchall()
    db.execute("DELETE FROM "+TABLE)
    for key,kind,uid,seq,at,recorded,occurred,encounter in reversed(rows):
        if not isinstance(key,str) or not re.fullmatch(r"[0-9a-f]{64}",key) or identity(kind,uid,seq,at) is None:
            raise ValueError("invalid backup outbox row")
        # SQLite REAL round-trips integer clock as float. Accept old canonical
        # integer digest only when the numeric value really is integral.
        expected=identity(kind,uid,seq,at)
        if key!=expected and not (float(at).is_integer() and key==identity(kind,uid,seq,int(at))):
            raise ValueError("backup outbox digest")
        if encounter is not None: decode_encounter(encounter,kind,uid)
        db.execute("INSERT INTO "+TABLE+"(event_key,snapshot_id,kind,creature,sequence,life_time,recorded_at,occurred_at,shared_encounter) VALUES(?,?,?,?,?,?,?,?,?)",(key,new_sid,kind,uid,seq,at,valid_recorded_at(recorded),valid_recorded_at(occurred),encounter))
    trim(db)
    rotate(db)

def valid_recorded_at(value):
    return value if type(value) in (int,float) and math.isfinite(value) and 0<=value<=253402300799 else None

def encounter_payload(event):
    """Only a completed native-facing event may carry a rendezvous result.
    This is a derived observation, not a signed authority to change a world."""
    request=event.get("sharedRequest")
    actor=event.get("sharedActor");target=event.get("sharedTarget")
    kind=event.get("type");uid=event.get("uuid")
    if not isinstance(request,str) or not re.fullmatch(r"[0-9a-f]{64}",request): return None
    if not valid_request_id(actor) or not valid_request_id(target) or actor==target: return None
    if kind in ("creature.eco.capture","creature.eco.shared_capture"):
        if uid!=actor or event.get("target")!=target: return None
        outcome=event.get("sharedOutcome","encounter")
        if outcome not in ("encounter","injured","killed"): return None
    elif kind in ("creature.life.death","creature.eco.shared_injury"):
        if uid!=target: return None
        outcome="killed" if kind=="creature.life.death" else "injured"
        if event.get("sharedOutcome")!=outcome: return None
    elif kind in ("creature.eco.defense","creature.social.school"):
        if uid!=actor or event.get("target")!=target: return None
        outcome="defended" if kind=="creature.eco.defense" else "school_joined"
        if event.get("sharedOutcome")!=outcome: return None
    elif kind=="creature.territory.clash":
        if uid not in (actor,target) or event.get("opponent")!=(target if uid==actor else actor): return None
        outcome="territory_won" if uid==actor else "territory_lost"
        if event.get("sharedOutcome")!=outcome: return None
    elif kind=="creature.life.courtship":
        if uid!=target or event.get("partner_uuid")!=actor: return None
        outcome="courtship"
    elif kind in ("creature.life.brood","creature.life.brood_loss","creature.life.birth"):
        if event.get("parents")!=[target,actor]: return None
        if kind=="creature.life.birth":
            if not valid_request_id(uid) or uid in (actor,target): return None
            outcome="birth"
        else:
            # Current migrated breeding pilot is a female-carried whale brood.
            if uid!=target: return None
            outcome="conception" if kind=="creature.life.brood" else "brood_loss"
    else: return None
    return canonical({"version":1,"request":request,"actor":actor,"target":target,"outcome":outcome})


def decode_encounter(raw,kind,uid):
    import json
    if not isinstance(raw,bytes) or not 1<=len(raw)<=1024: raise ValueError("shared encounter outbox budget")
    body=json.loads(raw)
    if not isinstance(body,dict) or set(body)!={"version","request","actor","target","outcome"} or type(body["version"]) is not int or body["version"]!=1:
        raise ValueError("shared encounter outbox schema")
    event={"type":kind,"uuid":uid,"sharedRequest":body["request"],"sharedActor":body["actor"],
           "sharedTarget":body["target"],"target":body["target"],"partner_uuid":body["actor"],"sharedOutcome":body["outcome"],
           "parents":[body["target"],body["actor"]],
           "opponent":body["target"] if uid==body["actor"] else body["actor"]}
    if encounter_payload(event)!=raw: raise ValueError("shared encounter outbox identity")
    return body


def append(db,data,sid,recovery_source=None,reset_history=False,schema="main",recorded_at=None):
    name=table(schema)
    if reset_history:
        db.execute("DELETE FROM "+name)
        rotate(db,schema)
    elif recovery_source is not None:
        db.execute("DELETE FROM "+name+" WHERE snapshot_id>?",(recovery_source,))
        rotate(db,schema)
    for event in data.get("life",{}).get("events",[]):
        if not isinstance(event,dict): continue
        kind,uid,seq,at=(event.get(k) for k in ("type","uuid","sequence","life_time"))
        key=identity(kind,uid,seq,at)
        if key is None: continue
        # Avoid integer/float JSON representation duplicates across restore.
        if db.execute("SELECT 1 FROM "+name+" WHERE kind=? AND lower(creature)=? AND sequence=? AND life_time=?",(kind,uid.lower(),seq,at)).fetchone(): continue
        receipts=data.get("world",{}).get("observeEventTimes",{})
        receipt=receipts.get(str(seq),{}) if isinstance(receipts,dict) and len(receipts)<=512 else {}
        occurred=None
        if isinstance(receipt,dict) and receipt.get("uuid")==uid and receipt.get("kind")==kind and receipt.get("lifeTime")==at:
            occurred=valid_recorded_at(receipt.get("occurredAt"))
        committed=valid_recorded_at(recorded_at)
        if occurred is not None and committed is not None and occurred>committed: occurred=None
        evidence=encounter_payload(event)
        db.execute("INSERT OR IGNORE INTO "+name+"(event_key,snapshot_id,kind,creature,sequence,life_time,recorded_at,occurred_at,shared_encounter) VALUES(?,?,?,?,?,?,?,?,?)",(key,sid,kind,uid.lower(),seq,at,committed,occurred,evidence))
    trim(db,schema)

def page(db,world,snapshot,offset,limit):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone(): return [],0
    total=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE snapshot_id<=?",(snapshot,)).fetchone()[0]
    rows=db.execute("SELECT event_key,snapshot_id,kind,creature,sequence,life_time FROM background_event_outbox WHERE snapshot_id<=? ORDER BY id DESC LIMIT ? OFFSET ?",(snapshot,limit,offset)).fetchall()
    return [{"eventId":world+":"+key,"snapshotId":sid,"kind":kind,"creatureId":uid,"sequence":seq,"lifeTime":at} for key,sid,kind,uid,seq,at in rows],total

def stream(db,world,snapshot,cursor,limit):
    """New subscribers baseline at current high water. Cursor gaps require explicit reset."""
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='background_event_cursor'").fetchone():
        return {"available":False,"version":1,"error":"unavailable"}
    epoch,floor=db.execute("SELECT epoch,floor FROM background_event_cursor WHERE singleton=1").fetchone()
    high=high_water(db)
    if not isinstance(epoch,str) or not re.fullmatch(r"[0-9a-f]{32}",epoch) or type(floor) is not int or not 0<=floor<=high<2**53:
        raise ValueError("invalid event cursor state")
    if db.execute("SELECT 1 FROM "+TABLE+" WHERE snapshot_id>? LIMIT 1",(snapshot,)).fetchone():
        return {"available":False,"version":1,"error":"unavailable"}
    if cursor is None:
        return {"available":True,"version":1,"cursor":{"epoch":epoch,"position":high},"events":[],"hasMore":False,"baseline":True}
    pos=cursor["position"]
    if cursor["epoch"]!=epoch:
        return {"available":False,"version":1,"error":"history_changed"}
    if pos<floor or pos>high:
        return {"available":False,"version":1,"error":"history_gap"}
    rows=db.execute("SELECT id,event_key,snapshot_id,kind,creature,sequence,life_time FROM "+TABLE+" WHERE id>? AND snapshot_id<=? ORDER BY id LIMIT ?",(pos,snapshot,limit+1)).fetchall()
    more=len(rows)>limit
    rows=rows[:limit]
    events=[{"position":i,"eventId":world+":"+key,"snapshotId":sid,"kind":kind,"creatureId":uid,"sequence":seq,"lifeTime":at} for i,key,sid,kind,uid,seq,at in rows]
    # When no more rows remain, advance across benign AUTOINCREMENT gaps.
    closing=rows[-1][0] if more else high
    return {"available":True,"version":1,"cursor":{"epoch":epoch,"position":closing},"events":events,"hasMore":more,"baseline":False}
