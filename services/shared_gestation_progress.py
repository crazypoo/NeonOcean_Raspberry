"""Bounded, recoverable native continuation of a sealed maternal candidate.

The activity snapshot is NOT installed into WorldStore. Actual engine frames
advance its biological clock, and mature delivery uses the native atomic birth.
An external signed checkpoint is published before the local SQLite commit.
"""
import hashlib
import json
import math
import os
import stat
import subprocess
import tempfile
from pathlib import Path
from . import shared_parent_reference as parent, shared_world_fence as fence
from . import shared_offline_apply as offline, shared_v2_capsule as cap
from . import shared_settlement as settlement, shared_independent_release as release
from . import evolution_contract as genetics
from .shared_ledger_gate import require_inventory
from .shared_transaction import canonical
from .shared_transfer_plan import hash_snapshot
from .world_store import MAX_BYTES

TABLE=fence.GESTATION_PROGRESS_TABLE
DOMAIN="birth-native-progress-v1"


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def held(data,child):
    rows=[b for b in data["life"]["broods"] if b.get("sharedGestation",{}).get("childUUID")==child]
    if len(rows)>1: raise ValueError("shared gestation duplicate reservation")
    return rows[0] if rows else None


BROOD_BLOCK_SECONDS=7*86400


def blocked_loss(data,plan):
    """Owner-local mature-brood failure evidence, not a network timeout.
    Match the exact reservation, carrier and real simulation clock.
    """
    mother=plan["mother"]["uuid"];father=plan["father"]["uuid"]
    life=data["life"]
    lineage=life["lineage"].get(mother)
    if not isinstance(lineage,dict) or lineage.get("death_at") is not None or lineage.get("removed_at") is not None:
        return None
    if not any(c["uuid"]==mother and c.get("brooding") is False and c.get("health",0)>0 for c in data["world"]["creatures"]):
        return None
    for event in reversed(life.get("events",[])):
        if (event.get("type")!="creature.life.brood_loss" or event.get("uuid")!=mother
                or event.get("parents")!=[mother,father] or event.get("cause")!="birth_resources_or_placement"
                or event.get("sharedPlanDigest")!=cap.hash_value(plan)
                or event.get("sharedChildUUID")!=plan["childUUID"] or event.get("count")!=1):
            continue
        start=event.get("blockedSince");end=event.get("life_time");clock=life.get("clock")
        if all(type(v) in (int,float) and math.isfinite(v) for v in (start,end,clock)) and 0<=start<=end<=clock and end-start>=BROOD_BLOCK_SECONDS:
            return event
    return None


