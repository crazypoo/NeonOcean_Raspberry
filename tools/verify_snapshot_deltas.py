"""Read-only audit of retained delta records. No world mutation or recovery."""
import argparse
import json
import sqlite3
from pathlib import Path
from services.snapshot_delta import verify

def audit(path):
    path=Path(path).resolve(strict=True)
    db=sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)
    try:
        db.execute("BEGIN")
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='snapshot_deltas'").fetchone():
            return {"verified":0,"available":False,"productionCertified":False}
        ids=[row[0] for row in db.execute("SELECT target_id FROM snapshot_deltas ORDER BY target_id")]
        if len(ids)>3: raise ValueError("unexpected retained delta count")
        for sid in ids:
            if verify(db,sid) is None: raise ValueError("missing delta")
        return {"verified":len(ids),"available":bool(ids),"targets":ids,"productionCertified":False}
    finally: db.close()

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("database",type=Path)
    a=p.parse_args()
    print(json.dumps(audit(a.database)))
if __name__=="__main__": main()
