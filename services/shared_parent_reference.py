"""Exact-head genetic references for a committed cross-owner gestation.

References are not residents, death records, or locally owned lineage rows.
The maternal candidate reserves one future calf and retains both immutable
genomes without relaxing the native live-parent admission rule.
"""
from copy import deepcopy
from . import shared_gestation_commit as gestation, shared_world_fence as fence
from . import shared_offline_apply as offline, shared_settlement as settlement
from . import shared_v2_capsule as cap, evolution_contract as genetics
from .shared_birth_identity import UID
from .shared_ledger_gate import require_inventory

DOMAIN="birth-parent-reference-v1"
CANDIDATE_DOMAIN="birth-maternal-candidate-v1"


def refs(value,subject):
    if (not isinstance(value,list) or len(value)>2 or any(not isinstance(x,str) or not UID.fullmatch(x) for x in value)
            or len(set(value))!=len(value) or subject in value):
        raise ValueError("shared parent ancestry")
    return list(value)


def projection(data,plan,role):
    end=plan[role];uid=end["uuid"]
    matches=[row for row in data["world"]["creatures"] if row["uuid"]==uid]
    lineage=data["life"]["lineage"].get(uid)
    if len(matches)!=1 or not isinstance(lineage,dict):
        raise ValueError("shared parent unavailable")
    c=matches[0];sex="female" if role=="mother" else "male"
    if (c["spec"]["id"]!=plan["species"] or c.get("sex")!=sex
            or lineage.get("uuid")!=uid or lineage.get("species_id")!=plan["species"]
            or lineage.get("sex")!=sex or lineage.get("removed_at") is not None or lineage.get("death_at") is not None):
        raise ValueError("shared parent identity")
    genome=genetics.exact_genome(c,"genome")
    registered=genetics.exact_genome(lineage,"genome")
    generation=c.get("generation")
    if (not genetics.valid_genome(genome) or genome!=registered or not genetics.generation(generation,0,999999)
            or lineage.get("generation")!=generation or refs(c.get("parents"),uid)!=refs(lineage.get("parents"),uid)):
        raise ValueError("shared parent genetic source")
    return {"version":1,"planDigest":cap.hash_value(plan),"role":role,"endpoint":end,
            "species":plan["species"],"sex":sex,"generation":int(generation),
            "parents":refs(lineage["parents"],uid),"genome":genome,"specDigest":cap.hash_value(c["spec"])}


def verify(plan,role,envelope,pins):
    if role not in ("mother","father"): raise ValueError("shared parent role")
    end=plan[role]
    body=cap.verify(DOMAIN,envelope,end["owner"],pins)
    if (not isinstance(body,dict) or set(body)!={"version","planDigest","role","endpoint","species","sex","generation","parents","genome","specDigest"}
            or type(body["version"]) is not int or body["version"]!=1 or body["planDigest"]!=cap.hash_value(plan)
            or body["role"]!=role or body["endpoint"]!=end or body["species"]!=plan["species"]
            or body["sex"]!=("female" if role=="mother" else "male")
            or not genetics.generation(body["generation"],0,999999) or not genetics.valid_genome(body["genome"])
            or not isinstance(body["specDigest"],str) or len(body["specDigest"])!=64 or any(x not in "0123456789abcdef" for x in body["specDigest"])):
        raise ValueError("shared parent reference binding")
    refs(body["parents"],end["uuid"])
    return body


def committed(store,scope,request,key,pins):
    plan,role,path=gestation.context(store,scope,request,key,pins)
    record=gestation.read_record(store,plan,role,path,pins)
    if record is None or record[1] is None:
        raise ValueError("shared parent requires dual gestation commitment")
    return plan,role,path,record


def export_parent(master,request,key,pins,*,confirm):
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path,_=committed(store,scope,request,key,pins)
            current=store.load()["data"]
            require_inventory(current)
            value=projection(current,plan,role)
            envelope=cap.signed(DOMAIN,value,key)
            if verify(plan,role,envelope,pins)!=value:
                raise ValueError("shared parent reference")
            settlement.put_once(path,"birth-parent-reference.json",envelope)
            return envelope
    return fence.with_stopped_active(master,run)