def validate_step(before,after,plan,ticks):
    if type(ticks) is not int or not 30<=ticks<=300:
        raise ValueError("shared gestation tick budget")
    require_inventory(before);require_inventory(after)
    child=plan["childUUID"];mother=plan["mother"]["uuid"];father=plan["father"]["uuid"]
    a=held(before,child);b=held(after,child)
    if a is None or child in before["life"]["lineage"] or a["parents"]!=[mother,father]:
        raise ValueError("shared gestation opening reservation")
    if any(r["uuid"]==father for r in after["world"]["creatures"]) or father in after["life"]["lineage"]:
        raise ValueError("shared gestation paternal ownership")
    if not math.isclose(after["world"]["elapsed"]-before["world"]["elapsed"],ticks/30,rel_tol=0,abs_tol=1e-6):
        raise ValueError("shared gestation elapsed clock")
    life=after["life"];previous=before["life"]
    delta=life["clock"]+life["accumulator"]-previous["clock"]-previous["accumulator"]
    if not math.isclose(delta,ticks/30,rel_tol=0,abs_tol=1e-6) or life["mode"]!="natural" or life["time_scale"]!=previous["time_scale"]:
        raise ValueError("shared gestation biological clock")
    remain=a["remaining_biological"]
    maximum=(ticks/30+1)*min(previous["time_scale"],30)
    if b is not None:
        r=b["remaining_biological"]
        if (child in life["lineage"] or b["parents"]!=a["parents"] or b["count"]!=1
                or b["generation"]!=a["generation"] or b["spec"]!=a["spec"]
                or not 0<=r<=remain or remain-r>maximum+1e-6
                or (remain>0 and r>=remain)
                or not any(c["uuid"]==mother and c["brooding"] for c in after["world"]["creatures"])):
            raise ValueError("shared gestation progress reservation")
        for k in ("genome_a","genome_b"):
            if genetics.exact_genome(a,k)!=genetics.exact_genome(b,k): raise ValueError("shared gestation genetic change")
        ar=a["sharedGestation"];br=b["sharedGestation"]
        if any(ar[k]!=br[k] for k in ("father","generation","childUUID","planDigest")) or genetics.exact_genome(ar,"genome")!=genetics.exact_genome(br,"genome"):
            raise ValueError("shared gestation paternal change")
        if "blocked_since" in b or "blocked_reason" in b:
            since=b.get("blocked_since")
            if (r!=0 or b.get("blocked_reason")!="birth_resources_or_placement"
                    or type(since) not in (int,float) or not math.isfinite(since) or not 0<=since<=life["clock"]
                    or ("blocked_since" in a and a["blocked_since"]!=since)
                    or ("blocked_since" not in a and since!=life["clock"])
                    or life["clock"]-since>=BROOD_BLOCK_SECONDS):
                raise ValueError("shared gestation mature wait evidence")
        elif "blocked_since" in a:
            raise ValueError("shared gestation wait reset without delivery")
        return ("mature" if r==0 else "gestating"),r
    row=life["lineage"].get(child)
    calves=[c for c in after["world"]["creatures"] if c["uuid"]==child]
    if row is not None:
        if (remain>maximum+1e-6 or len(calves)!=1 or row["parents"]!=[mother,father]
                or row["generation"]!=a["generation"] or calves[0]["parents"]!=row["parents"]
                or child not in life["lineage"][mother]["children"]):
            raise ValueError("shared gestation terminal birth")
        return "born",0
    blocked=blocked_loss(after,plan)
    if blocked is not None:
        if (remain!=0 or a.get("blocked_reason")!="birth_resources_or_placement"
                or a.get("blocked_since")!=blocked["blockedSince"]
                or not previous["clock"]<blocked["life_time"]<=life["clock"]
                or a["sharedGestation"].get("planDigest")!=cap.hash_value(plan)):
            raise ValueError("shared gestation blocked loss transition")
        return "lost",None
    # A lost carrier cannot silently erase a reservation. Preserve only
    # an actual engine death and brood-loss event, not an inferred outcome.
    carrier=life["lineage"].get(mother,{})
    events=life.get("events",[])
    if (carrier.get("death_at") is None or any(c["uuid"]==mother for c in after["world"]["creatures"])
            or not any(e.get("type")=="creature.life.brood_loss" and e.get("parents")==[mother,father] for e in events)):
        raise ValueError("shared gestation unexplained loss")
    return "lost",None


def run_engine(data,child,ticks,repo,godot_bin):
    with tempfile.TemporaryDirectory(prefix="neonocean-gestation-progress-") as tmp:
        root=Path(tmp)
        (root/"input.json").write_bytes(canonical({"data":data,"childUUID":child,"ticks":ticks}))
        env={**os.environ,"NEONOCEAN_NATIVE":"1","NEONOCEAN_REQUIRE_NATIVE":"1",
             "NEONOCEAN_SHARED_GESTATION_DIR":tmp,"NEONOCEAN_SHARED_GESTATION_BIRTH":"1"}
        proc=subprocess.run([str(godot_bin),"--headless","--path",str(Path(repo)/"godot"),
            "--script","res://core/shared_gestation_advance.gd"],env=env,
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
        if proc.returncode or "SCRIPT ERROR" in proc.stdout or "ERROR:" in proc.stdout:
            raise ValueError("shared gestation engine progress rejected: "+proc.stdout[-2000:])
        raw=(root/"result.json").read_bytes()
        if len(raw)>MAX_BYTES: raise ValueError("shared gestation payload budget")
        return json.loads(raw)


def read_external(path,plan,pins):
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,"rb") as stream:
        st=os.fstat(stream.fileno())
        if not stat.S_ISREG(st.st_mode) or st.st_uid!=os.getuid() or st.st_mode&0o077 or st.st_nlink!=1 or st.st_size>MAX_BYTES+8192:
            raise ValueError("shared gestation checkpoint file")
        raw=stream.read(MAX_BYTES+8193)
    record=json.loads(raw)
    if len(raw)>MAX_BYTES+8192 or canonical(record)!=raw or set(record)!={"data","receipt"}:
        raise ValueError("shared gestation checkpoint schema")
    verify_record(record["data"],record["receipt"],plan,pins)
    return record


