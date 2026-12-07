"""Persistent scene settings; revisioned BLE transactions."""
import struct
import os
import hashlib
import sqlite3
import time
from pathlib import Path
from copy import deepcopy
from .scene_schema import validate_scene, patch_scene, MAX_SCENE
from .neonpack import atomic_json, canonical, strict_json, Registry, BUILTINS
HEADER=struct.Struct("<BBI")
BEGIN=struct.Struct("<BBIH")
DATA=BEGIN
ACK=struct.Struct("<BBIBHI")
PAGE=struct.Struct("<BBIHH")
MAX_COMMAND=16384
MAX_STORE=262144
OK,INVALID,CONFLICT,BUSY,OFFSET,ERROR=range(6)
class Conflict(ValueError):
    pass
class Scenes:
    def __init__(self,root,ota_root=None,clock=time.time,engine=None):
        self.root=Path(root)
        self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.path=self.root/"scenes.json"
        self.ota_root=ota_root
        self.clock=clock
        self.engine=engine
        bundled=Path(__file__).resolve().parents[1]/"godot/data/scenes.json"
        self.presets={s["id"]:validate_scene(s) for s in strict_json(bundled.read_bytes())}
        self.state=self.read()
        self.transfer=None
        self.reply=None
        self.last=None
        self.bootstrap=None
        self.worlds=None
        self.settings=None

    def _world_scene_limit(self, context=None):
        """Resolve the active world's persisted scene capacity.

        Scene presets and OTA catalog entries are process-independent data and
        remain validated at load time.  Mutating a scene, however, must use
        the same capacity authority as the active world snapshot so a process
        restarted with another ``NEONOCEAN_SCALE_POPULATION`` value cannot
        change admission rules for an existing save.
        """
        if self.worlds is None or not context:
            return None
        try:
            from .capacity_contract import world_limit
            snapshot=self.worlds.snapshot(context["worldId"])
            if not snapshot:
                return None
            # Worlds.snapshot() wraps the persisted data with SQLite head
            # metadata.  Capacity belongs to the data payload, while a small
            # test/embedding adapter may return that payload directly.
            payload=snapshot.get("data",snapshot) if isinstance(snapshot,dict) else snapshot
            return world_limit(payload)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            # A missing/unreadable world snapshot is handled by the existing
            # world lifecycle fences; keep the scene API on its launch-safe
            # profile instead of inventing a capacity.
            return None
    def read(self):
        if not self.path.exists():
            return {"schemaVersion":1,"revision":0,"active":"mixed_ocean","custom":{},"schedule":[]}
        if self.path.stat().st_size>MAX_STORE:
            raise ValueError("scene store too large")
        return strict_json(self.path.read_bytes())
    def catalog(self, limit=None):
        # Revalidate persisted/OTA specs against the active world's capacity
        # when one is available.  Without this, a 200-tier world could fail
        # while merely listing an OTA scene because the process default is
        # still the release-safe 100 tier.
        result={sid:validate_scene(spec,limit=limit) for sid,spec in self.presets.items()}
        if self.ota_root:
            for sid,item in Registry(self.ota_root).read().get("scenes",{}).items():
                if item["active"] is not None:
                    result[sid]=validate_scene(item["versions"][item["active"]]["spec"],limit=limit)
        result.update({sid:validate_scene(spec,limit=limit) for sid,spec in self.state["custom"].items()})
        return result
    def missing_species(self,scene):
        available=set(BUILTINS)
        if self.ota_root:
            available.update(name for name,item in Registry(self.ota_root).read()["species"].items() if item["active"] is not None)
        return sorted(name for name,count in scene["population"].items() if count>0 and name not in available)
    def commit(self,state):
        state["revision"]+=1
        if len(canonical(state))>MAX_STORE:
            raise ValueError("scene store capacity")
        atomic_json(self.path,state)
        self.state=state
    def command(self,cmd,owner=None):
        if not isinstance(cmd,dict):
            raise ValueError("command")
        op=cmd.get("op")
        release=os.getenv("NEONOCEAN_RELEASE_ROOT")
        if release and (Path(release)/"trial.json").exists() and not (op in ("list","get","export","population_catalog","population_list","population_receipt","world_preview","bootstrap_preview") or (op=="world_setting" and "frame" not in cmd)):
            raise Conflict("software trial pending")
        if op in ("science_status","science_sources","science_evidence","science_candidates","science_knowledge","science_pack_status",
                  "science_source_register","science_source_revoke","science_evidence_stage",
                  "science_candidate_stage","science_candidate_review"):
            if self.worlds is None:
                raise ValueError("science worlds unavailable")
            if op == "science_pack_status":
                from .science_pack import SciencePackRegistry
                return SciencePackRegistry(self.worlds.root).status()
            from .science import Science
            return Science(self.worlds.root).command(cmd, owner=owner)
        if op in ("science_auto_status","science_auto_sources","science_auto_knowledge","science_auto_candidates","science_auto_rules","science_auto_sync",
                  "science_auto_pause","science_auto_resume","science_auto_run","science_auto_sync_peer","science_auto_sync_discover","science_auto_source_pause",
                  "science_auto_source_policy_refresh",
                  "science_auto_source_resume","science_auto_record_withdraw","science_auto_candidate_activate",
                  "science_auto_candidate_rollback"):
            from .science_auto import ScienceAuto
            return ScienceAuto(self.worlds.root if self.worlds is not None else self.root).command(cmd, owner=owner)
        if op in ("mesh_status","mesh_announce","mesh_content_list","mesh_peers","mesh_content_reconcile","mesh_content_revoke","mesh_cache_sweep","mesh_configure","mesh_content_advertise","mesh_peer_observe","mesh_peer_revoke","mesh_peer_sweep"):
            if self.worlds is None:
                raise ValueError("mesh worlds unavailable")
            from .mesh import Mesh
            return Mesh(self.worlds.root).command(cmd, owner=owner)
        if op in ("intelligence_status","intelligence_profile","intelligence_compare","intelligence_explain",
                  "product_status","product_backup_manifest","product_life_passport","product_diagnostics","product_experiment_preview"):
            if self.worlds is None:
                raise ValueError("product worlds unavailable")
            from . import intelligence, product
            return intelligence.query(cmd, self.worlds) if op.startswith("intelligence_") else product.query(cmd, self.worlds)
        if op in ("notify_status","notify_payload_preview","notify_subscription_register","notify_subscription_toggle","notify_claim","notify_ack","notify_sync_outbox"):
            from .notify import Notify
            return Notify(self.worlds.root if self.worlds is not None else self.root).command(cmd, owner=owner, worlds=self.worlds)
        if op in ("world_preview","world_create","world_switch","world_rename","world_archive","world_restore","world_background","universe_initialize","universe_retry"):
            if self.worlds is None: raise ValueError("worlds unavailable")
            return self.worlds.command(cmd)
        if self.worlds is not None and self.worlds.transitioning() and op not in ("list","get","export","population_catalog","population_list","population_receipt"):
            raise ValueError("world transition pending")
        if op in ("bootstrap_preview","bootstrap_confirm"):
            if self.bootstrap is None:
                raise ValueError("bootstrap unavailable")
            return self.bootstrap.command(cmd)
        if self.bootstrap is not None and self.bootstrap.status()["state"]!="running" and op not in ("list","get","export","population_catalog","population_list"):
            raise ValueError("initialize world first")
        if op in ("population_catalog","population_list","population_add","population_remove","population_policy","population_companion","population_receipt","population_expand"):
            import re
            import uuid
            expected = {"population_catalog":{"op"}, "population_list":{"op","speciesId"},
                        "population_add":{"op","speciesId","request","revision","count"},
                        "population_expand":{"op","additions","request","revision"},
                        "population_remove":{"op","speciesId","request","revision","uuid"},
                        "population_policy":{"op","policy","request","revision"}, "population_companion":{"op","speciesId","uuid","name","favorite","protected","request","revision"}, "population_receipt":{"op","request","worldId","worldEpoch"}}[op]
            mutation=op in ("population_add","population_remove","population_policy","population_companion","population_expand")
            context=self.worlds.context() if self.worlds is not None else None
            if op=="population_expand" and (context is None or not isinstance(owner,str) or not owner):
                return {"ok":False,"error":"world_context_required"}
            if context is not None and mutation:
                if not {"worldId","worldEpoch"}<=set(cmd):
                    return {"ok":False,"error":"world_context_required"}
                expected|={"worldId","worldEpoch"}
                try: self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
                except ValueError: return {"ok":False,"error":"world_context_changed"}
            if context is not None and os.getenv("NEONOCEAN_WORLD_ID",context["worldId"])!=context["worldId"]:
                return {"ok":False,"error":"world_context_changed"}
            if op=="population_catalog" and "filters" in cmd:
                if "speciesId" in cmd: raise ValueError("exact lookup cannot use filters")
                filters=cmd["filters"]
                if not isinstance(filters,dict) or set(filters)-{"query","matchingIds","availableOnly","favoritesOnly","shape","biome"}: raise ValueError("catalog filters")
                for name in ("availableOnly","favoritesOnly"):
                    if name in filters and type(filters[name]) is not bool: raise ValueError("catalog boolean")
                for name in ("query","shape","biome"):
                    if name in filters and (not isinstance(filters[name],str) or len(filters[name])>64 or any(ord(ch)<32 for ch in filters[name])): raise ValueError("catalog text")
                ids=filters.get("matchingIds",[])
                if not isinstance(ids,list) or len(ids)>120 or any(not isinstance(x,str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}",x) for x in ids) or len(set(ids))!=len(ids): raise ValueError("catalog aliases")
                expected|={"filters"}
            if op=="population_catalog" and "speciesId" in cmd:
                if "after" in cmd:
                    raise ValueError("exact species lookup cannot use cursor")
                expected|={"speciesId"}
            if op in ("population_catalog","population_list") and "after" in cmd:
                expected = expected | {"after"}
                pattern = r"[a-z][a-z0-9_]{0,47}" if op == "population_catalog" else r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
                if not isinstance(cmd["after"],str) or not re.fullmatch(pattern,cmd["after"]):
                    raise ValueError("population cursor")
            if self.engine is None or set(cmd) != expected:
                raise ValueError("population unavailable or invalid fields")
            if "speciesId" in cmd and (not isinstance(cmd["speciesId"],str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}",cmd["speciesId"])):
                raise ValueError("species id")
            for field in ("request","uuid"):
                if field in cmd and (not isinstance(cmd[field],str) or str(uuid.UUID(cmd[field])) != cmd[field].lower()):
                    raise ValueError("uuid")
                if field in cmd:
                    cmd[field] = cmd[field].lower()
            if "revision" in cmd and (type(cmd["revision"]) is not int or not 0<=cmd["revision"]<2147483647):
                raise ValueError("population revision")
            if op=="population_expand":
                from .scale_founders import POLICY
                additions=cmd["additions"]
                if not isinstance(additions,dict) or not 1<=len(additions)<=12 or any(k not in POLICY["expandable"] or k not in BUILTINS or type(v) is not int or not 1<=v<=12 for k,v in additions.items()) or sum(additions.values())>12:
                    raise ValueError("expansion additions")
            if op=="population_companion":
                name=cmd["name"]
                if not isinstance(name,str) or len(name)>32 or name!=name.strip() or any(ord(ch)<32 or 127<=ord(ch)<=159 for ch in name) or type(cmd["favorite"]) is not bool or type(cmd["protected"]) is not bool:
                    raise ValueError("companion fields")
            if op=="population_policy" and cmd["policy"] not in ("strict","free","fantasy"):
                raise ValueError("habitat policy")
            if "count" in cmd and (type(cmd["count"]) is not int or not 1<=cmd["count"]<=12):
                raise ValueError("population count")
            if op=="population_receipt":
                if not isinstance(owner,str) or not owner:
                    raise ValueError("owner identity required")
                if context is None or not isinstance(cmd["worldId"],str) or type(cmd["worldEpoch"]) is not int or not 0<=cmd["worldEpoch"]<2147483647:
                    return {"ok":False,"error":"world_context_changed"}
                manifest=self.worlds.read()
                if cmd["worldId"] not in manifest["worlds"] and cmd["worldId"] not in manifest.get("archived",{}):
                    return {"ok":False,"error":"receipt_unknown"}
                original={"worldId":cmd["worldId"],"worldEpoch":cmd["worldEpoch"]}
                snap=self.worlds.snapshot(cmd["worldId"])
                receipt=snap.get("data",{}).get("world",{}).get("population_receipts",{}).get(cmd["request"])
                if not receipt or receipt["fingerprint"].get("worldId")!=original["worldId"] or receipt["fingerprint"].get("worldEpoch")!=original["worldEpoch"] or receipt["fingerprint"].get("ownerHash")!=hashlib.sha256(owner.encode()).hexdigest():
                    return dict(original,ok=False,error="receipt_unknown")
                return dict(receipt["reply"],**original)
            try:
                if op=="population_add" and cmd["speciesId"] not in BUILTINS:
                    # A renderer polls the registry asynchronously. Check the
                    # durable active version before admitting any custom animal.
                    item=Registry(self.ota_root).read()["species"].get(cmd["speciesId"]) if self.ota_root else None
                    # Deny new admissions without denying an already committed UUID.
                    cmd=dict(cmd,resourceVersion=(item or {}).get("active") or "")
                if context is not None and mutation:
                    if not isinstance(owner,str) or not owner:
                        raise ValueError("owner identity required")
                    cmd=dict(cmd,ownerHash=hashlib.sha256(owner.encode()).hexdigest())
                reply=self.engine.population(cmd)
                if self.worlds is not None and (self.worlds.transitioning() or self.worlds.context()!=context):
                    # A write may already have committed; preserve its durable
                    # intent for receipt lookup, never assert it was rejected.
                    return {"ok":False,"error":"engine_uncertain" if mutation else "world_context_changed"}
                return dict(reply,**context) if context is not None else reply
            except (OSError,ValueError):
                # A dropped connection after mutation is ambiguous. Never resend automatically.
                return {"ok":False,"error":"engine_uncertain"}
        if op in ("shared_activity_v1","shared_encounter_history_v1"):
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("shared activity owner required")
            self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
            from .shared_activity import command
            return command(self.worlds.root,cmd,self.worlds.context(),owner,os.environ)
        if op=="shared_history_v1":
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("shared history owner required")
            self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
            from .shared_owner_lifecycle import history
            return history(self.worlds.root,cmd,self.worlds.context(),owner,os.environ)
        if op=="shared_lifecycle_v1":
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("shared lifecycle owner required")
            self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
            context=self.worlds.context()
            from .shared_owner_lifecycle import command
            return command(self.worlds.root,cmd,context,owner,os.environ)
        if op=="shared_event_replay_v1":
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("shared replay owner required")
            self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
            from .shared_event_replay import command
            return command(self.worlds.root,cmd,self.worlds.context(),owner,os.environ)
        if op=="shared_layout_v1":
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("shared display owner required")
            from .shared_display_owner import command
            with self.worlds.locked():
                self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
                return command(self.worlds.root,cmd,self.worlds.context(),owner,os.environ)
        if op in ("shared_enrollment_info_v1","shared_enrollment_apply_v1",
                  "shared_enrollment_recovery_seal_v1","shared_enrollment_recovery_install_v1"):
            if self.worlds is None: raise ValueError("shared enrollment worlds unavailable")
            from .shared_enrollment_owner import command
            with self.worlds.locked():
                self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
                return command(cmd,self.worlds.context(),owner,os.environ)
        if op=="shared_control_v1":
            # The authenticated owner scene lane is the only caller.
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("shared owner required")
            from .shared_control import command
            with self.worlds.locked():
                self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
                context=self.worlds.context()
                result=command(self.worlds.root,cmd,context,owner,os.environ)
                from .shared_leave_status import query
                escrow=query(self.worlds.root,context,os.environ)
                if escrow is not None: result["escrow"]=escrow
                return result
        if op in ("observe_camera_v1","observe_camera_status_v1"):
            # Only the authenticated scene lane may invoke this operation;
            # member bindings cannot use scene_control / scene_data.
            if self.worlds is None or not isinstance(owner,str) or not owner:
                raise ValueError("camera owner required")
            context=self.worlds.context()
            self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
            from .observe_control import queue,status
            result=(queue if op=="observe_camera_v1" else status)(os.getenv("NEONOCEAN_RUNTIME_DIR"),self.worlds.read(),cmd)
            if self.worlds.transitioning() or self.worlds.context()!=context:
                raise Conflict("camera world changed")
            return result
        if op=="world_setting":
            if self.worlds is None or self.settings is None:
                raise ValueError("world settings unavailable")
            if set(cmd) not in ({"op","kind"},{"op","kind","frame","worldId","worldEpoch"}):
                raise ValueError("world settings fields")
            context=self.worlds.context()
            if self.worlds.transitioning() or os.getenv("NEONOCEAN_WORLD_ID",context["worldId"])!=context["worldId"]:
                raise Conflict("world transition")
            kind=cmd["kind"]
            if kind not in ("ecology","mode","combat","balance","lifetime"):
                raise ValueError("world setting kind")
            frame=None
            if "frame" in cmd:
                self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
                length={"ecology":9,"mode":7,"combat":7,"balance":7,"lifetime":8}[kind]
                if not isinstance(cmd["frame"],str) or len(cmd["frame"])!=length*2:
                    raise ValueError("setting frame")
                frame=bytes.fromhex(cmd["frame"])
                if len(frame)!=length: raise ValueError("setting frame length")
            return dict(context,status=self.settings(kind,frame).hex())
        context=self.worlds.context() if self.worlds is not None else {}
        if context and os.getenv("NEONOCEAN_WORLD_ID",context["worldId"])!=context["worldId"]:
            raise Conflict("world session changed")
        scene_limit=self._world_scene_limit(context)
        catalog=self.catalog(limit=scene_limit)
        sid=cmd.get("id")
        if op=="list":
            return {**context,"revision":self.state["revision"],"active":self.state["active"],"microhabitatVersion":1,"scenes":[{"id":k,"name":v["name"]} for k,v in sorted(catalog.items())],"schedule":self.state["schedule"]}
        if op in ("get","export"):
            if sid not in catalog:
                raise ValueError("unknown scene")
            return {**context,"revision":self.state["revision"],"scene":catalog[sid],"missingSpecies":self.missing_species(catalog[sid])}
        if context:
            try: self.worlds.require_context(cmd,os.getenv("NEONOCEAN_WORLD_ID"))
            except ValueError as exc: raise Conflict("world context") from exc
        if type(cmd.get("revision")) is not int or cmd["revision"]!=self.state["revision"]:
            raise Conflict("revision")
        state=deepcopy(self.state)
        if op in ("save","import","clone","patch","preview"):
            if op in ("patch","preview"):
                scene=patch_scene(catalog[sid],cmd["patch"],limit=scene_limit)
            elif op=="clone":
                scene=deepcopy(catalog[sid])
                scene["id"]=cmd["newId"]
                scene["name"]=cmd.get("name",scene["name"])
            else:
                scene=cmd["scene"]
            scene=validate_scene(scene,limit=scene_limit)
            if len(canonical(scene))>MAX_SCENE:
                raise ValueError("scene size")
            if op=="preview":
                state["preview"]={"scene":scene,"until":self.clock()+30}
            else:
                new_id=scene["id"]
                if new_id in self.presets or (new_id in catalog and new_id not in state["custom"]):
                    raise ValueError("clone read-only scene to edit")
                if new_id not in state["custom"] and len(state["custom"])>=16:
                    raise ValueError("custom capacity")
                state["custom"][new_id]=scene
                state.pop("preview",None)
        elif op=="activate":
            if sid not in catalog:
                raise ValueError("unknown scene")
            state["active"]=sid
            state.pop("preview",None)
            state["schedule"]=[]
        elif op=="cancel_preview":
            state.pop("preview",None)
        elif op=="delete":
            if sid not in state["custom"] or sid==state["active"] or any(x["id"]==sid for x in state["schedule"]):
                raise ValueError("scene in use or read-only")
            del state["custom"][sid]
            state.pop("preview",None)
        elif op=="schedule":
            entries=cmd["entries"]
            if not isinstance(entries,list) or len(entries)>24:
                raise ValueError("schedule")
            seen=set()
            for e in entries:
                if not isinstance(e,dict) or set(e)!={"minute","id"} or type(e["minute"]) is not int or not 0<=e["minute"]<1440 or e["minute"] in seen or e["id"] not in catalog:
                    raise ValueError("schedule entry")
                seen.add(e["minute"])
            state["schedule"]=sorted(entries,key=lambda e:e["minute"])
            state.pop("preview",None)
        else:
            raise ValueError("unknown operation")
        self.commit(state)
        return {**context,"revision":state["revision"],"active":state["active"]}
    def ack(self,rid,status,offset=0):
        return ACK.pack(1,160,rid,status,offset,self.state["revision"])
    def handle(self,owner,raw,feeding=False):
        if not 6<=len(raw)<=180:
            return self.ack(0,INVALID)
        v,op,rid=HEADER.unpack_from(raw)
        if v!=1 or not rid:
            return self.ack(rid,INVALID)
        if feeding:
            return self.ack(rid,BUSY)
        if self.transfer and self.clock()-self.transfer["last"]>60:
            self.transfer=None
        try:
            if op==36 and len(raw)==8:
                off=DATA.unpack(raw)[3]
                if self.reply is None or self.reply[:2]!=(owner,rid) or off>len(self.reply[2]):
                    return self.ack(rid,INVALID)
                body=self.reply[2]
                return PAGE.pack(1,161,rid,len(body),off)+body[off:off+10]
            if op==32 and len(raw)==8:
                size=BEGIN.unpack(raw)[3]
                if not 0<size<=MAX_COMMAND:
                    return self.ack(rid,INVALID)
                if self.last and self.last[:2]==(owner,rid):
                    return self.ack(rid,CONFLICT)
                if self.transfer:
                    t=self.transfer
                    return self.ack(rid,OK,len(t["body"])) if (t["owner"],t["rid"],t["size"])==(owner,rid,size) else self.ack(rid,BUSY)
                self.transfer={"owner":owner,"rid":rid,"size":size,"body":bytearray(),"last":self.clock()}
                return self.ack(rid,OK)
            if op==34 and len(raw)==6 and self.last and self.last[:2]==(owner,rid):
                return self.last[2]
            t=self.transfer
            if not t or (t["owner"],t["rid"])!=(owner,rid):
                return self.ack(rid,INVALID)
            t["last"]=self.clock()
            if op==33 and len(raw)>8:
                off=DATA.unpack_from(raw)[3]
                data=raw[8:]
                n=len(t["body"])
                if off+len(data)>t["size"]:
                    return self.ack(rid,INVALID,n)
                if off<n:
                    return self.ack(rid,OK if off+len(data)<=n and t["body"][off:off+len(data)]==data else OFFSET,n)
                if off!=n:
                    return self.ack(rid,OFFSET,n)
                t["body"].extend(data)
                return self.ack(rid,OK,len(t["body"]))
            if op==35 and len(raw)==6:
                self.transfer=None
                return self.ack(rid,OK)
            if op==34 and len(raw)==6 and len(t["body"])==t["size"]:
                result=self.command(strict_json(bytes(t["body"])),owner=owner)
                body=canonical(result)
                if len(body)>65535:
                    raise ValueError("response size")
                self.reply=(owner,rid,body)
                self.transfer=None
                receipt=self.ack(rid,OK,len(body))
                self.last=(owner,rid,receipt)
                return receipt
            return self.ack(rid,INVALID)
        except Conflict:
            self.transfer=None
            return self.ack(rid,CONFLICT)
        except (ValueError,TypeError,KeyError,AttributeError,OverflowError,RecursionError):
            self.transfer=None
            return self.ack(rid,INVALID)
        except OSError:
            self.transfer=None
            return self.ack(rid,ERROR)
