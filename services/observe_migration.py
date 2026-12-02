"""Derived route receipts, copied only by the existing two-world transaction."""
import math
import re

LIMIT=24
TABLE="observe_route_v1"
BIOME=re.compile(r"[a-z][a-z0-9_]{0,47}\Z")

def create(db,schema="main"):
    if schema not in ("main","target"): raise ValueError("route schema")
    db.execute("CREATE TABLE IF NOT EXISTS "+schema+"."+TABLE+"(uid TEXT NOT NULL,ordinal INTEGER NOT NULL,anchor_sid INTEGER NOT NULL,source_biome TEXT NOT NULL,target_biome TEXT NOT NULL,recorded_at REAL NOT NULL,reason TEXT NOT NULL,PRIMARY KEY(uid,ordinal))")

def valid(row):
    ordinal,src,dst,at,reason=row
    return type(ordinal) is int and 0<ordinal<2**53 and isinstance(src,str) and isinstance(dst,str) and BIOME.fullmatch(src) and BIOME.fullmatch(dst) and src!=dst and type(at) in (int,float) and math.isfinite(at) and 0<=at<=253402300799 and reason in ("manual","seasonal")

def transfer(db,uid,source_sid,target_sid,source_biome,target_biome,at,reason):
    # The caller owns both DBs and the same transaction that changes ownership.
    for schema in ("main","target"): create(db,schema)
    rows=db.execute("SELECT ordinal,source_biome,target_biome,recorded_at,reason FROM main."+TABLE+" WHERE uid=? ORDER BY ordinal DESC LIMIT ?",(uid,LIMIT-1)).fetchall()
    rows=list(reversed(rows))
    if any(not valid(r) for r in rows) or any(a[0]+1!=b[0] or a[2]!=b[1] for a,b in zip(rows,rows[1:])):
        raise ValueError("invalid migration route history")
    # A pre-upgrade / evicted route is incomplete; never fabricate missing legs.
    if rows and rows[-1][2]!=source_biome: rows=[]
    ordinal=rows[-1][0]+1 if rows else 1
    leg=(ordinal,source_biome,target_biome,at,reason)
    if not valid(leg): raise ValueError("invalid migration route leg")
    rows.append(leg)
    for schema,sid in (("main",source_sid),("target",target_sid)):
        table=schema+"."+TABLE
        db.execute("DELETE FROM "+table+" WHERE uid=?",(uid,))
        db.executemany("INSERT INTO "+table+" VALUES(?,?,?,?,?,?,?)",[(uid,o,sid,a,b,t,k) for o,a,b,t,k in rows])
        overflow=db.execute("SELECT COUNT(*) FROM "+table).fetchone()[0]-4096
        if overflow>0:
            db.execute("DELETE FROM "+table+" WHERE rowid IN (SELECT rowid FROM "+table+" ORDER BY anchor_sid,uid,ordinal LIMIT ?)",(overflow,))

def read(db,sid,uid):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone(): return None
    rows=db.execute("SELECT ordinal,source_biome,target_biome,recorded_at,reason FROM "+TABLE+" WHERE uid=? AND anchor_sid<=? ORDER BY ordinal DESC LIMIT ?",(uid,sid,LIMIT)).fetchall()
    rows=list(reversed(rows))
    if not rows or any(not valid(r) for r in rows) or any(a[0]+1!=b[0] or a[2]!=b[1] for a,b in zip(rows,rows[1:])): return None
    return {"scope":"retained_committed_route","complete":False,"items":[{"ordinal":o,"sourceBiome":a,"targetBiome":b,"recordedAt":t,"reason":k} for o,a,b,t,k in rows]}