def verify_record(data,receipt,plan,pins):
    body=cap.verify(DOMAIN,receipt,plan["childOwner"],pins)
    if (set(body)!={"version","request","planDigest","childUUID","sequence","previousDigest","snapshotDigest","ticks","state","remaining"}
            or body["version"]!=1 or body["request"]!=plan["request"] or body["planDigest"]!=cap.hash_value(plan)
            or body["childUUID"]!=plan["childUUID"] or type(body["sequence"]) is not int or body["sequence"]<1
            or type(body["ticks"]) is not int or not 30<=body["ticks"]<=300
            or body["state"] not in ("gestating","mature","born","lost")
            or body["snapshotDigest"]!=digest(canonical(data))):
        raise ValueError("shared gestation progress receipt")
    from .shared_contract import hex64
    if type(body["version"]) is not int or not hex64(body["previousDigest"]):
        raise ValueError("shared gestation progress version or previous digest")
    require_inventory(data)
    child=plan["childUUID"];mother=plan["mother"]["uuid"];father=plan["father"]["uuid"]
    life=data["life"]
    if father in life["lineage"] or any(c["uuid"]==father for c in data["world"]["creatures"]):
        raise ValueError("shared gestation progress paternal ownership")
    state=body["state"];remaining=body["remaining"]
    reservation=held(data,child)
    if state in ("gestating","mature"):
        if (type(remaining) not in (int,float) or not math.isfinite(remaining)
                or (remaining<=0 if state=="gestating" else remaining!=0)
                or reservation is None or reservation["remaining_biological"]!=remaining
                or reservation["parents"]!=[mother,father] or reservation["carrier"]!=mother
                or reservation["count"]!=1 or child in life["lineage"]
                or not any(c["uuid"]==mother and c["brooding"] for c in data["world"]["creatures"])):
            raise ValueError("shared gestation progress reservation evidence")
        if reservation["sharedGestation"]["planDigest"]!=body["planDigest"]:
            raise ValueError("shared gestation progress reservation plan")
    else:
        if (state=="born" and (type(remaining) not in (int,float) or remaining!=0)
                or state=="lost" and remaining is not None):
            raise ValueError("shared gestation terminal remaining")
        from .shared_birth_outcome import project
        project(data,plan,state)
    return body


def advance(master,request,key,pins,repo,godot_bin,*,expected_sequence,ticks,confirm,require_policy=None):
    offline.require_confirmation(confirm)
    if type(expected_sequence) is not int or expected_sequence<0 or type(ticks) is not int or not 30<=ticks<=300:
        raise ValueError("shared gestation progress request")
    def operation(store,scope):
        if require_policy is not None: require_policy()
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path,_=parent.committed(store,scope,request,key,pins)
            if role!="mother": raise ValueError("shared gestation progress owner")
            root=store.db.execute("SELECT request,payload,receipt FROM "+fence.NATIVE_GESTATION_TABLE+" LIMIT 2").fetchall()
            if len(root)!=1 or root[0][0]!=request:
                raise ValueError("shared gestation missing native candidate")
            raw=root[0][1];initial=json.loads(root[0][2])
            proof=cap.verify("birth-native-gestation-v1",initial,plan["childOwner"],pins)
            candidate=settlement.private_read(path/"birth-maternal-candidate.json")
            if (settlement.private_read(path/"birth-native-gestation.json")!=initial or proof["request"]!=request
                    or proof["childUUID"]!=plan["childUUID"] or proof["candidateDigest"]!=cap.hash_value(candidate)
                    or proof["headDigest"]!=hash_snapshot(store.load()["data"]) or proof["snapshotDigest"]!=digest(raw)):
                raise ValueError("shared gestation initial anchor")
            data=json.loads(raw);require_inventory(data)
            # New initial checkpoints must agree with the SQLite payload and
            # legacy signed receipt; legacy complete rows remain readable.
            checkpoint_initial=path/parent.NATIVE_CHECKPOINT
            if checkpoint_initial.exists() or checkpoint_initial.is_symlink():
                retained=parent.read_native_checkpoint(checkpoint_initial)
                if retained!={"data":data,"receipt":initial} or parent.verify_native_initial(data,initial,plan,candidate,store.load(),pins)!=raw:
                    raise ValueError("shared gestation initial checkpoint mismatch")
            sequence=0;last=None
            exists=store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(TABLE,)).fetchone()
            if exists:
                rows=store.db.execute("SELECT request,payload,receipt FROM "+TABLE+" LIMIT 2").fetchall()
                if len(rows)!=1 or rows[0][0]!=request: raise ValueError("shared gestation progress record")
                data=json.loads(rows[0][1]);last=json.loads(rows[0][2])
                body=verify_record(data,last,plan,pins);sequence=body["sequence"]
            checkpoint=path/"birth-gestation-progress.json"
            if checkpoint.exists() or checkpoint.is_symlink():
                ext=read_external(checkpoint,plan,pins);eb=ext["receipt"]["body"]
                if eb["sequence"]==sequence+1:
                    # Recover the exact externally committed candidate after
                    # SQLite rollback; do not tick or debit again.
                    if eb["previousDigest"]!=digest(canonical(data)) or validate_step(data,ext["data"],plan,eb["ticks"])!=(eb["state"],eb["remaining"]):
                        raise ValueError("shared gestation pending transition")
                    data,last,sequence=ext["data"],ext["receipt"],eb["sequence"]
                elif eb["sequence"]!=sequence or ext["receipt"]!=last or ext["data"]!=data:
                    raise ValueError("shared gestation checkpoint rollback")
            elif sequence:
                raise ValueError("shared gestation checkpoint missing")
            def save(data,receipt):
                store.db.execute("CREATE TABLE IF NOT EXISTS "+TABLE+"(request TEXT PRIMARY KEY,payload BLOB NOT NULL,receipt BLOB NOT NULL)")
                store.db.execute("INSERT OR REPLACE INTO "+TABLE+" VALUES(?,?,?)",(request,canonical(data),canonical(receipt)))
            if last is not None and sequence==expected_sequence+1 and last["body"]["ticks"]==ticks:
                if require_policy is not None: require_policy()
                save(data,last);return last
            if sequence!=expected_sequence or (last is not None and last["body"]["state"] in ("born","lost")):
                raise ValueError("shared gestation sequence or terminal")
            if require_policy is not None: require_policy()
            after=run_engine(data,plan["childUUID"],ticks,repo,godot_bin)
            if require_policy is not None: require_policy()
            state,remaining=validate_step(data,after,plan,ticks)
            payload=canonical(after)
            value={"version":1,"request":request,"planDigest":cap.hash_value(plan),"childUUID":plan["childUUID"],
                   "sequence":sequence+1,"previousDigest":digest(canonical(data)),"snapshotDigest":digest(payload),
                   "ticks":ticks,"state":state,"remaining":remaining}
            receipt=cap.signed(DOMAIN,value,key)
            verify_record(after,receipt,plan,pins)
            encoded=canonical({"data":after,"receipt":receipt})
            if len(encoded)>MAX_BYTES+8192: raise ValueError("shared gestation checkpoint budget")
            if require_policy is not None: require_policy()
            release.atomic_private(checkpoint,encoded)
            save(after,receipt)
            return receipt
    return fence.with_stopped_active(master,operation)


