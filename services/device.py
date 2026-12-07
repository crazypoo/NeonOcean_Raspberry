"""Read-only device queries via bounded Scene V1 transaction framing."""
import time
import os
import json
import platform
import sqlite3
from pathlib import Path
from .scenes import Scenes
from .world_store import WorldStore, SCHEMA
from . import ocean_catalog, food_web, world_delta, capacity_contract, scale_roster
from .neonpack import ENGINE

class Device(Scenes):
    def __init__(self,root,engine=None):
        self.root=Path(root)
        self.engine=engine
        self.clock=time.time
        self.state={"revision":0}
        self.transfer=None
        self.reply=None
        self.last=None
        self.cached=None
        self.cached_at=0.0
        self.cached_context=None
        self.bootstrap=None
        self.worlds=None
    def command(self,cmd,owner=None):
        try:
            result=self.query(cmd)
            if cmd.get("op")=="info" and isinstance(result,dict):
                capabilities=list(result.get("capabilities",[]))
                if "resource_status_v1" not in capabilities:
                    capabilities.append("resource_status_v1")
                for capability in ("science_auto_v1","science_auto_sources_v1","science_auto_knowledge_v1","science_auto_candidates_v1","science_auto_rules_v1","science_auto_sync_v1","science_auto_transport_v1","mesh_content_revoke_v1","mesh_cache_sweep_v1"):
                    if capability not in capabilities:
                        capabilities.append(capability)
                result=dict(result,capabilities=capabilities)
            return result
        except sqlite3.Error as exc:
            raise OSError("world database unavailable") from exc
    def query(self,cmd):
        op=cmd.get("op")
        if op=="resource_status_v1":
            if set(cmd)!={"op"}:
                raise ValueError("resource status query")
            from deployment.resource_budget import read_status
            runtime=os.getenv("NEONOCEAN_RUNTIME_DIR")
            status=read_status(Path(runtime)/"resource-v1.json") if runtime else {}
            return status or {"schemaVersion":1,"available":False,"stale":True}
        # Science and MESH are read-only projections on the device lane.  Their
        # write operations are accepted only by the authenticated scene lane.
        if op in ("science_status","science_sources","science_evidence","science_candidates","science_knowledge"):
            from .science import Science
            return Science(self.worlds.root if self.worlds is not None else self.root).command(cmd)
        if op in ("science_auto_status","science_auto_sources","science_auto_knowledge","science_auto_candidates","science_auto_rules","science_auto_sync"):
            from .science_auto import ScienceAuto
            return ScienceAuto(self.worlds.root if self.worlds is not None else self.root).command(cmd)
        if op == "science_pack_status":
            from .science_pack import SciencePackRegistry
            return SciencePackRegistry(self.worlds.root if self.worlds is not None else self.root).status()
        if op in ("mesh_status","mesh_announce","mesh_content_list","mesh_peers","mesh_content_reconcile"):
            from .mesh import Mesh
            return Mesh(self.worlds.root if self.worlds is not None else self.root).command(cmd)
        if op in ("intelligence_status","intelligence_profile","intelligence_compare","intelligence_explain"):
            from . import intelligence
            return intelligence.query(cmd, self.worlds)
        if op in ("product_status","product_backup_manifest","product_life_passport","product_diagnostics","product_experiment_preview"):
            if self.worlds is None:
                raise ValueError("product worlds unavailable")
            from . import product
            return product.query(cmd, self.worlds)
        if op in ("notify_status","notify_payload_preview"):
            from .notify import Notify
            return Notify(self.worlds.root if self.worlds is not None else self.root).command(cmd, worlds=self.worlds)
        if op=="scale_roster_v1":
            scale_roster.validate(cmd)
        if op=="world_delta":
            world_delta.validate(cmd)
            context=self.worlds.context() if self.worlds is not None else {}
            if self.worlds is not None and (self.worlds.transitioning() or os.getenv("NEONOCEAN_WORLD_ID",context["worldId"])!=context["worldId"]):
                return {"available":False,"version":1}
            result=world_delta.query(self.engine,cmd,context or None)
            if self.worlds is not None and (self.worlds.transitioning() or self.worlds.context()!=context):
                return {"available":False,"version":1}
            return {**result,**context}
        if op in ("food_web","food_web_extended"):
            return food_web.query(cmd)
        if op in ("ocean_catalog","ocean_biomes","ocean_biome"):
            return ocean_catalog.query(cmd)
        if op=="background_events_v1":
            if self.worlds is None: raise ValueError("worlds unavailable")
            from .background_read import event_feed
            return event_feed(self.worlds,cmd)
        if op=="background_summary_v1":
            if self.worlds is None: raise ValueError("worlds unavailable")
            from .background_read import query
            return query(self.worlds,cmd)
        if op=="world_list":
            if self.worlds is None: raise ValueError("worlds unavailable")
            return self.worlds.command(cmd)
        if op=="bootstrap_status":
            if set(cmd)!={"op"} or self.bootstrap is None:
                raise ValueError("bootstrap unavailable")
            return self.bootstrap.status()
        if op=="shared_status_v1":
            if set(cmd)!={"op"} or self.worlds is None: raise ValueError("shared status query")
            from .shared_status import query
            from .shared_control import configured,read,revision_allowed
            control=None
            if configured(os.environ):
                try: control=read(self.worlds.root)
                except (OSError,ValueError,TypeError,RecursionError):
                    return {"available":False,"version":1,"ecologyWrites":False}
                if control["paused"]: return {"available":False,"version":1,"ecologyWrites":False}
            context=self.worlds.context()
            runtime=os.getenv("NEONOCEAN_RUNTIME_DIR")
            if not runtime or self.worlds.transitioning() or os.getenv("NEONOCEAN_WORLD_ID",context["worldId"])!=context["worldId"]:
                return {"available":False,"version":1,"ecologyWrites":False}
            result=query(runtime,context,control_revision=control["revision"] if control is not None else None)
            if self.worlds.transitioning() or self.worlds.context()!=context or (control is not None and not revision_allowed(self.worlds.root,control)):
                return {"available":False,"version":1,"ecologyWrites":False}
            return result
        if op=="info":
            from .shared_control import configured
            from .shared_owner_lifecycle import configured as lifecycle_configured
            from .shared_display_owner import configured as display_configured
            from .shared_enrollment_owner import available as enrollment_available
            return {"protocol":1,"resourceEngine":".".join(map(str,ENGINE)),"databaseSchema":SCHEMA,"architecture":platform.machine(),"device":"NeonOcean","capabilities":(["shared_enrollment_v1","shared_enrollment_batch_v1","shared_enrollment_recovery_v1"] if self.worlds is not None and enrollment_available(os.environ) else [])+(["shared_layout_v1"] if self.worlds is not None and display_configured(os.environ) else [])+(["shared_lifecycle_v1","shared_history_v1","shared_activity_v1","shared_encounter_history_v1","shared_breeding_history_v1","shared_interaction_history_v1","shared_contact_history_v1","shared_contact_species_v2"] if self.worlds is not None and lifecycle_configured(os.environ) else [])+(["shared_control_v1","shared_event_replay_v1"] if self.worlds is not None and configured(os.environ) else [])+["status","creatures","individual","lineage","events","territories","relations","diagnostics","ocean_catalog","ocean_biomes","ocean_biome","food_web","food_web_extended","food_web_current","food_web_current_interactions","balance_boundary_v2","companions","population_exact_v1","population_filter_v1","observe_history_v1","observe_calendar_zone_v1","scale_roster_v1","observe_roster_v1","display_v2_lan","display_v2_ble","render_ceiling_v2","science_v1","science_source_v1","science_evidence_v1","science_candidate_v1","science_knowledge_v1","science_pack_v1","mesh_v1","mesh_config_v1","mesh_content_v1","mesh_peer_v1","mesh_reconcile_v1","mesh_peer_lease_v1","mesh_content_cache_v1","mesh_content_revoke_v1","mesh_cache_sweep_v1","intelligence_v1","intelligence_explain_v1","product_v1","product_backup_v1","product_passport_v1","notify_v1","notify_claim_v1"]+ (["population_capacity_v1","world_delta_v1","population_expand_v1"] if self.engine is not None else [])+ (["world_context_v1","shared_status_v1","observe_camera_v1","population_receipt","world_maintenance_v1","background_policy_v1","background_summary_v1","background_events_v1","world_settings_v1","world_scene_v1","world_feeding_v1","population_companion_v1","launcher_config_guard_v1","universe_v1","universe_retry_v1"] if self.worlds else [])+(["launcher_config_ready_v1"] if os.getenv("NEONOCEAN_LAUNCHER_WORLDSET")=="2" and os.getenv("NEONOCEAN_LAUNCHER_TRIAL_CONFIG")=="1" else [])+(["bootstrap_status","bootstrap_preview","bootstrap_confirm","scale_initial_v1"] if self.bootstrap else [])+(["world_list","world_preview","world_create","world_switch"] if self.worlds else [])}
        if op=="diagnostics":
            from deployment.diagnostics import collect
            result=collect()
            # Legacy readers receive only the documented numeric subset, not
            # arbitrary health JSON (which may contain custom scene identifiers).
            performance=result.get("performance",{})
            if performance.get("stale") is False:
                result["engine"]={k:performance[k] for k in ("fps","memoryBytes","savedAt","saveErrors","saveDurationMs","timestamp","quality") if k in performance}
            return result
        context=self.worlds.context() if self.worlds is not None else {}
        if context and os.getenv("NEONOCEAN_WORLD_ID",context["worldId"])!=context["worldId"]:
            return {"available":False}
        if op=="observe_history_v1":
            from .observe_archive import query_history
            if self.worlds is not None and self.worlds.transitioning():
                return {"available":False,"version":1,"error":"world_changed"}
            page=query_history(self.root,cmd,context)
            if self.worlds is not None and (self.worlds.transitioning() or self.worlds.context()!=context):
                return {"available":False,"version":1,"error":"world_changed"}
            return page
        if not (self.root/"world.sqlite3").exists():
            return {"available":False}
        if self.cached is None or self.cached_context!=context or time.monotonic()-self.cached_at>2:
            store=WorldStore(self.root,readonly=True)
            try:
                self.cached=store.load()
                self.cached_at=time.monotonic()
                self.cached_context=context.copy()
            finally:
                store.close()
        result=self.cached
        if self.worlds is not None and (self.worlds.transitioning() or self.worlds.context()!=context):
            self.cached=None
            self.cached_context=None
            return {"available":False}
        if not result:
            return {"available":False}
        data=result["data"]
        w,l,e,t,s=(data[k] for k in ("world","life","ecology","territory","social"))
        common={"available":True,"snapshotId":result["snapshotId"],"savedAt":result["savedAt"],"recovered":result["recovered"],**context}
        if op=="observe_roster_v1":
            return scale_roster.observe_page(cmd,common,w["creatures"],capacity_contract.PROXY_STOCKS)
        if op=="scale_roster_v1":
            return scale_roster.page(cmd,common,w["creatures"],capacity_contract.PROXY_STOCKS)
        if op=="food_web_current":
            return food_web.current_query(cmd,data,common)
        if op=="status":
            reply=dict(common,population=len(w["creatures"]),births=l["births"],deaths=l["deaths"],mutations=l["mutations"],mode=l["mode"],timeScale=l["time_scale"],scene=data["scene"]["active"],oxygen=e["oxygen"],quality=e["quality"],nutrients=e["nutrients"],broods=len(l["broods"]),territories=len(t["sites"]),relations=len(s["relations"]))
            reserved=sum(int(row["count"]) for row in l["pairs"]+l["broods"])
            reply["reservedPopulation"]=reserved
            reply["availableSlots"]=capacity_contract.available(len(w["creatures"]),reserved,len(l["lineage"]))
            if result.get("rendererRecovery"):
                reply["rendererRecovery"]=result["rendererRecovery"]
            regional=data.get("regionalEnvironment")
            if isinstance(regional,dict) and regional.get("biomeId"):
                profile=ocean_catalog.query({"op":"ocean_biome","biomeId":regional["biomeId"]})["biome"]
                lo,hi=profile["depthMeters"]
                layers=[{"id":name,"minDepth":max(lo,start),"maxDepth":min(hi,end),"pressureBar":1+(max(lo,start)+min(hi,end))*0.05} for name,start,end in (("surface",0,200),("twilight",200,1000),("deep",1000,11000)) if min(hi,end)>max(lo,start)]
                current=w.get("current",{}).get("$vec2",[0.0,0.0])
                ph=max(7.0,min(8.3,8.2-max(0.0,e["nutrients"]-12.0)*0.009-max(0.0,80.0-e["quality"])*0.008))
                air_recovering=sum(float(c.get("air_recovery",0.0))>0 for c in w["creatures"])
                air_seeking=sum(c.get("action")=="surface" for c in w["creatures"])
                ice_nursery=profile["runtime"]["surfaceAccess"] and regional["seaIce"]>=0.35 and profile["oceanId"] in ("arctic","southern") and regional["event"]!="storm"
                shore_nursery=regional["biomeId"] in ("pacific_reef","pacific_kelp","atlantic_reef","atlantic_shelf","indian_reef","indian_seagrass","southern_ice","southern_shelf") and regional["event"]!="storm"
                from .world_migration import ROUTES
                route_count=sum(regional["biomeId"] in pair for pairs in ROUTES.values() for pair in pairs)
                reply["regionalEnvironment"]=dict(regional,migrationRouteCount=route_count,iceNursery=ice_nursery,shoreNursery=shore_nursery,nurseryBroods=sum(b.get("nursery") in ("ice","shore") for b in l["broods"]),airRecovering=air_recovering,airSeeking=air_seeking,iceRestAvailable=profile["runtime"]["surfaceAccess"] and regional["seaIce"]>=0.25,model="provisional_game_environment",surfaceAccess=profile["runtime"]["surfaceAccess"],depthMin=lo,depthMax=hi,layers=layers,temperature=e["temperature"],salinity=e["salinity"],light=e["light"],phProxy=ph,currentX=current[0],currentY=current[1])
                # Keep the detailed bounded grid in SQLite/render snapshots,
                # not in the BLE status response. Older phones ignore additions.
                habitat_reply=reply["regionalEnvironment"]
                bed=habitat_reply.pop("bed",None)
                if isinstance(bed,dict) and isinstance(bed.get("cells"),dict):
                    cells=list(bed["cells"].values())
                    habitat_reply["biogenicBed"]={
                        "revision":1,"cellCount":len(cells),
                        "reef":sum(float(c["reef"]) for c in cells),
                        "sediment":sum(float(c["sediment"]) for c in cells),
                        "grassCover":sum(float(c["grass"]) for c in cells)/48.0,
                        "algaeCover":sum(float(c["algae"]) for c in cells)/48.0,
                        "carbonate":bed["carbonate"],"suspended":bed["suspended"],
                        "accreted":bed["accreted"],"dissolved":bed["dissolved"],
                        "deposited":bed["deposited"],"resuspended":bed["resuspended"]}
            balance=data.get("balance")
            if isinstance(balance,dict) and isinstance(balance.get("stocks"),dict):
                counts={}
                for creature in w["creatures"]:
                    sid=creature["spec"]["id"]
                    counts[sid]=counts.get(sid,0)+1
                reply["balance"]={k:balance[k] for k in ("stocks","clock","production","recycling","consumed","respiration","immigrants","deathCauses","diseaseCases","stockImported","hazardKind","hazardCount","fecalMass","excretions") if k in balance}
                ledger=balance.get("resourceLedger")
                if isinstance(ledger,dict):
                    reply["balance"]["resourceLedger"]=ledger
                    reply["balance"]["detritusCurrent"]=sum(float(item["amount"]) for item in e["detritus"])
                    loads=[float(c.get("parasite_load",0.0))+float(c.get("parasite_juvenile",0.0)) for c in w["creatures"]]
                    reply["balance"]["parasiteHosts"]=sum(v>0.0 for v in loads)
                    reply["balance"]["parasiteLoad"]=sum(loads)
                stages=balance.get("parasiteStages")
                if isinstance(stages,dict):
                    reply["balance"]["parasiteStages"]=dict(stages,juvenile=sum(float(c.get("parasite_juvenile",0.0)) for c in w["creatures"]),mature=sum(float(c.get("parasite_load",0.0)) for c in w["creatures"]))
                material=balance.get("materialLedger")
                if isinstance(material,dict):
                    digest=sum(float(c.get("digest_mass",0.0)) for c in w["creatures"])
                    gut=sum(float(c.get("gut_waste",0.0)) for c in w["creatures"])
                    mineral=float(e["nutrients"])/0.014
                    total=sum(balance["stocks"].values())+sum(float(item["amount"]) for item in e["detritus"])+digest+gut+mineral
                    reply["balance"]["materialLedger"]=dict(material,digestCurrent=digest,gutCurrent=gut,mineralCurrent=mineral,totalCurrent=total,residual=total-(material["totalOpening"]+material["externalInput"]-material["externalOutput"]))
                shadow=balance.get("bodyShadow")
                if isinstance(shadow,dict) and "bodyShadowCurrent" in balance:
                    current=float(balance["bodyShadowCurrent"])
                    opening=float(shadow["opening"])
                    inflow=sum(float(shadow[k]) for k in ("founders","births","growth","immigration"))
                    outflow=sum(float(shadow.get(k,0)) for k in ("shrinkage","deaths","removals","emigration"))
                    legacy_keys=("opening","founders","births","growth","shrinkage","deaths","removals","immigration","predationTransfer","carcassTransfer")
                    reply["balance"]["bodyShadow"]=dict({k:shadow[k] for k in legacy_keys},emigration=float(shadow.get("emigration",0)),current=current,residual=current-(opening+inflow-outflow))
                six=balance.get("sixPoolShadow")
                if isinstance(six,dict):
                    reply["balance"]["sixPoolShadow"]=six
                gate=balance.get("sixPoolGate")
                if isinstance(gate,dict):
                    reply["balance"]["sixPoolGate"]=gate
                flow=balance.get("oxygenFlow")
                if isinstance(flow,dict):
                    expected=flow["opening"]+flow["gasExchange"]+flow["aeration"]+flow["photosynthesis"]-flow["respiration"]-flow["decomposition"]-flow["weather"]
                    reply["balance"]["oxygenFlow"]=dict(flow,current=float(e["oxygen"]),residual=float(e["oxygen"])-expected)
                if balance.get("boundaryMode") in ("open","semi_open","closed"):
                    reply["balance"]["boundaryMode"]=balance["boundaryMode"]
                consumers=[c for c in w["creatures"] if c["spec"]["id"] not in ("phytoplankton","ice_algae","marine_diatoms","marine_dinoflagellates","seaweed","kelp","seagrass","zooplankton","arctic_copepod","krill","antarctic_krill","crystal_krill") and c["spec"].get("food")]
                reply["balance"]["hungerPressure"]={"hungry":sum(float(c.get("satiety",100))<20 for c in consumers),"consumers":len(consumers)}
                reply["balance"]["speciesCounts"]=counts
                reply["balance"]["history"]=balance.get("history",[])[-24:]
                reply["balance"]["extinct"]=sorted(balance.get("extinct",{}))
                if data.get("foodWebRevision")==1:
                    reply["balance"]["foodWebRevision"]=1
                    reply["balance"]["foodWebBiome"]=data.get("bootstrap",{}).get("config",{}).get("biomeId","legacy")
                elif isinstance(data.get("foodWeb"),dict):
                    reply["balance"]["foodWeb"]=data["foodWeb"]
            return reply
        visuals=w.get("visuals",{})
        def visual_fields(creature):
            visual=visuals.get(creature["uuid"]) if isinstance(visuals,dict) else None
            return {"visual":visual} if isinstance(visual,dict) else {}
        if op in ("individual","lineage"):
            uid=cmd.get("uuid")
            if not isinstance(uid,str) or len(uid)!=36:
                raise ValueError("uuid")
            record=l["lineage"].get(uid) if op=="lineage" else next((c for c in w["creatures"] if c["uuid"]==uid),None)
            if record is None and op=="lineage":
                store=WorldStore(self.root,readonly=True)
                try:
                    record=store.archived_lineage(uid,data,result["snapshotId"])
                finally:
                    store.close()
            if op=="individual" and record is not None:
                record=dict(record,**visual_fields(record))
                summary=w.get("lifeSummaries",{}).get(uid)
                if isinstance(summary,dict): record["lifeSummary"]=summary
                scope=food_web.individual_scope(data,record["spec"]["id"])
                if scope is not None:
                    record["relationshipScope"]=scope
            if record is not None and not result.get("recovered") and result["snapshotId"]==result["headSnapshotId"]:
                # Existing authenticated query and world epoch fence; no
                # extra command or role. Do not mix cached data with a newer
                # outbox branch, especially after restore/rollback.
                from .observe_archive import project,retained_growth
                from .observe_growth import read as read_growth_history
                store=WorldStore(self.root,readonly=True)
                try:
                    store.db.execute("BEGIN")
                    pinned=store.load()
                    if pinned and pinned["snapshotId"]==pinned["headSnapshotId"]==result["snapshotId"] and not pinned.get("recovered"):
                        archive=project(store.db,data,result["snapshotId"],uid,record)
                        if archive is not None:
                            growth=retained_growth(store,pinned,uid)
                            if growth is not None:
                                archive["growthHistory"]=growth
                            longitudinal=read_growth_history(store,pinned,uid)
                            if longitudinal is not None and longitudinal["samples"]:
                                archive["longGrowthHistory"]=longitudinal
                            record=dict(record,observeV1=archive)
                finally:
                    store.close()
                if self.worlds is not None and (self.worlds.transitioning() or self.worlds.context()!=context):
                    return {"available":False}
            return dict(common,record=record)
        if op=="companions":
            offset,limit=cmd.get("offset",0),cmd.get("limit",10)
            if type(offset) is not int or type(limit) is not int or not 0<=offset<=100 or not 1<=limit<=20: raise ValueError("companion page")
            living={c["uuid"] for c in w["creatures"]}
            rows=[]
            for uid,row in sorted(l["lineage"].items()):
                if row.get("favorite") is not True: continue
                state="living" if uid in living else "deceased" if row.get("death_at") is not None else "migrated" if row.get("migration_to") else "removed" if row.get("removed_at") is not None else "unknown"
                rows.append({"uuid":uid,"species":row["species_id"],"name":row.get("companion_name",""),"state":state})
            rows=rows[:100]
            return dict(common,total=len(rows),offset=offset,items=rows[offset:offset+limit])
        collections={"creatures":w["creatures"],"events":l["events"],"territories":t["sites"],"relations":list(s["relations"].values())}
        if op not in collections:
            raise ValueError("unsupported device command")
        offset=cmd.get("offset",0)
        limit=cmd.get("limit",10)
        if type(offset) is not int or type(limit) is not int or offset<0 or not 1<=limit<=20:
            raise ValueError("page")
        rows=collections[op]
        if op=="creatures":
            rows=[{"uuid":c["uuid"],"species":c["spec"]["id"],"sex":c["sex"],"age":c["age_seconds"],"stage":c["stage"],"health":c["health"],"generation":c["generation"],"protected":c["protected"], **visual_fields(c), **({"displayName":c["spec"]["displayName"]} if "displayName" in c["spec"] else {})} for c in rows]
        return dict(common,total=len(rows),offset=offset,items=rows[offset:offset+limit])
