"""SQLite world snapshots, durable transactions and offline maintenance.

Only the aquarium process writes live snapshots; stop it before restore/reset.
"""
import argparse
import hashlib
import fcntl
import json
import math
import os
import sqlite3
import sys
import time
import uuid
from pathlib import Path
from .neonpack import canonical, strict_json, atomic_json
from .life_contract import validate_life_extensions, validate_life_summary

from . import capacity_contract as capacity, shared_world_fence, shared_core3
from . import background_events, snapshot_delta, cognition_contract, adaptation_contract, evolution_contract, observe_growth

SCHEMA=2
MAX_BYTES=16*1024*1024
RETAIN=3

def validate_tree(value,depth=0):
    if depth>48: raise ValueError("snapshot nesting")
    if isinstance(value,float) and not math.isfinite(value):
        raise ValueError("nonfinite snapshot number")
    if isinstance(value,dict):
        if "$vec2" in value:
            v=value["$vec2"]
            if len(value)!=1 or not isinstance(v,list) or len(v)!=2 or any(type(n) not in (int,float) or abs(n)>1e12 for n in v):
                raise ValueError("invalid vector")
        for child in value.values(): validate_tree(child,depth+1)
    elif isinstance(value,list):
        for child in value: validate_tree(child,depth+1)

def numeric(value,lo=None,hi=None):
    return type(value) in (int,float) and math.isfinite(value) and (lo is None or value>=lo) and (hi is None or value<=hi)

def validate_full_world(w,l,e,t):
    # Actual engine snapshots carry RNG state; minimal historical diagnostic
    # fixtures without it retain the legacy envelope validation.
    if "rng" not in w and "rng" not in l: return
    required={
        "world":("creatures","foods","elapsed","consumed","next_id","installed_specs","current","rng"),
        "life":("clock","accumulator","mode","time_scale","breeding_enabled","genetics_enabled","natural_death","mutation_rate","pairs","broods","lineage","births","deaths","mutations","events","rng"),
        "ecology":("clock","accumulator","water_accumulator","social_accumulator","hunt_cooldown","hunt_targets","pack_targets","guard_targets","detritus","oxygen","quality","nutrients","temperature","salinity","aeration","light","captures","cooperative_captures","scavenged","symbioses","predation_enabled","lethal_predation","territory_enabled","symbiosis_enabled","environment_enabled"),
        "territory":("sites","contests","cooldowns","retreats","clock","clashes","takeovers")}
    for name,obj in (("world",w),("life",l),("ecology",e),("territory",t)):
        if not set(required[name])<=set(obj): raise ValueError("incomplete "+name)
    if l["mode"] not in ("view","pet","natural") or not numeric(l["time_scale"],1,365) or l["time_scale"]!=int(l["time_scale"]):
        raise ValueError("life policy")
    if not numeric(l["accumulator"],0) or l["accumulator"]>=1 or not numeric(l.get("age_credit",l["accumulator"]),0,l["accumulator"]*365+1e-6):
        raise ValueError("age accumulator")
    if not numeric(l.get("reproduction_credit",0),0,l["accumulator"]*30+1e-6):
        raise ValueError("reproduction accumulator")
    for name in ("oxygen","quality","nutrients"):
        if not numeric(e[name],0,100): raise ValueError("water parameter "+name)
    def vector(value):
        return isinstance(value,dict) and set(value)=={"$vec2"} and isinstance(value["$vec2"],list) and len(value["$vec2"])==2 and all(numeric(n,-1e12,1e12) for n in value["$vec2"])
    if not vector(w["current"]) or not isinstance(w["installed_specs"],dict): raise ValueError("world fields")
    for row in l["lineage"].values():
        if not isinstance(row,dict) or not isinstance(row.get("parents"),list) or not isinstance(row.get("children"),list):
            raise ValueError("lineage row")
    live_ids=set()
    for c in w["creatures"]:
        if not isinstance(c,dict) or not isinstance(c.get("spec"),dict) or not isinstance(c.get("genome"),dict) or not isinstance(c.get("personality"),dict) or not isinstance(c.get("parents"),list):
            raise ValueError("creature fields")
        for name in ("pos","vel"):
            if not vector(c.get(name)): raise ValueError("creature vector")
        for name in ("health","energy","satiety","stress"):
            if not numeric(c.get(name),0,100): raise ValueError("creature condition")
        if not numeric(c.get("age_seconds"),0) or not numeric(c.get("id"),1) or c["id"]!=int(c["id"]) or c["id"] in live_ids:
            raise ValueError("creature id or age")
        live_ids.add(c["id"])
        spec=c["spec"]
        if not isinstance(spec.get("id"),str) or not isinstance(spec.get("shape"),str) or not isinstance(spec.get("food"),list) or not isinstance(spec.get("school"),bool):
            raise ValueError("creature spec")
        if not all(numeric(c["genome"].get(k)) for k in ("hue","size","speed","boldness")):
            raise ValueError("genome")
    if not numeric(w["next_id"],1) or w["next_id"]!=int(w["next_id"]) or (live_ids and w["next_id"]<=max(live_ids)):
        raise ValueError("next creature id")
    for food in w["foods"]:
        if not isinstance(food,dict) or not vector(food.get("pos")) or not numeric(food.get("age"),0) or not numeric(food.get("speed"),0) or not isinstance(food.get("used"),bool):
            raise ValueError("food fields")
    def breeding_origin(row,parents):
        if "sharedBreedingOrigin" not in row: return
        origin=row["sharedBreedingOrigin"]
        if (not isinstance(origin,dict) or set(origin)!={"request","mother","father"}
                or len(parents)!=2 or parents[0]==parents[1]
                or [origin["mother"],origin["father"]]!=parents
                or not isinstance(origin["request"],str) or len(origin["request"])!=64
                or any(c not in "0123456789abcdef" for c in origin["request"])
                or "sharedGestation" in row):
            raise ValueError("shared breeding origin")
    for pair in l["pairs"]:
        if not isinstance(pair,dict) or not all(isinstance(pair.get(k),str) and pair[k] in l["lineage"] for k in ("a","b")) or pair["a"]==pair["b"]:
            raise ValueError("pair identity")
        breeding_origin(pair,[pair["a"],pair["b"]])
    for brood in l["broods"]:
        if not isinstance(brood,dict) or not isinstance(brood.get("parents"),list) or not brood["parents"] or not all(isinstance(x,str) and x in l["lineage"] for x in brood["parents"]) or not isinstance(brood.get("spec"),dict) or not vector(brood.get("pos")):
            raise ValueError("brood identity")
        breeding_origin(brood,brood["parents"])

