"""Bounded, verified snapshot deltas. Full snapshots remain authoritative.

Deltas are transactionally recorded alongside ordinary saves, never used to
bypass recovery floors, renderer validation or operator approval.
"""
import hashlib
from .neonpack import canonical, strict_json

MAX_BYTES=16*1024*1024
MAX_OPS=4096

def digest(raw):
    return hashlib.sha256(raw).hexdigest()

def create(db):
    db.execute("CREATE TABLE IF NOT EXISTS snapshot_deltas(target_id INTEGER PRIMARY KEY,base_id INTEGER NOT NULL,base_digest TEXT NOT NULL,target_digest TEXT NOT NULL,payload BLOB NOT NULL,payload_digest TEXT NOT NULL)")

def make_patch(base,target):
    ops=[]
    def visit(a,b,path):
        if type(a) is dict and type(b) is dict and len(path)<3:
            for key in sorted(a.keys()-b.keys()):
                ops.append(["remove",path+[key]])
            for key in sorted(b):
                if key not in a: ops.append(["set",path+[key],b[key]])
                else: visit(a[key],b[key],path+[key])
        elif canonical(a)!=canonical(b):
            ops.append(["set",path,b])
    visit(base,target,[])
    if len(ops)>MAX_OPS: return None
    return canonical(ops)

def replay(base_raw,patch,expected_base,expected_target):
    if len(base_raw)>MAX_BYTES or len(patch)>MAX_BYTES or digest(base_raw)!=expected_base:
        raise ValueError("delta base digest or size")
    value=strict_json(base_raw)
    ops=strict_json(patch)
    if not isinstance(value,dict) or not isinstance(ops,list) or len(ops)>MAX_OPS:
        raise ValueError("delta shape")
    seen=set()
    for op in ops:
        if not isinstance(op,list) or len(op) not in (2,3) or op[0] not in ("set","remove") or (op[0]=="set")!=(len(op)==3):
            raise ValueError("delta operation")
        path=op[1]
        if not isinstance(path,list) or not 1<=len(path)<=3 or not all(isinstance(k,str) and len(k)<=256 for k in path):
            raise ValueError("delta path")
        key=tuple(path)
        if key in seen: raise ValueError("duplicate delta path")
        seen.add(key)
        node=value
        for part in path[:-1]:
            if not isinstance(node,dict) or part not in node: raise ValueError("delta parent")
            node=node[part]
        if not isinstance(node,dict): raise ValueError("delta parent type")
        if op[0]=="remove":
            if path[-1] not in node: raise ValueError("delta missing field")
            del node[path[-1]]
        else: node[path[-1]]=op[2]
    raw=canonical(value)
    if len(raw)>MAX_BYTES or digest(raw)!=expected_target: raise ValueError("delta target digest or size")
    return raw

def append(db,base,target_id,target_raw,target_digest):
    if base is None: return False
    base_id,base_raw,base_digest=base
    if not 0<base_id<target_id or len(base_raw)>MAX_BYTES or digest(base_raw)!=base_digest:
        return False
    try:
        patch=make_patch(strict_json(base_raw),strict_json(target_raw))
        # Do not spend disk on a patch larger than the authoritative snapshot.
        if patch is None or len(patch)>=len(target_raw): return False
        if replay(base_raw,patch,base_digest,target_digest)!=target_raw: return False
    except (ValueError,TypeError,KeyError,RecursionError): return False
    db.execute("INSERT INTO snapshot_deltas VALUES(?,?,?,?,?,?)",(target_id,base_id,base_digest,target_digest,patch,digest(patch)))
    return True

def prune(db,schema="main"):
    if schema not in ("main","target"): raise ValueError("delta schema")
    name=schema+".snapshot_deltas"
    snapshots=schema+".snapshots"
    if db.execute("SELECT 1 FROM "+schema+".sqlite_master WHERE type='table' AND name='snapshot_deltas'").fetchone():
        db.execute("DELETE FROM "+name+" WHERE target_id NOT IN (SELECT id FROM "+snapshots+") OR base_id NOT IN (SELECT id FROM "+snapshots+")")

def verify(db,target_id):
    row=db.execute("SELECT base_id,base_digest,target_digest,payload,payload_digest FROM snapshot_deltas WHERE target_id=?",(target_id,)).fetchone()
    if row is None: return None
    base_id,base_hash,target_hash,patch,patch_hash=row
    base=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(base_id,)).fetchone()
    target=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(target_id,)).fetchone()
    if base is None or target is None or base[1]!=base_hash or target[1]!=target_hash or digest(patch)!=patch_hash:
        raise ValueError("delta chain identity")
    raw=replay(base[0],patch,base_hash,target_hash)
    if raw!=target[0]: raise ValueError("delta differs from snapshot")
    return raw

def reconstruct(db,target_id,floor=0,max_links=2):
    """Read-only exact reconstruction of the target payload, not rollback.

    Require the original target digest from snapshots, intact delta hashes,
    and a strictly descending retained chain above the recovery floor.
    """
    if type(target_id) is not int or target_id<=0 or type(floor) is not int or not 0<=floor<=target_id or not 0<=max_links<=2:
        raise ValueError("delta recovery bounds")
    def walk(sid,remaining):
        row=db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(sid,)).fetchone()
        if row is None: raise ValueError("delta snapshot missing")
        raw,expected=row
        if isinstance(raw,bytes) and len(raw)<=MAX_BYTES and digest(raw)==expected:
            return raw
        if remaining<=0: raise ValueError("no intact delta anchor")
        edge=db.execute("SELECT base_id,base_digest,target_digest,payload,payload_digest FROM snapshot_deltas WHERE target_id=?",(sid,)).fetchone()
        if edge is None: raise ValueError("delta missing")
        base_id,base_hash,target_hash,patch,patch_hash=edge
        if type(base_id) is not int or not max(1,floor)<=base_id<sid or target_hash!=expected or not isinstance(patch,bytes) or len(patch)>MAX_BYTES or digest(patch)!=patch_hash:
            raise ValueError("delta recovery identity")
        return replay(walk(base_id,remaining-1),patch,base_hash,target_hash)
    return walk(target_id,max_links)