def advance_batch(master,request,key,pins,repo,godot_bin,*,max_steps=8,ticks=300,confirm,require_policy=None):
    """Advance a committed maternal candidate in bounded native batches.

    Each step is an independently recoverable checkpoint; the service never
    holds a lock across the whole batch and never skips biological frames.
    Terminal outcomes stop immediately. Callers can resume with no manually
    managed sequence; this is still an isolated stopped-world executor.
    """
    offline.require_confirmation(confirm)
    if type(max_steps) is not int or not 1<=max_steps<=32 or type(ticks) is not int or not 30<=ticks<=300:
        raise ValueError("shared gestation batch budget")
    def opening(store,scope):
        with store.db:
            store.db.execute("BEGIN")
            plan,role,path,_=parent.committed(store,scope,request,key,pins)
            if role!="mother":
                raise ValueError("shared gestation batch owner")
            row=None
            if store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(TABLE,)).fetchone():
                rows=store.db.execute("SELECT request,payload,receipt FROM "+TABLE+" LIMIT 2").fetchall()
                if len(rows)!=1 or rows[0][0]!=request:
                    raise ValueError("shared gestation batch record")
                row=rows[0]
            local=json.loads(row[2]) if row else None
            data=json.loads(row[1]) if row else None
            seq=verify_record(data,local,plan,pins)["sequence"] if row else 0
            checkpoint=path/"birth-gestation-progress.json"
            if checkpoint.exists() or checkpoint.is_symlink():
                ext=read_external(checkpoint,plan,pins)
                eb=ext["receipt"]["body"]
                if eb["sequence"]==seq+1:
                    # advance verifies the exact previous payload and replays
                    # the pending durable step using its original tick count.
                    return seq,eb["ticks"],None
                if eb["sequence"]!=seq or ext["receipt"]!=local or ext["data"]!=data:
                    raise ValueError("shared gestation batch checkpoint mismatch")
            elif seq:
                raise ValueError("shared gestation batch checkpoint missing")
            terminal=local if local and local["body"]["state"] in ("born","lost") else None
            return seq,ticks,terminal
    last=None
    for _ in range(max_steps):
        if require_policy is not None: require_policy()
        seq,step_ticks,terminal=fence.with_stopped_active(master,opening)
        if terminal is not None:
            return terminal
        last=advance(master,request,key,pins,repo,godot_bin,expected_sequence=seq,ticks=step_ticks,confirm=confirm,
                     **({"require_policy":require_policy} if require_policy is not None else {}))
        if last["body"]["state"] in ("born","lost"):
            return last
    return last
