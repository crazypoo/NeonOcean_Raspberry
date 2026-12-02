"""Derived observation samples, never a simulation input or second life owner."""
import hashlib
from .neonpack import canonical
from .observe_archive import number

LIMIT=32000
PAGE=12
INTERVAL=3600
STAGES=("juvenile","subadult","adult","elder")
TABLE="observe_growth_samples"

def create(db):
    db.execute("CREATE TABLE IF NOT EXISTS "+TABLE+"(snapshot_id INTEGER NOT NULL, uid TEXT NOT NULL, identity TEXT NOT NULL, epoch TEXT NOT NULL, saved_at REAL NOT NULL, life_clock REAL NOT NULL, age REAL NOT NULL, stage TEXT NOT NULL, health REAL NOT NULL, growth REAL, PRIMARY KEY(snapshot_id,uid))")
    db.execute("CREATE INDEX IF NOT EXISTS observe_growth_subject ON "+TABLE+"(uid,epoch,identity,snapshot_id DESC)")

def clear(db):
    db.execute("DELETE FROM "+TABLE)

def lineage_identity(row):
    if not isinstance(row,dict): return None
    return hashlib.sha256(canonical([row.get(k) for k in ("species_id","born_at","generation","parents")])).hexdigest()

def floor(db):
    return max((int(r[0]) for r in db.execute("SELECT value FROM metadata WHERE key IN ('migration_floor','recovery_floor')")),default=0)

def append(db,data,sid,saved_at):
    """Called inside the existing validated snapshot writer transaction."""
    clock=number(data["life"].get("clock"))
    saved=number(saved_at,0,253402300799)
    if clock is None or saved is None: return
    epoch=data.get("archiveEpoch","")
    if not isinstance(epoch,str): return
    minimum=floor(db)
    visuals=data["world"].get("visuals",{})
    if not isinstance(visuals,dict): visuals={}
    lineage=data["life"]["lineage"]
    pending=[]
    candidates=[]
    for creature in data["world"]["creatures"]:
        uid=creature.get("uuid")
        row=lineage.get(uid)
        token=lineage_identity(row)
        if token is None or row.get("death_at") is not None or row.get("removed_at") is not None: continue
        age=number(creature.get("age_seconds"))
        health=number(creature.get("health"),0,100)
        stage=creature.get("stage")
        if age is None or health is None or stage not in STAGES: continue
        visual=visuals.get(uid,{})
        growth=number(visual.get("growth"),0,10) if isinstance(visual,dict) else None
        candidates.append((sid,uid,token,epoch,saved,clock,age,stage,health,growth))
    # Batch latest-sample lookup, keeping the same indexed subject and
    # identity fences. Stay under the old SQLite 999-variable limit.
    for start in range(0,len(candidates),200):
        chunk=candidates[start:start+200]
        values=",".join("(?,?)" for _ in chunk)
        params=[v for c in chunk for v in c[1:3]]
        query=("WITH requested(uid,identity) AS (VALUES "+values+") "
               "SELECT g.uid,g.identity,g.life_clock,g.age,g.stage FROM requested r JOIN "+TABLE+" g "
               "ON g.uid=r.uid AND g.identity=r.identity AND g.epoch=? "
               "AND g.snapshot_id=(SELECT MAX(p.snapshot_id) FROM "+TABLE+" p WHERE p.uid=r.uid AND p.identity=r.identity AND p.epoch=? AND p.snapshot_id>=?)")
        prior={(uid,token):(at,age,stage) for uid,token,at,age,stage in db.execute(query,(*params,epoch,epoch,minimum))}
        for candidate in chunk:
            _,uid,token,_,_,at,age,stage,_,_=candidate
            previous=prior.get((uid,token))
            if previous:
                if at<previous[0] or age<previous[1]: continue
                if at-previous[0]<INTERVAL and stage==previous[2]: continue
            pending.append(candidate)
    if not pending: return
    db.executemany("INSERT INTO "+TABLE+" VALUES(?,?,?,?,?,?,?,?,?,?)",pending)
    # Global cap, deterministic eviction of oldest derived samples only.
    overflow=db.execute("SELECT COUNT(*) FROM "+TABLE).fetchone()[0]-LIMIT
    if overflow>0:
        db.execute("DELETE FROM "+TABLE+" WHERE rowid IN (SELECT rowid FROM "+TABLE+" ORDER BY snapshot_id,uid LIMIT ?)",(overflow,))

def read(store,pinned,uid):
    db=store.db
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(TABLE,)).fetchone(): return None
    data=pinned["data"]
    row=data["life"]["lineage"].get(uid)
    if row is None: row=store.archived_lineage(uid,data,pinned["snapshotId"])
    token=lineage_identity(row)
    clock=number(data["life"].get("clock"))
    if token is None or clock is None: return None
    upper=min(clock,number(row.get("death_at")) if number(row.get("death_at")) is not None else clock,number(row.get("removed_at")) if number(row.get("removed_at")) is not None else clock)
    rows=db.execute("SELECT snapshot_id,saved_at,life_clock,age,stage,health,growth FROM "+TABLE+" WHERE uid=? AND epoch=? AND identity=? AND snapshot_id BETWEEN ? AND ? AND life_clock<=? ORDER BY snapshot_id DESC LIMIT ?",(uid,data.get("archiveEpoch",""),token,floor(db),pinned["snapshotId"],upper,PAGE)).fetchall()
    samples=[]
    for sid,saved,at,age,stage,health,growth in reversed(rows):
        if not 0<sid<2**53 or number(saved,0,253402300799) is None or number(at,0,upper) is None or number(age) is None or stage not in STAGES or number(health,0,100) is None or (growth is not None and number(growth,0,10) is None): return None
        if samples and (at<samples[-1]["lifeClock"] or age<samples[-1]["ageSeconds"]): return None
        samples.append({"snapshotId":sid,"savedAt":saved,"lifeClock":at,"ageSeconds":age,"stage":stage,"healthIndex":health,"growthFactor":growth})
    return {"scope":"retained_committed_growth","complete":False,"samples":samples}