def prepare_maternal(master,request,key,pins,father_reference=None,*,confirm):
    """Persist the exact prospective single-calf brood, never apply it.

    The mother's reservation already excludes other world writers. The
    father's signed reference proves his commitment was acknowledged and
    supplies genetic identity without copying a creature or claiming a death.
    """
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path,record=committed(store,scope,request,key,pins)
            if role!="mother": raise ValueError("shared maternal candidate owner")
            current=store.load()["data"];require_inventory(current)
            maternal=settlement.private_read(path/"birth-parent-reference.json")
            m=verify(plan,"mother",maternal,pins)
            if m!=projection(current,plan,"mother"):
                raise ValueError("shared maternal reference stale")
            retained_path=path/"birth-maternal-candidate.json"
            retained=None
            if retained_path.exists() or retained_path.is_symlink():
                retained=settlement.private_read(retained_path)
                old=cap.verify(CANDIDATE_DOMAIN,retained,plan["childOwner"],pins)
                if not isinstance(old,dict) or "fatherReference" not in old:
                    raise ValueError("shared maternal retained candidate")
                if father_reference is not None and father_reference!=old["fatherReference"]:
                    raise ValueError("shared maternal reference conflict")
                incoming=old["fatherReference"]
            else:
                if father_reference is None: raise ValueError("shared maternal father reference required")
                incoming=father_reference
            f=verify(plan,"father",incoming,pins)
            muid=m["endpoint"]["uuid"];fuid=f["endpoint"]["uuid"]
            if m["specDigest"]!=f["specDigest"] or muid in f["parents"] or fuid in m["parents"] or set(m["parents"])&set(f["parents"]):
                raise ValueError("shared maternal parent compatibility")
            if any(c["uuid"]==fuid for c in current["world"]["creatures"]):
                raise ValueError("shared maternal father ownership conflict")
            resident=next(c for c in current["world"]["creatures"] if c["uuid"]==muid)
            duration=plan["gestationSeconds"]
            # Use the existing biological clock scale cap, not wall time.
            scale=current["life"]["time_scale"]
            if type(scale) not in (int,float) or not 1<=scale<=365 or scale!=int(scale):
                raise ValueError("shared maternal life scale")
            clock=current["life"]["clock"]
            brood={"kind":"live","carrier":muid,"parents":[muid,fuid],
                   "generation":max(m["generation"],f["generation"])+1,"count":1,
                   "spec":deepcopy(resident["spec"]),"genome_a":m["genome"],"genome_b":f["genome"],
                   "geneticsVersion":genetics.VERSION,"pos":deepcopy(resident.get("pos")),
                   "remaining_biological":duration,"due":clock+duration/min(scale,30)}
            pos=brood["pos"]
            if not isinstance(pos,dict) or set(pos)!={"$vec2"} or not isinstance(pos["$vec2"],list) or len(pos["$vec2"])!=2:
                raise ValueError("shared maternal carrier position")
            value={"version":1,"planDigest":cap.hash_value(plan),"childUUID":plan["childUUID"],
                   "childOwner":plan["childOwner"],"motherReference":maternal,"fatherReference":incoming,
                   "broodCandidate":brood,"birthAllowed":False,"nativeApplyAllowed":False,"ecologyWrites":False}
            envelope=cap.signed(CANDIDATE_DOMAIN,value,key)
            if retained is not None and envelope!=retained:
                raise ValueError("shared maternal candidate conflict")
            settlement.put_once(path,retained_path.name,envelope)
            return envelope
    return fence.with_stopped_active(master,run)


def native_brood(candidate):
    """Translate a signed maternal candidate into an engine-held brood."""
    import struct
    body=candidate["body"]
    row=deepcopy(body["broodCandidate"])
    f=body["fatherReference"]["body"]
    row["sharedGestation"]={"father":f["endpoint"]["uuid"],"generation":f["generation"],
                            "genome":f["genome"],"childUUID":body["childUUID"],"planDigest":body["planDigest"]}
    # Godot JSON decimal encoding must not round a remote genetic source.
    for target,key in ((row,"genome_a"),(row,"genome_b"),(row["sharedGestation"],"genome")):
        target[key+"F64"]={trait:struct.pack("<d",target[key][trait]).hex() for trait in genetics.BOUNDS}
    return row