def validate(data):
    validate_tree(data)
    if not isinstance(data,dict) or data.get("schemaVersion")!=1:
        raise ValueError("snapshot schema")
    for k in ("world","life","ecology","territory","social","scene"):
        if not isinstance(data.get(k),dict):
            raise ValueError("missing "+k)
    w,l,e,t,s=(data[k] for k in ("world","life","ecology","territory","social"))
    # A persisted world profile wins over this process environment. This is
    # important when a save created at 200/300/etc. is opened on a Pi whose
    # supervisor is still using the release-safe default.
    resident_limit=capacity.world_limit(data)
    for obj,key,limit,kind in ((w,"creatures",resident_limit,list),(w,"foods",capacity.RELEASE_FOOD,list),(l,"lineage",capacity.LINEAGE,dict),(l,"events",512,list),(l,"pairs",resident_limit,list),(l,"broods",resident_limit,list),(e,"detritus",96,list),(t,"sites",64,list),(s,"relations",768,dict)):
        value=obj.get(key)
        if not isinstance(value,kind) or len(value)>limit:
            raise ValueError("invalid "+key)
    validate_full_world(w,l,e,t)
    cognition_contract.validate(data.get("cognition"),w,e)
    adaptation_contract.validate(data.get("adaptation"),w,resident_limit)
    evolution_contract.validate(w,l)
    regional=data.get("regionalEnvironment")
    if isinstance(regional,dict) and "sharedBoundaryBudget" in regional:
        from .shared_boundary_flux import validate_snapshot_budget
        validate_snapshot_budget(data)
    if "commitJournal" in data:
        journal=data["commitJournal"]
        if not isinstance(journal,dict) or not isinstance(journal.get("session"),str) or not 1<=len(journal["session"])<=128 or type(journal.get("revision")) is not int or not 0<=journal["revision"]<2**63:
            raise ValueError("commit journal identity")
        if not isinstance(journal.get("fields"),list) or not 1<=len(journal["fields"])<=64 or any(type(n) is not int or not 0<=n<2**63 for n in journal["fields"]):
            raise ValueError("commit journal fields")
        if "cursor" in journal and (not isinstance(journal["cursor"],list) or len(journal["cursor"])!=3 or any(type(n) is not int or not -1<=n<2**63 for n in journal["cursor"])):
            raise ValueError("commit journal cursor")
    if "regionLayout" in w:
        from .region_contract import valid_layout
        if not valid_layout(w["regionLayout"]):
            raise ValueError("region layout")
    if "regionRuntime" in w:
        from .region_contract import valid_runtime
        if not valid_runtime(w["regionRuntime"]):
            raise ValueError("region runtime")
    for obj in (w,l):
        if "rng" in obj and (not isinstance(obj["rng"],str) or not obj["rng"].lstrip("-").isdigit() or len(obj["rng"])>20 or not -(2**63)<=int(obj["rng"])<2**63):
            raise ValueError("invalid rng")
    rev=w.get("population_revision",0)
    if type(rev) is not int or not 0<=rev<=2147483646:
        raise ValueError("population revision")
    receipts=w.get("population_receipts",{})
    if not isinstance(receipts,dict) or len(receipts)>32:
        raise ValueError("population receipts")
    for request,entry in receipts.items():
        if not isinstance(request,str) or len(request)!=36 or not isinstance(entry,dict) or not isinstance(entry.get("fingerprint"),dict) or not isinstance(entry.get("reply"),dict):
            raise ValueError("population receipt")
        fp,reply=entry["fingerprint"],entry["reply"]
        old,new=fp.get("revision"),reply.get("revision")
        if not numeric(old,0,2147483645) or old!=int(old) or not numeric(new,1,2147483646) or new!=old+1 or new>rev or reply.get("ok") is not True:
            raise ValueError("population receipt revision")
        if fp.get("op")=="population_expand":
            additions=fp.get("additions")
            affected=reply.get("affected")
            if not isinstance(additions,dict) or not 1<=len(additions)<=12 or any(not isinstance(k,str) or not 1<=len(k)<=48 or type(v) is not int or not 1<=v<=12 for k,v in additions.items()) or sum(additions.values())>12:
                raise ValueError("expansion receipt additions")
            if not isinstance(affected,list) or len(affected)!=sum(additions.values()) or any(not isinstance(uid,str) or len(uid)!=36 for uid in affected) or len(set(affected))!=len(affected):
                raise ValueError("expansion receipt identities")
        if "worldId" in fp or "worldEpoch" in fp or "ownerHash" in fp:
            if not isinstance(fp.get("worldId"),str) or not numeric(fp.get("worldEpoch"),0,2147483646) or fp["worldEpoch"]!=int(fp["worldEpoch"]) or not isinstance(fp.get("ownerHash"),str) or len(fp["ownerHash"])!=64 or any(ch not in "0123456789abcdef" for ch in fp["ownerHash"]):
                raise ValueError("population receipt scope")
    summaries=w.get("lifeSummaries",{})
    if not isinstance(summaries,dict) or len(summaries)>resident_limit:
        raise ValueError("life summary")
    for row in summaries.values(): validate_life_summary(row)
    if w.get("habitat_policy","strict") not in ("strict","free","fantasy"):
        raise ValueError("habitat policy")
    for row in l["lineage"].values(): validate_life_extensions(row)
    if sum(row.get("favorite") is True for row in l["lineage"].values())>capacity.FAVORITES:
        raise ValueError("favorite capacity")
    for c in w["creatures"]:
        if not isinstance(c,dict):
            raise ValueError("creature")
        validate_life_extensions(c)
        offset=c.get("thermal_acclimation",0.0)
        if type(offset) not in (int,float) or abs(offset)>1.5 or not math.isfinite(offset):
            raise ValueError("thermal acclimation")
    ids=[c.get("uuid") for c in w["creatures"]]
    if any(not isinstance(uid,str) or len(uid)!=36 or uid not in l["lineage"] for uid in ids) or len(set(ids))!=len(ids):
        raise ValueError("invalid creature identity")
    if not set(summaries)<=set(ids): raise ValueError("stale life summary identity")
    if any(not isinstance(x,dict) or type(x.get("count")) not in (int,float) or x["count"]<1 or x["count"]!=int(x["count"]) for x in l["pairs"]+l["broods"]):
        raise ValueError("invalid brood reservation")
    reserved=sum(x["count"] for x in l["pairs"]+l["broods"])
    if reserved<0 or len(ids)+reserved>resident_limit or len(l["lineage"])+reserved>capacity.LINEAGE:
        raise ValueError("reserved capacity")
    candidates=data.get("archiveCandidates",[])
    if not isinstance(candidates,list) or len(candidates)>256 or any(not isinstance(uid,str) or uid in ids or uid not in l["lineage"] or (l["lineage"][uid].get("death_at") is None and l["lineage"][uid].get("removed_at") is None) for uid in candidates):
        raise ValueError("archive candidates")
    if len(set(candidates))!=len(candidates) or any(uid in brood.get("parents",[]) for uid in candidates for brood in l["broods"]):
        raise ValueError("archive reservation")
    raw=canonical(data)
    if len(raw)>MAX_BYTES:
        raise ValueError("snapshot too large")
    return raw

