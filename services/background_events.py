"""Bounded committed life-event outbox. No delivery, push or speculative events."""
import hashlib
import math
from .neonpack import canonical
import uuid

def valid_request_id(value):
    try: return str(uuid.UUID(value))==value
    except (ValueError,TypeError,AttributeError): return False

LIMIT=4096
TABLE="background_event_outbox"

def create(db):
    db.execute("CREATE TABLE IF NOT EXISTS background_event_outbox(id INTEGER PRIMARY KEY AUTOINCREMENT,event_key TEXT UNIQUE NOT NULL,snapshot_id INTEGER NOT NULL,kind TEXT NOT NULL,creature TEXT NOT NULL,sequence INTEGER NOT NULL,life_time REAL NOT NULL)")

def append(db,data,sid,recovery_source=None,reset_history=False):
    if reset_history: db.execute("DELETE FROM background_event_outbox")
    elif recovery_source is not None:
        db.execute("DELETE FROM background_event_outbox WHERE snapshot_id>?",(recovery_source,))
    for event in data.get("life",{}).get("events",[]):
        if not isinstance(event,dict): continue
        kind,uid,seq,at=(event.get(k) for k in ("type","uuid","sequence","life_time"))
        if not isinstance(kind,str) or not kind.startswith("creature.") or len(kind)>100 or not isinstance(uid,str) or not valid_request_id(uid.lower()) or type(seq) is not int or not 0<seq<2**63 or type(at) not in (int,float) or not math.isfinite(at) or at<0:
            continue # historical events without identity cannot become notifications
        key=hashlib.sha256(canonical({"type":kind,"uuid":uid.lower(),"sequence":seq,"life_time":at})).hexdigest()
        db.execute("INSERT OR IGNORE INTO background_event_outbox(event_key,snapshot_id,kind,creature,sequence,life_time) VALUES(?,?,?,?,?,?)",(key,sid,kind,uid,seq,at))
    db.execute("DELETE FROM background_event_outbox WHERE id NOT IN (SELECT id FROM background_event_outbox ORDER BY id DESC LIMIT ?)",(LIMIT,))

def page(db,world,snapshot,offset,limit):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone(): return [],0
    total=db.execute("SELECT COUNT(*) FROM background_event_outbox WHERE snapshot_id<=?",(snapshot,)).fetchone()[0]
    rows=db.execute("SELECT event_key,snapshot_id,kind,creature,sequence,life_time FROM background_event_outbox WHERE snapshot_id<=? ORDER BY id DESC LIMIT ? OFFSET ?",(snapshot,limit,offset)).fetchall()
    return [{"eventId":world+":"+key,"snapshotId":sid,"kind":kind,"creatureId":uid,"sequence":seq,"lifeTime":at} for key,sid,kind,uid,seq,at in rows],total