def materialize_native(master,request,key,pins,repo,godot_bin,*,confirm):
    """Produce and durably retain an actual detached Native graph snapshot.

    The active WorldStore head is untouched. This candidate is deliberately
    not a valid ordinary save; no release or birth authority is conferred.
    """
    import hashlib
    import json
    import os
    import subprocess
    import tempfile
    from pathlib import Path
    from .shared_transaction import canonical
    from .shared_transfer_plan import hash_snapshot, close
    offline.require_confirmation(confirm)
    def run(store,scope):
        with store.db:
            store.db.execute("BEGIN IMMEDIATE")
            plan,role,path,_=committed(store,scope,request,key,pins)
            if role!="mother": raise ValueError("shared native gestation owner")
            candidate=settlement.private_read(path/"birth-maternal-candidate.json")
            body=cap.verify(CANDIDATE_DOMAIN,candidate,plan["childOwner"],pins)
            if body.get("planDigest")!=cap.hash_value(plan) or body.get("childUUID")!=plan["childUUID"]:
                raise ValueError("shared native gestation candidate binding")
            m=verify(plan,"mother",body["motherReference"],pins)
            verify(plan,"father",body["fatherReference"],pins)
            current=store.load()
            if projection(current["data"],plan,"mother")!=m:
                raise ValueError("shared native gestation stale mother")
            row=native_brood(candidate)
            table=fence.NATIVE_GESTATION_TABLE
            exists=store.db.execute("SELECT 1 FROM sqlite_master WHERE name=?",(table,)).fetchone()
            if exists:
                rows=store.db.execute("SELECT request,payload,receipt FROM "+table+" LIMIT 2").fetchall()
                if len(rows)!=1 or rows[0][0]!=request: raise ValueError("shared native gestation record")
                raw=rows[0][1];receipt=json.loads(rows[0][2])
                if settlement.private_read(path/"birth-native-gestation.json")!=receipt:
                    raise ValueError("shared native gestation receipt mismatch")
                value=cap.verify("birth-native-gestation-v1",receipt,plan["childOwner"],pins)
                if (value.get("snapshotDigest")!=hashlib.sha256(raw).hexdigest() or value.get("candidateDigest")!=cap.hash_value(candidate)
                        or value.get("request")!=request or value.get("childUUID")!=plan["childUUID"]
                        or value.get("headDigest")!=hash_snapshot(current["data"]) or value.get("nativeCandidate") is not True
                        or any(value.get(k) is not False for k in ("birthAllowed","resumeAllowed","ecologyWrites"))):
                    raise ValueError("shared native gestation digest")
                return receipt
            with tempfile.TemporaryDirectory(prefix="neonocean-gestation-") as temporary:
                root=Path(temporary)
                (root/"input.json").write_bytes(canonical({"data":current["data"],"brood":row}))
                env={**os.environ,"NEONOCEAN_NATIVE":"1","NEONOCEAN_REQUIRE_NATIVE":"1",
                     "NEONOCEAN_SHARED_GESTATION_DIR":temporary}
                proc=subprocess.run([str(godot_bin),"--headless","--path",str(Path(repo)/"godot"),
                    "--script","res://core/shared_gestation_materialize.gd"],env=env,
                    stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=120)
                if proc.returncode or "SCRIPT ERROR" in proc.stdout or "ERROR:" in proc.stdout:
                    raise ValueError("shared native gestation engine rejected")
                after=json.loads((root/"result.json").read_text())
            before=current["data"];require_inventory(after)
            if not close(before["balance"]["sixPoolGate"]["current"],after["balance"]["sixPoolGate"]["current"]):
                raise ValueError("shared native gestation mass changed")
            if {c["uuid"] for c in before["world"]["creatures"]}!={c["uuid"] for c in after["world"]["creatures"]}:
                raise ValueError("shared native gestation population changed")
            held=[b for b in after["life"]["broods"] if isinstance(b.get("sharedGestation"),dict) and b["sharedGestation"].get("childUUID")==plan["childUUID"]]
            expected_remote=row["sharedGestation"]
            if (len(held)!=1 or held[0]["parents"]!=row["parents"] or held[0]["count"]!=1
                    or held[0]["remaining_biological"]!=row["remaining_biological"]
                    or genetics.exact_genome(held[0],"genome_a")!=genetics.exact_genome(row,"genome_a")
                    or genetics.exact_genome(held[0],"genome_b")!=genetics.exact_genome(row,"genome_b")
                    or genetics.exact_genome(held[0]["sharedGestation"],"genome")!=genetics.exact_genome(expected_remote,"genome")
                    or any(held[0]["sharedGestation"].get(k)!=expected_remote[k] for k in ("father","generation","childUUID","planDigest"))):
                raise ValueError("shared native gestation missing reservation")
            if store.load()!=current: raise ValueError("shared native gestation head changed")
            raw=canonical(after)
            value={"version":1,"request":request,"candidateDigest":cap.hash_value(candidate),
                   "snapshotDigest":hashlib.sha256(raw).hexdigest(),"headDigest":hash_snapshot(before),
                   "childUUID":plan["childUUID"],"nativeCandidate":True,"birthAllowed":False,
                   "resumeAllowed":False,"ecologyWrites":False}
            receipt=cap.signed("birth-native-gestation-v1",value,key)
            settlement.put_once(path,"birth-native-gestation.json",receipt)
            store.db.execute("CREATE TABLE "+table+"(request TEXT PRIMARY KEY,payload BLOB NOT NULL,receipt BLOB NOT NULL)")
            store.db.execute("INSERT INTO "+table+" VALUES(?,?,?)",(request,raw,canonical(receipt)))
            return receipt
    return fence.with_stopped_active(master,run)