class WorldStore:
    def __init__(self,root,readonly=False):
        self.root=Path(root)
        self.path=self.root/"world.sqlite3"
        if readonly:
            self.db=sqlite3.connect(self.path.resolve().as_uri()+"?mode=ro",uri=True,timeout=.08)
            from .sqlite_budget import configure
            configure(self.db,readonly=True)
            return
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.db=sqlite3.connect(self.path,timeout=5)
        try:
            from .sqlite_budget import configure
            configure(self.db)
            self.migrate()
        except Exception:
            self.db.close()
            raise
    def migrate(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            version=self.db.execute("PRAGMA user_version").fetchone()[0]
            if version>SCHEMA:
                raise ValueError("database newer than engine")
            if version==0:
                self.db.execute("CREATE TABLE snapshots(id INTEGER PRIMARY KEY AUTOINCREMENT, saved_at REAL NOT NULL, payload BLOB NOT NULL, digest TEXT NOT NULL)")
                version=1
            if version==1:
                self.db.execute("CREATE TABLE IF NOT EXISTS metadata(key TEXT PRIMARY KEY,value TEXT NOT NULL)")
                version=2
            self.db.execute("CREATE TABLE IF NOT EXISTS lineage_archive(epoch TEXT NOT NULL, uuid TEXT NOT NULL, snapshot_id INTEGER NOT NULL, payload BLOB NOT NULL, digest TEXT NOT NULL, PRIMARY KEY(epoch,uuid))")
            background_events.create(self.db)
            observe_growth.create(self.db)
            snapshot_delta.create(self.db)
            # CORE3 is additive and lives in the same SQLite file so the
            # execution receipt and the official snapshot share one commit.
            shared_core3.create(self.db)
            self.db.execute("PRAGMA user_version="+str(version))
    def close(self):
        self.db.close()
    def save(self,data,now=None,archive_source=None,initial=False,recovery=None,expected_head=None,_shared_replay=False,_v2_event=None,_v2_replay=False,_core3=None):
        now=time.time() if now is None else now
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            candidate=None
            delta_audit=os.getenv("NEONOCEAN_BACKGROUND_DELTA_AUDIT")=="1"
            from . import shared_v2_store as v2
            v2_body=None;v2_candidate=None
            if v2.present(self.root):
                if _shared_replay: raise ValueError("v2 cannot replay v1")
                released=None
                if _v2_replay:
                    v2_body,v2_candidate=v2.guard(self.root,self.db,replay=True)
                    if v2_candidate is None or data!=v2_candidate["data"] or now!=v2_candidate["now"] or expected_head!=v2_candidate["previous"]["head"] or _v2_event!=v2_candidate["event"]:
                        raise ValueError("v2 exact pending save required")
                    delta_audit=v2_candidate["deltaAudit"]
                else: v2_body=v2.guard(self.root,self.db)
                if expected_head is None or initial or recovery is not None or archive_source is not None or self.load()["recovered"]:
                    raise ValueError("v2 requires current fenced save")
                # Compact only terminal resource groups inside this same CAS transaction.
                from . import shared_resource_archive as resource_archive
                resource_archive.compact(self.db,v2.TABLE)
                resource_archive.compact_residents(self.db,v2.TABLE,self.root)
                resource_archive.compact_contacts(self.db,v2.TABLE,now=now)
                v2.validate_save(self.db,data,_v2_event)
            elif _v2_event is not None or _v2_replay:
                raise ValueError("v2 enrollment required")
            elif _shared_replay:
                from .shared_independent_release import guard
                released,candidate=guard(self.root,self.db,replay=True)
                if candidate is None or data!=candidate["data"] or now!=candidate["now"] or expected_head!=candidate["previous"]:
                    raise ValueError("shared release exact pending save required")
                delta_audit=candidate["deltaAudit"]
            else:
                released=shared_world_fence.engine_guard(self.root,self.db)
            if released is not None:
                if expected_head is None or initial or recovery is not None or archive_source is not None:
                    raise ValueError("shared independent release forbids branch restore")
                from .shared_independent_release import no_resurrection
                no_resurrection(data,released)
                if self.load()["recovered"]:
                    raise ValueError("shared independent release requires current head")
            if archive_source is not None and archive_source[0] is not self.db:
                shared_world_fence.require_unreserved(archive_source[0])
            data=dict(data)
            if expected_head is not None:
                if type(expected_head) is not int or expected_head<=0 or initial or recovery is not None or archive_source is not None:
                    raise ValueError("invalid fenced save")
                current=self.load()
                if not current or current["snapshotId"]!=expected_head or current["headSnapshotId"]!=expected_head:
                    raise ValueError("fenced snapshot head changed or invalid")
            core3_record=None
            if _v2_event is not None:
                if _core3 is None:
                    # Direct V2 callers that predate the frame controller
                    # still receive the same durable execution boundary.
                    _core3=shared_core3.make_envelope(_v2_event,expected_head,request_digest=_v2_event.get("id"))
                if _core3.get("id")!=_v2_event.get("id"):
                    raise ValueError("core3 event binding")
                current_for_core3=self.load()
                current_head=current_for_core3["snapshotId"] if current_for_core3 else 0
                core3_record=shared_core3.prepare_in_transaction(self.db,_core3,current_head=current_head,now=now)
            if recovery is not None:
                head,source=recovery
                if self.db.execute("SELECT MAX(id) FROM snapshots").fetchone()[0]!=head:
                    raise ValueError("recovery head changed")
                chosen=self.load(before=source+1)
                if not chosen or chosen["snapshotId"]!=source or chosen["headSnapshotId"]!=head or chosen["data"]!=data:
                    raise ValueError("recovery source changed")
            if initial:
                if self.db.execute("SELECT 1 FROM snapshots LIMIT 1").fetchone():
                    raise ValueError("initial world already exists")
                # Compare the immutable owner-confirmed request and population
                # inside the same transaction as the first snapshot.
                from .bootstrap import Bootstrap, config_valid
                pending=Bootstrap(self.root).pending()
                record=data.get("bootstrap")
                if not pending or not isinstance(record,dict) or {k:v for k,v in record.items() if k not in ("seedSpecies","initialCount","runtimeCapacity")}!=pending:
                    raise ValueError("initial world does not match request")
                seed=config_valid(pending["config"])["seedPopulation"]
                if not seed or ("initialCount" in record and (type(record["initialCount"]) is not int or record["initialCount"]!=sum(seed.values()))) or ("initialCount" in pending["config"] and record.get("initialCount")!=pending["config"]["initialCount"]):
                    raise ValueError("initial count mismatch")
                from collections import Counter
                if Counter(c["spec"]["id"] for c in data["world"]["creatures"])!=Counter(seed) or sorted(record.get("seedSpecies",[]))!=sorted(seed):
                    raise ValueError("initial population mismatch")
                if data["life"]["mode"]!=pending["config"]["mode"] or data["life"]["time_scale"]!=pending["config"]["timeScale"]:
                    raise ValueError("initial life policy mismatch")
            if archive_source is None and "archiveCandidates" in data:
                previous=self.load()
                if previous and previous["snapshotId"]!=previous["headSnapshotId"]:
                    archive_source=(self.db,previous["data"].get("archiveEpoch"),previous["snapshotId"])
            row=self.db.execute("SELECT value FROM metadata WHERE key='archive_epoch'").fetchone()
            epoch=uuid.uuid4().hex if archive_source is not None or not row else row[0]
            replay_candidate=candidate if candidate is not None else v2_candidate
            if replay_candidate is not None and not row and "archiveCandidates" in data:
                epoch=replay_candidate["data"]["archiveEpoch"]
            if "archiveCandidates" in data or archive_source is not None:
                data["archiveEpoch"]=epoch
                self.db.execute("INSERT OR REPLACE INTO metadata VALUES('archive_epoch',?)",(epoch,))
            base=None if not delta_audit or initial or recovery is not None or archive_source is not None else self.db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC LIMIT 1").fetchone()
            raw=validate(data)
            digest=hashlib.sha256(raw).hexdigest()
            cur=self.db.execute("INSERT INTO snapshots(saved_at,payload,digest) VALUES(?,?,?)",(now,raw,digest))
            sid=cur.lastrowid
            if delta_audit:
                snapshot_delta.append(self.db,base,sid,raw,digest)
            if archive_source is not None and archive_source[0] is not self.db:
                background_events.restore_history(self.db,archive_source[0],archive_source[2],sid)
            branch_source=recovery[1] if recovery is not None else archive_source[2] if archive_source is not None and archive_source[0] is self.db else None
            background_events.append(self.db,data,sid,recovery_source=branch_source,
                                     recorded_at=now if archive_source is None and recovery is None else None)
            # Derived samples are committed with the official snapshot. On a
            # branch change, discard the old projection rather than mix histories.
            if archive_source is not None or recovery is not None:
                observe_growth.clear(self.db)
            observe_growth.append(self.db,data,sid,now)
            if archive_source is not None:
                source,old_epoch,old_sid=archive_source
                if old_epoch and source.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lineage_archive'").fetchone():
                    for uid,payload,digest in source.execute("SELECT uuid,payload,digest FROM lineage_archive WHERE epoch=? AND snapshot_id<=?",(old_epoch,old_sid)):
                        if hashlib.sha256(payload).hexdigest()!=digest:
                            raise ValueError("archive digest mismatch")
                        self.db.execute("INSERT INTO lineage_archive VALUES(?,?,?,?,?)",(epoch,uid,sid,payload,digest))
            for uid in data.get("archiveCandidates",[]):
                payload=canonical(data["life"]["lineage"][uid])
                self.db.execute("INSERT INTO lineage_archive VALUES(?,?,?,?,?) ON CONFLICT(epoch,uuid) DO UPDATE SET payload=excluded.payload,digest=excluded.digest,snapshot_id=MIN(lineage_archive.snapshot_id,excluded.snapshot_id)",(epoch,uid,sid,payload,hashlib.sha256(payload).hexdigest()))
            if released is None:
                self.db.execute("DELETE FROM snapshots WHERE id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT ?)",(RETAIN,))
            else:
                # Keep the exact externally signed terminal anchor even
                # after ordinary bounded snapshot retention has advanced.
                self.db.execute("DELETE FROM snapshots WHERE id<>? AND id NOT IN (SELECT id FROM snapshots ORDER BY id DESC LIMIT ?)",(released["head"],RETAIN))
            snapshot_delta.prune(self.db)
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES('last_snapshot',?)",(str(sid),))
            if recovery is not None:
                self.db.execute("INSERT OR REPLACE INTO metadata VALUES('recovery_floor',?)",(str(sid),))
                self.db.execute("INSERT OR REPLACE INTO metadata VALUES('renderer_recovery',?)",(json.dumps({"from":recovery[1],"head":recovery[0],"promoted":sid},sort_keys=True),))
            if v2_body is not None:
                v2.append(self.db,_v2_event,sid,data,now)
                v2.advance(self.root,self.db,expected_head,sid,digest,raw,now,delta_audit,_v2_event,v2_candidate)
            if core3_record is not None:
                shared_core3.commit_in_transaction(self.db,core3_record["id"],sid,digest,now=now)
            if released is not None:
                from .shared_independent_release import advance_checkpoint
                if candidate is not None:
                    if sid!=candidate["head"] or digest!=candidate["digest"]:
                        raise ValueError("shared release exact replay head mismatch")
                    from .shared_independent_release import guard
                    guard(self.root,self.db)
                else:
                    advance_checkpoint(self.root,self.db,released,expected_head,sid,digest,raw,now,delta_audit)
        return sid
    def archived_lineage(self,uid,data,snapshot_id):
        epoch=data.get("archiveEpoch")
        if not isinstance(epoch,str) or not self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='lineage_archive'").fetchone():
            return None
        row=self.db.execute("SELECT payload,digest FROM lineage_archive WHERE epoch=? AND uuid=? AND snapshot_id<=?",(epoch,uid,snapshot_id)).fetchone()
        if row is None or hashlib.sha256(row[0]).hexdigest()!=row[1]:
            return None
        return strict_json(row[0])
    def automatic_backup(self):
        last=self.db.execute("SELECT value FROM metadata WHERE key='last_backup'").fetchone()
        now=time.time()
        if last and now-float(last[0])<900:
            return
        directory=self.root/"backups"
        directory.mkdir(exist_ok=True,mode=0o700)
        self.backup(directory/("auto-"+str(time.time_ns())+".sqlite3"))
        with self.db:
            self.db.execute("INSERT OR REPLACE INTO metadata VALUES('last_backup',?)",(str(now),))
        for old in sorted(directory.glob("auto-*.sqlite3"),reverse=True)[3:]:
            old.unlink()
    def load(self,before=None):
        # Never cross a migration or prior recovery boundary.
        metadata=self.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='metadata'").fetchone()
        floors=self.db.execute("SELECT value FROM metadata WHERE key IN ('migration_floor','recovery_floor')").fetchall() if metadata else []
        floor=max((int(row[0]) for row in floors),default=0)
        rows=self.db.execute("SELECT id,saved_at,payload,digest FROM snapshots WHERE id>=? ORDER BY id DESC LIMIT ?",(floor,RETAIN)).fetchall()
        if floor and not rows: raise ValueError("snapshot recovery floor missing")
        if not rows: return {}
        head=rows[0][0]
        recovery=self.db.execute("SELECT value FROM metadata WHERE key='renderer_recovery'").fetchone() if metadata else None
        record=json.loads(recovery[0]) if recovery else None
        if record is not None and (not isinstance(record,dict) or set(record)!={"from","head","promoted"} or any(type(n) is not int for n in record.values()) or not 0<record["from"]<record["head"]<record["promoted"]<=head):
            raise ValueError("invalid recovery history")
        promoted=record["promoted"] if record else None
        for sid,stamp,raw,digest in rows:
            if before is not None and sid>=before: continue
            try:
                if len(raw)>MAX_BYTES or hashlib.sha256(raw).hexdigest()!=digest:
                    continue
                data=strict_json(raw)
                validate(data)
                if data.get("archiveCandidates") and any(self.archived_lineage(uid,data,sid)!=data["life"]["lineage"][uid] for uid in data["archiveCandidates"]):
                    data["archiveCandidates"]=[]
                return {"snapshotId":sid,"headSnapshotId":head,"savedAt":stamp,"recovered":sid!=head or sid==promoted,"rendererRecovery":record,"data":data}
            except (ValueError,TypeError,KeyError,AttributeError,OverflowError):
                continue
        raise ValueError("no valid retained snapshot; refusing to overwrite")

    def exact_head_repair_candidate(self,expected_head):
        """Read-only preflight, never repair a digest or cross a history floor."""
        if type(expected_head) is not int or expected_head<=0:
            raise ValueError("invalid repair head")
        head=self.db.execute("SELECT MAX(id) FROM snapshots").fetchone()[0]
        if head!=expected_head: raise ValueError("repair head changed")
        floors=self.db.execute("SELECT value FROM metadata WHERE key IN ('migration_floor','recovery_floor')").fetchall()
        floor=max((int(r[0]) for r in floors),default=0)
        original,digest=self.db.execute("SELECT payload,digest FROM snapshots WHERE id=?",(head,)).fetchone()
        if not isinstance(original,bytes) or hashlib.sha256(original).hexdigest()==digest:
            raise ValueError("head payload already intact or invalid type")
        raw=snapshot_delta.reconstruct(self.db,head,floor)
        data=strict_json(raw)
        if validate(data)!=raw:
            raise ValueError("reconstructed snapshot is not canonical")
        if data.get("archiveCandidates") and any(self.archived_lineage(uid,data,head)!=data["life"]["lineage"][uid] for uid in data["archiveCandidates"]):
            raise ValueError("reconstructed archive mismatch")
        if hashlib.sha256(raw).hexdigest()!=digest: raise ValueError("repair digest mismatch")
        return raw,digest

    def repair_head_payload(self,expected_head):
        """Exact repair under caller's exclusive engine lock; no history rollback."""
        release=os.getenv("NEONOCEAN_RELEASE_ROOT")
        if release and (Path(release)/"trial.json").exists():
            raise ValueError("repair forbidden during software trial")
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            shared_world_fence.require_unsealed(self.root)
            shared_world_fence.require_unreserved(self.db)
            raw,digest=self.exact_head_repair_candidate(expected_head)
            self.db.execute("UPDATE snapshots SET payload=? WHERE id=? AND digest=?",(raw,expected_head,digest))
            if self.load()["snapshotId"]!=expected_head: raise ValueError("repair validation failed")
        return expected_head

    def promote_renderer_candidate(self,head,source,approved=False):
        if type(head) is not int or type(source) is not int or not 0<source<head:
            raise ValueError("invalid recovery identity")
        release=os.getenv("NEONOCEAN_RELEASE_ROOT")
        if release and (Path(release)/"trial.json").exists():
            raise ValueError("snapshot recovery forbidden during software trial")
        latest=self.load()
        selected=self.load(before=source+1)
        if latest["headSnapshotId"]!=head or selected["headSnapshotId"]!=head or selected["snapshotId"]!=source:
            raise ValueError("recovery head or candidate changed")
        # Never silently discard acknowledged writes or changed living identities.
        def identity(data):
            world=data["world"]
            return (data.get("bootstrap",{}),world.get("population_revision",0),
                    world.get("population_receipts",{}),world.get("habitat_policy","strict"),
                    sorted(c["uuid"] for c in world["creatures"]))
        safe=latest["snapshotId"]==head and identity(latest["data"])==identity(selected["data"])
        if not safe and not approved:
            raise ValueError("recovery may roll back acknowledged changes; local approval required")
        backup=Path(self.backup(self.root/"backups"/("before-renderer-recovery-"+str(time.time_ns())+".sqlite3")))
        with backup.open("rb") as f: os.fsync(f.fileno())
        from .neonpack import sync_dir
        sync_dir(backup.parent)
        sync_dir(self.root)
        self.save(selected["data"],now=selected["savedAt"],
                  archive_source=(self.db,selected["data"].get("archiveEpoch"),source),
                  recovery=(head,source))
        return self.load()

    def backup(self,dest):
        dest=Path(dest)
        if dest.exists():
            raise ValueError("backup already exists")
        dest.parent.mkdir(parents=True,exist_ok=True)
        with sqlite3.connect(dest) as target:
            self.db.backup(target)
        os.chmod(dest,0o600)
        return str(dest)
    def restore(self,source):
        shared_world_fence.require_unsealed(self.root)
        shared_world_fence.require_unreserved(self.db)
        if self.db.execute("SELECT 1 FROM metadata WHERE key='migration_floor'").fetchone():
            raise ValueError("coordinated multi-world recovery required after migration")
        source=Path(source).resolve()
        if source==self.path.resolve():
            raise ValueError("backup must differ from live database")
        # Restore sources are completed, offline SQLite backups. Marking the
        # source immutable keeps validation strictly read-only and avoids
        # SQLite attempting lock/journal side files on restricted media.
        with sqlite3.connect(source.as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            shared_world_fence.require_unreserved(db)
            # Restore can run against a large historical database.  Keep only
            # one candidate payload in memory at a time; the previous
            # fetchall() multiplied peak memory by the number of snapshots and
            # made the 512 MiB target needlessly fragile.
            cursor=db.execute("SELECT id,payload,digest FROM snapshots ORDER BY id DESC")
            while True:
                row=cursor.fetchone()
                if row is None:
                    break
                sid,raw,digest=row
                if isinstance(raw,(bytes,bytearray,memoryview)) and len(raw)<=MAX_BYTES and hashlib.sha256(bytes(raw)).hexdigest()==digest:
                    data=strict_json(bytes(raw))
                    validate(data)
                    return self.save(data,archive_source=(db,data.get("archiveEpoch"),sid))
        raise ValueError("no valid backup snapshot")
    def reset(self):
        with self.db:
            self.db.execute("BEGIN IMMEDIATE")
            shared_world_fence.require_unsealed(self.root)
            shared_world_fence.require_unreserved(self.db)
            if self.db.execute("SELECT 1 FROM metadata WHERE key='migration_floor'").fetchone():
                raise ValueError("coordinated multi-world reset required after migration")
            self.db.execute("DELETE FROM snapshots")
            self.db.execute("DELETE FROM lineage_archive")
            self.db.execute("DELETE FROM background_event_outbox")
            observe_growth.clear(self.db)
            background_events.rotate(self.db)
            self.db.execute("DELETE FROM snapshot_deltas")
            shared_core3.clear(self.db)
            self.db.execute("DELETE FROM metadata")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",required=True)
    sub=p.add_subparsers(dest="op",required=True)
    for op in ("save","initialize","load","backup","restore","promote-renderer"):
        q=sub.add_parser(op)
        q.add_argument("file")
        if op=="load":
            q.add_argument("--before",type=int)
        if op=="save":
            q.add_argument("--expected-head",type=int)
            q.add_argument("--receipt")
        if op=="promote-renderer":
            q.add_argument("--head",type=int,required=True)
            q.add_argument("--snapshot",type=int,required=True)
        if op=="restore":
            q.add_argument("--confirm-stopped",action="store_true",required=True)
    q=sub.add_parser("repair-head")
    q.add_argument("--head",type=int,required=True)
    q.add_argument("--confirm-stopped",action="store_true",required=True)
    q=sub.add_parser("reset")
    q.add_argument("--confirm-stopped",action="store_true",required=True)
    q.add_argument("--confirm",choices=["DELETE_WORLD"],required=True)
    args=p.parse_args()
    lock=None
    if args.op in ("restore","reset","repair-head"):
        root=Path(args.root).resolve()
        if (root/"worlds-v1.json").exists() or (root.name=="world" and root.parent.parent.name=="instances" and (root.parent.parent.parent/"worlds-v1.json").exists()):
            raise ValueError("managed world requires coordinated recovery into a new master root")
        root.mkdir(parents=True,exist_ok=True,mode=0o700)
        lock=(root/"engine.lock").open("a")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    store=WorldStore(args.root)
    try:
        if args.op in ("save","initialize"):
            path=Path(args.file)
            if path.stat().st_size>MAX_BYTES:
                raise ValueError("snapshot too large")
            expected=getattr(args,"expected_head",None)
            receipt=getattr(args,"receipt",None)
            if (expected is None)!=(receipt is None): raise ValueError("fenced save receipt required")
            if receipt is not None and Path(receipt).resolve()!=store.root.resolve()/"pending-receipt.json":
                raise ValueError("invalid fenced receipt path")
            sid=store.save(strict_json(path.read_bytes()),initial=args.op=="initialize",expected_head=expected)
            if receipt is not None: atomic_json(Path(receipt),{"version":1,"base":expected,"snapshotId":sid})
            print(sid)
            try:
                store.automatic_backup()
            except (OSError,sqlite3.Error,ValueError) as exc:
                print("automatic backup failed: "+str(exc),file=sys.stderr)
        elif args.op=="load":
            atomic_json(Path(args.file),store.load(before=args.before))
        elif args.op=="promote-renderer":
            approval=store.root/"renderer-recovery-approval.json"
            approved=False
            if approval.is_file() and not approval.is_symlink() and approval.stat().st_size<=1024:
                approved=strict_json(approval.read_bytes())=={"head":args.head,"snapshot":args.snapshot}
            result=store.promote_renderer_candidate(args.head,args.snapshot,approved)
            if approved: approval.unlink()
            atomic_json(Path(args.file),result)
        elif args.op=="repair-head":
            backup=Path(store.backup(store.root/"backups"/("before-delta-repair-"+str(time.time_ns())+".sqlite3")))
            with backup.open("rb") as stream: os.fsync(stream.fileno())
            from .neonpack import sync_dir
            sync_dir(backup.parent)
            sync_dir(store.root)
            print(store.repair_head_payload(args.head))
        elif args.op=="backup":
            print(store.backup(args.file))
        elif args.op=="restore":
            store.backup(store.root/("before-restore-"+str(time.time_ns())+".sqlite3"))
            print(store.restore(args.file))
        else:
            store.backup(store.root/("before-reset-"+str(time.time_ns())+".sqlite3"))
            # Explicit local reset must not replay an old confirmed bootstrap request.
            store.reset()
            (store.root/"bootstrap-request.json").unlink(missing_ok=True)
    finally:
        store.close()
        if lock is not None:
            lock.close()
if __name__=="__main__":
    main()
