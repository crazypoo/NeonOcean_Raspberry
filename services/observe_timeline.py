"""Local renderer-only timeline projection. No writes, raw UUIDs or free text."""
import argparse
import json
import sqlite3
from pathlib import Path
from .world_store import WorldStore
from .observe_archive import KINDS, number
from .background_events import identity, valid_recorded_at

LIMIT=32

def read(root):
    store=WorldStore(Path(root),readonly=True)
    try:
        store.db.execute("BEGIN")
        snap=store.load()
        if not snap or snap.get("recovered") or snap["snapshotId"]!=snap["headSnapshotId"]:
            return {"available":False,"items":[]}
        clock=number(snap["data"]["life"].get("clock"))
        if clock is None: return {"available":False,"items":[]}
        db=store.db
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='background_event_outbox' AND type='table'").fetchone():
            return {"available":False,"items":[]}
        columns={r[1] for r in db.execute("PRAGMA table_info(background_event_outbox)")}
        column="recorded_at" if "recorded_at" in columns else "NULL"
        occurrence="occurred_at" if "occurred_at" in columns else "NULL"
        slots=",".join("?" for _ in KINDS)
        rows=db.execute("SELECT id,kind,creature,sequence,life_time,"+column+","+occurrence+" FROM background_event_outbox WHERE snapshot_id<=? AND life_time BETWEEN 0 AND ? AND kind IN ("+slots+") ORDER BY id DESC LIMIT ?",(snap["snapshotId"],clock,*KINDS,LIMIT)).fetchall()
        items=[]
        for rowid,kind,uid,seq,at,stamp,occurred in rows:
            if identity(kind,uid,seq,at) is None or number(at,0,clock) is None: continue
            recorded=valid_recorded_at(stamp)
            if recorded is not None and recorded>snap["savedAt"]: recorded=None
            actual=valid_recorded_at(occurred)
            if actual is not None and (actual>snap["savedAt"] or (recorded is not None and actual>recorded)): actual=None
            items.append({"source":"committed_event","id":"event-"+str(rowid),"eventKind":kind,"lifeClock":at,"recordedAt":recorded,"occurredAt":actual})
        return {"available":True,"snapshotId":snap["snapshotId"],"items":items}
    finally:
        store.close()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",required=True)
    args=p.parse_args()
    try: result=read(args.root)
    except (ValueError,OSError,TypeError,KeyError,OverflowError,sqlite3.Error):
        result={"available":False,"items":[]}
    print(json.dumps(result,allow_nan=False,separators=(",",":")))

if __name__=="__main__":
    main()
