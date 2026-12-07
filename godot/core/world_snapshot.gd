extends RefCounted
## JSON-safe explicit snapshot. Vector2 encoded as tagged arrays; RNG state as decimal string.
const Life=preload("res://core/life_engine.gd")
const Capacity=preload("res://core/capacity_contract.gd")
const CognitionProfiles=preload("res://core/cognition_profiles.gd")
const Regions=preload("res://core/region_index.gd")
const RegionScheduler=preload("res://core/region_scheduler.gd")
const Vitals=preload("res://core/vital_state.gd")
const Health=preload("res://core/health_history.gd")
const Geometry=preload("res://render/creature_geometry.gd")
const WORLD_FIELDS := ["creatures","foods","elapsed","consumed","next_id","installed_specs","current"]
const LIFE_FIELDS := ["clock","accumulator","mode","time_scale","breeding_enabled","genetics_enabled","natural_death","mutation_rate","pairs","broods","lineage","births","deaths","mutations","events"]
const ECO_FIELDS := ["clock","accumulator","water_accumulator","social_accumulator","hunt_cooldown","hunt_targets","pack_targets","guard_targets","detritus","oxygen","quality","nutrients","temperature","salinity","aeration","light","captures","cooperative_captures","scavenged","symbioses","predation_enabled","lethal_predation","territory_enabled","symbiosis_enabled","environment_enabled"]
const TERRITORY_FIELDS := ["sites","contests","cooldowns","retreats","clock","clashes","takeovers"]

static func encode(value: Variant) -> Variant:
	if value is Vector2:
		return {"$vec2":[value.x,value.y]}
	if value is Dictionary:
		var out: Dictionary={}
		for k in value:
			out[str(k)]=encode(value[k])
		return out
	if value is Array:
		var out: Array=[]
		for item in value:
			out.append(encode(item))
		return out
	return value

static func decode(value: Variant) -> Variant:
	if value is Dictionary:
		if value.size()==1 and value.has("$vec2"):
			return Vector2(float(value["$vec2"][0]),float(value["$vec2"][1]))
		var out: Dictionary={}
		for k in value:
			out[k]=decode(value[k])
		return out
	if value is Array:
		var out: Array=[]
		for item in value:
			out.append(decode(item))
		return out
	return value

static func capture_fields(obj,fields: Array) -> Dictionary:
	var result: Dictionary={}
	for field in fields:
		result[field]=encode(obj.get(field))
	return result

static func archive_candidates(sim) -> Array:
	var result: Array=[]
	if sim.life.lineage.size()<512:
		return result
	var keep: Dictionary={}
	for c in sim.creatures:
		keep[c.uuid]=true
		for parent in c.parents:
			keep[parent]=true
			for grandparent in sim.life.lineage.get(parent,{}).get("parents",[]):
				keep[grandparent]=true
	for brood in sim.life.broods:
		for parent in brood.parents:
			keep[parent]=true
	var last_species: Dictionary={}
	for uid in sim.life.lineage:
		var row: Dictionary=sim.life.lineage[uid]
		last_species[row.species_id]=uid
	for uid in last_species.values():
		keep[uid]=true
	for uid in sim.life.lineage:
		var row: Dictionary=sim.life.lineage[uid]
		if not keep.has(uid) and not bool(row.get("favorite",false)) and (row.get("death_at")!=null or row.get("removed_at")!=null):
			result.append(uid)
			if result.size()>=256:
				break
	return result

# Snapshot-derived eligibility, not a promise of actual future hunting.
static func current_trophic_candidates(sim) -> Dictionary:
	var rows:Dictionary={}
	if sim.life.mode=="view" or not sim.ecology.predation_enabled or sim.ecology.combat.intensity<=0:
		return rows
	for predator in sim.creatures:
		if float(predator.health)<=0.0 or (sim.life.mode=="natural" and not sim.ecology.Balance.proxy_stock(predator.spec).is_empty()):
			continue
		var sid:String=predator.spec.id
		var previous:Array=rows.get(sid,[])
		for prey in sim.creatures:
			var target:String=prey.spec.id
			# This is a species-level union, not an individual target list.
			# Skip a predicate only after that species is already admitted.
			if not previous.has(target) and float(prey.health)>0.0 and sim.ecology.eligible_encounter(predator,prey):
				previous.append(target)
		rows[sid]=previous
	for sid in rows:
		rows[sid].sort()
	return rows
static func current_interaction_candidates(sim) -> Array:
	var rows:Array=[]
	if sim.life.mode=="view":
		return rows
	for i in range(sim.creatures.size()):
		var a:Dictionary=sim.creatures[i]
		for j in range(i+1,sim.creatures.size()):
			var b:Dictionary=sim.creatures[j]
			if float(a.health)<=0.0 or float(b.health)<=0.0 or not sim.ecology.runtime_region_pair(a.spec,b.spec):
				continue
			var kind:String=sim.ecology.FoodWeb.interaction_specs(a.spec,b.spec)
			if (kind in ["mutualism","cleaning"] and sim.ecology.symbiosis_enabled) or (kind=="competition" and sim.ecology.territory_enabled and sim.life.competition>0 and (sim.life.mode!="natural" or sim.ecology.balance.resource_conflict(a.spec,b.spec))):
				var pair:Array=[a.spec.id,b.spec.id]
				pair.sort()
				var row:Array=[pair[0],pair[1],kind]
				if not rows.has(row):
					rows.append(row)
	return rows
# Store native numerical rows in the existing canonical creature records.
# Never serialize a parallel native-world copy or a runtime revision token.
# Old callers can still modify read views, so validate equality before export.
static func capture_native_numeric(sim,world:Dictionary,checkpoint:Dictionary={}) -> bool:
	var kernel=sim.vitals_kernel
	if kernel==null or not sim.resident_motion_enabled or not kernel.has_method("resident_numeric_checkpoint"):
		return false
	var ids:=PackedStringArray()
	for c in sim.creatures:
		ids.append(str(c.uuid))
	var rows:PackedFloat64Array=checkpoint.vitals if not checkpoint.is_empty() else kernel.resident_numeric_checkpoint(ids)
	if rows.size()!=ids.size()*14:
		return false
	for i in range(ids.size()):
		var c:Dictionary=sim.creatures[i]
		var k:=i*14
		if Vector2(rows[k],rows[k+1])!=c.pos or Vector2(rows[k+2],rows[k+3])!=c.vel:
			return false
		for j in range(Vitals.KEYS.size()):
			if rows[k+4+j]!=float(c[Vitals.KEYS[j]]):
				return false
		for j in range(Vitals.PHYS_KEYS.size()):
			if rows[k+8+j]!=float(c.get(Vitals.PHYS_KEYS[j],0.0)):
				return false
	for i in range(ids.size()):
		var c:Dictionary=world.creatures[i]
		var k:=i*14
		c.pos=encode(Vector2(rows[k],rows[k+1]))
		c.vel=encode(Vector2(rows[k+2],rows[k+3]))
		if not checkpoint.is_empty():
			c.age_seconds=checkpoint.ages[i*4]
			c.companion_seconds=checkpoint.ages[i*4+1]
		for j in range(Vitals.KEYS.size()):
			c[Vitals.KEYS[j]]=rows[k+4+j]
		for j in range(Vitals.PHYS_KEYS.size()):
			# Do not invent optional legacy fields on non-breathing species.
			if c.has(Vitals.PHYS_KEYS[j]):
				c[Vitals.PHYS_KEYS[j]]=rows[k+8+j]
	return true

static func capture(sim,scenes) -> Dictionary:
	# Reconcile explicit age edits at the existing capture fence, then read
	# the unified native checkpoint. Legacy ABI keeps component export.
	var native_layout:Dictionary=sim.life.capture_native_age_layout(sim)
	var checkpoint:Dictionary=sim.native_world_checkpoint()
	var graph:Dictionary=checkpoint.graph if not checkpoint.is_empty() else sim.native_graph_checkpoint()
	var world:=capture_fields(sim,WORLD_FIELDS)
	# Layout is durable; membership is derived from canonical positions.
	# No duplicated UUID table, stale region map, or migration replay after restore.
	world["regionLayout"]=Regions.layout()
	world["regionRuntime"]=sim.region_scheduler.state(sim.decision_tick)
	capture_native_numeric(sim,world,checkpoint)
	# Presentation metadata is derived at capture, never restored into simulation.
	var visuals:Dictionary={}
	var life_summaries:Dictionary={}
	for c in sim.creatures:
		life_summaries[c.uuid]=Life.life_summary(c,sim.life.time_scale)
		var v:Dictionary={"revision":2,"shape":Geometry.visual_key(c.spec),"color":"#"+Life.color_for(c).to_html(false),"scale":float(c.spec.scale),"growth":Life.size_factor(c)}
		if c.spec.has("appearance"):
			v["appearance"]=c.spec.appearance.duplicate(true)
		visuals[c.uuid]=v
	# Current committed steering branch only; never restored into the engine.
	var observe_decisions:Dictionary={}
	for c in sim.creatures:
		var receipt:Dictionary=sim.observe_decisions.get(c.uuid,{})
		if receipt.get("tick",-2)==sim.decision_tick-1 and receipt.get("action")==c.action:
			observe_decisions[c.uuid]=receipt.duplicate(true)
	world["observeDecisions"]=observe_decisions
	world["visuals"]=visuals
	world["lifeSummaries"]=life_summaries
	world["currentTrophicCandidates"]=current_trophic_candidates(sim)
	world["currentInteractionCandidates"]=current_interaction_candidates(sim)
	world.rng=graph.get("worldRng",str(sim.rng.state))
	world.population_managed=encode(sim.population_managed)
	world.population_revision=sim.population_revision
	world.habitat_policy=sim.habitat_policy
	world.population_receipts=encode(sim.population_receipts)
	var life_fields:Array=LIFE_FIELDS.duplicate()
	if not graph.is_empty():
		for key in ["lineage","events","pairs","broods"]:
			life_fields.erase(key)
	var life:=capture_fields(sim.life,life_fields)
	if not graph.is_empty():
		for key in ["lineage","events","pairs","broods"]:
			life[key]=encode(graph[key])
	life.rng=graph.get("lifeRng",str(sim.life.rng.state))
	# Copy only receipts for events that actually survived the committed graph.
	var event_times:Dictionary={}
	for event in life.events:
		var receipt:Dictionary=sim.life.observe_event_times.get(str(int(event.get("sequence",0))),{})
		if not receipt.is_empty() and receipt.get("uuid")==event.get("uuid") and receipt.get("kind")==event.get("type") and receipt.get("lifeTime")==event.get("life_time"):
			event_times[str(int(event.sequence))]=receipt.duplicate(true)
	if not event_times.is_empty():
		world["observeEventTimes"]=event_times
	life.event_sequence=sim.life.event_sequence
	if not native_layout.is_empty():
		life.nativeAgeLayout=native_layout
	life.age_credit=sim.life.age_credit
	life.reproduction_credit=sim.life.reproduction_credit
	var balance_state:Dictionary=sim.ecology.balance.state()
	if not checkpoint.is_empty():
		for i in range(sim.ecology.balance.STOCK_KEYS.size()):
			balance_state.stocks[sim.ecology.balance.STOCK_KEYS[i]]=checkpoint.stocks[i]
		for i in range(sim.ecology.balance.MaterialLedger.KEYS.size()):
			balance_state.materialLedger[sim.ecology.balance.MaterialLedger.KEYS[i]]=checkpoint.material[i]
	balance_state.bodyShadowCurrent=sim.ecology.Balance.structural_total(sim.creatures)
	balance_state.sixPoolShadow=sim.ecology.balance.six_pool_summary(sim.creatures,float(sim.ecology.nutrients),sim.ecology.waste_total())
	balance_state.sixPoolGate=sim.ecology.balance.six_pool_gate(sim.creatures,float(sim.ecology.nutrients),sim.ecology.waste_total())
	var body_by_uuid:Dictionary={}
	for individual in sim.creatures:
		body_by_uuid[individual.uuid]=sim.ecology.Balance.structural_mass(individual)
	balance_state.bodyShadowMasses=body_by_uuid
	balance_state.boundaryMode=sim.ecology.balance.boundary_mode(sim.ecology)
	var eco_fields:Array=ECO_FIELDS.duplicate()
	if not graph.is_empty():
		eco_fields.erase("detritus")
	var ecology_state:=capture_fields(sim.ecology,eco_fields)
	if not graph.is_empty():
		ecology_state.detritus=encode(graph.detritus)
	var territory_fields:Array=TERRITORY_FIELDS.duplicate()
	if not graph.is_empty():
		for key in ["sites","contests","cooldowns","retreats"]:
			territory_fields.erase(key)
	var territory_state:=capture_fields(sim.ecology.territory,territory_fields)
	if not graph.is_empty():
		for key in ["sites","contests","cooldowns","retreats"]:
			territory_state[key]=encode(graph[key])
	var environment:PackedFloat64Array=checkpoint.environment if not checkpoint.is_empty() else sim.ecology.environment_checkpoint()
	var environment_keys:=["oxygen","quality","temperature","salinity","aeration","light"]
	for i in range(environment_keys.size()):
		ecology_state[environment_keys[i]]=environment[i]
	var regional_state:Dictionary=sim.ecology.habitat.state()
	var boundary:Dictionary=sim.ecology.habitat.column.boundary_projection(checkpoint.waterBoundary) if checkpoint.has("waterBoundary") else sim.ecology.habitat.column.shared_boundary_budget
	if not boundary.is_empty():
		regional_state["sharedBoundaryBudget"]=boundary.duplicate(true)
	if graph.has("bed"):
		regional_state.bed=encode(graph.bed)
	if not graph.is_empty() and graph.has("environmentHistory"):
		regional_state.environmentHistory=encode(graph.environmentHistory)
		regional_state.environmentPhases=encode(graph.environmentPhases)
		regional_state.vent.reagents=encode(graph.ventReagents)
		balance_state.oxygenFlow=encode(graph.oxygenFlow)
		var aux:Dictionary=graph.get("auxiliary",{})
		if not aux.is_empty() and sim.ecology.habitat.aux_kernel!=null and sim.ecology.balance.aux_kernel!=null:
			var mapping:Dictionary={"clock":"clock","event":"event","event_until":"eventUntil","event_count":"eventCount","next_event":"nextEvent","sea_ice":"seaIce","daylight":"daylight","seasonal":"seasonal","snow_imported":"snowImported","snow_recycled":"snowRecycled","migration_windows":"migrationWindows","migration_window":"migrationWindow","route_phase":"routePhase","recovery_kind":"recoveryKind","recovery_until":"recoveryUntil"}
			for key in mapping:
				regional_state[mapping[key]]=aux[key]
			var vent_mapping:Dictionary={"vent_enabled":"enabled","vent_fuel":"fuel","vent_fuel_used":"used","vent_fuel_imported":"imported","vent_production":"production"}
			for key in vent_mapping:
				regional_state.vent[vent_mapping[key]]=aux[key]
			balance_state.hazardKind=aux.hazard_kind
			balance_state.hazardUntil=aux.hazard_until
			balance_state.hazardCount=aux.hazard_count
	if not checkpoint.is_empty():
		ecology_state.nutrients=checkpoint.nutrients
		for i in range(regional_state.waterColumn.size()):
			regional_state.waterColumn[i].nutrients=checkpoint.water[i*2]
			regional_state.waterColumn[i].fraction=checkpoint.water[i*2+1]
			if checkpoint.has("waterSpatial"):
				var weights:Array[float]=[]
				for x in range(8):
					weights.append(float(checkpoint.waterSpatial[i*8+x]))
				regional_state.waterColumn[i].horizontalWeights=weights
	# Encode the exact genetic values in the detached wire rows, including
	# archived lineage and pending broods. No second live genotype owner.
	for c in world.creatures:
		Life.Genetics.capture_exact(c,"genome")
	for row in life.lineage.values():
		Life.Genetics.capture_exact(row,"genome")
	for brood in life.broods:
		Life.Genetics.capture_exact(brood,"genome_a")
		Life.Genetics.capture_exact(brood,"genome_b")
		if brood.get("sharedGestation") is Dictionary:
			Life.Genetics.capture_exact(brood.sharedGestation,"genome")
	var snapshot:Dictionary={"cognition":sim.cognition.wire_snapshot(sim.creatures,sim.cognition.clock_for(sim)),"regionalEnvironment":regional_state,"bootstrap":sim.bootstrap_config.duplicate(true),"schemaVersion":1,"lifeProfileVersion":Life.PROFILE_VERSION,"archiveCandidates":archive_candidates(sim),"balance":balance_state,"foodWeb":{},"foodWebRevision":sim.ecology.FoodWeb.REVISION,"world":world,"life":life,"ecology":ecology_state,"territory":territory_state,"combat":{"strikes":sim.ecology.combat.strikes,"defenses":sim.ecology.combat.defenses,"interventions":sim.ecology.combat.interventions},"social":{"relations":encode(graph.get("social",sim.ecology.social.relations))},"scene":{"active":scenes.active.get("id","mixed_ocean"),"key":scenes.last_key,"manual":scenes.manual_id}}
	if sim.ecology.AdaptationExperiment.enabled() and sim.life.mode=="natural" and sim.ecology.environment_enabled:
		snapshot["adaptation"]=sim.ecology.adaptation_experiment.wire_snapshot(sim.creatures,sim.bundled_region_specs)
	return snapshot

static func has_fields(data: Dictionary,fields: Array) -> bool:
	for field in fields:
		if not data.has(field):
			return false
	return true

static func apply_fields(obj,data: Dictionary,fields: Array) -> void:
	for field in fields:
		var value: Variant=decode(data[field])
		var old: Variant=obj.get(field)
		if old is Array:
			old.assign(value)
		elif old is int:
			obj.set(field,int(value))
		else:
			obj.set(field,value)

static func compatible(obj,data: Dictionary,fields: Array) -> bool:
	for field in fields:
		var old: Variant=obj.get(field)
		var value: Variant=decode(data[field])
		if old is int or old is float:
			if not (value is int or value is float) or not is_finite(float(value)):
				return false
		elif typeof(old)!=typeof(value):
			return false
	return true

# Reject malformed encoded vectors before any decode or typed field assignment.
static func valid_tree(value:Variant,depth:int=0) -> bool:
	if depth>48:
		return false
	if value is float:
		return is_finite(value)
	if value is Dictionary:
		if value.has("$vec2"):
			var v:Variant=value["$vec2"]
			if value.size()!=1 or not v is Array or v.size()!=2:
				return false
			for n in v:
				if not (n is int or n is float) or not is_finite(float(n)) or absf(float(n))>1e12:
					return false
			return true
		for key in value:
			if not valid_tree(value[key],depth+1):
				return false
	elif value is Array:
		for item in value:
			if not valid_tree(item,depth+1):
				return false
	return true

# Prepare once, then publish at a main-thread simulation boundary. No second
# fallible decode/restore is performed against the live state.
static func prepare(sim,data:Dictionary,preserve_runtime:bool=false,diagnostic:Dictionary={}):
	diagnostic.clear()
	if not valid_tree(data):
		diagnostic["reason"]="invalid_tree"
		return null
	var candidate=sim.get_script().new()
	# Preserve the active world epoch's bounded capacity profile across the
	# detached restore candidate; a snapshot must not silently fall back to 100
	# while the running Pi is using an explicitly selected SCALE profile.
	candidate.runtime_capacity_limit=sim.runtime_capacity_limit
	# Bundled definitions are process-shared recursively read-only resources;
	# restoring a world must retain those references instead of allocating a
	# second full catalog.  Installed definitions remain copied by the restore
	# path because they are world-local signed-resource projections.
	candidate.bundled_region_specs=sim.bundled_region_specs
	if not restore_in_place(candidate,data.duplicate(true),diagnostic):
		return null
	# A legacy API-3 extension without the profile binding method may only
	# restore a world whose persisted tier equals its launch environment.  Do
	# this compatibility check while the live world is still untouched.
	if sim.native_motion.active() and not sim.native_motion.kernel.has_method("scale_bind_runtime_limit") and candidate.runtime_capacity_limit!=Capacity.runtime_limit():
		diagnostic["reason"]="bootstrap_native_capacity"
		return null
	# Runtime preferences are controlled by scene/ecology policy files, not the snapshot.
	for field in ["activity","breeding_rate","competition"]:
		candidate.life.set(field,sim.life.get(field))
	for field in ["migration_enabled","semi_open_enabled","disease_enabled","cycle_enabled","events_enabled"]:
		candidate.ecology.balance.set(field,sim.ecology.balance.get(field))
	candidate.ecology.combat.intensity=sim.ecology.combat.intensity
	candidate.ecology.habitat.set_scene_ecology(sim.ecology.habitat.scene_ecology)
	if preserve_runtime:
		for field in ["hunt_targets","pack_targets","guard_targets"]:
			candidate.ecology.set(field,sim.ecology.get(field).duplicate(true))
		candidate.ecology.combat.encounter_clock=sim.ecology.combat.encounter_clock
		candidate.ecology.combat.goals=sim.ecology.combat.goals.duplicate(true)
		candidate.ecology.social.group_targets=sim.ecology.social.group_targets.duplicate(true)
	return candidate

static func adopt(sim,candidate) -> bool:
	# Validate/bind the detached world's native capacity before publishing any
	# candidate fields. A stale extension must never leave a half-adopted world.
	if not sim.native_motion.bind_runtime_limit(candidate.runtime_capacity_limit):
		sim.lifecycle_fault=true
		return false
	for field in WORLD_FIELDS:
		sim.set(field,candidate.get(field))
	sim.life=candidate.life
	sim.ecology=candidate.ecology
	sim.cognition=candidate.cognition
	sim.runtime_capacity_limit=candidate.runtime_capacity_limit
	# Loose props are scene-local transient objects, never restored from a
	# previous world or copied across an adoption boundary.
	sim.micro_runtime.objects.configure(sim.micro_runtime.layout)
	sim.rng.state=candidate.rng.state
	sim.founder_counts=candidate.founder_counts.duplicate()
	sim.population_managed=candidate.population_managed
	sim.population_revision=candidate.population_revision
	sim.population_receipts=candidate.population_receipts
	sim.habitat_policy=candidate.habitat_policy
	sim.bootstrap_config=candidate.bootstrap_config
	sim.world_ready=candidate.world_ready
	sim.lifecycle_fault=false
	sim.visitor_capacity.clear()
	sim.shared_group_motion.clear()
	sim.region_index.clear()
	sim.region_index.sync(sim.creatures)
	sim.region_scheduler=candidate.region_scheduler
	sim.decision_tick=candidate.decision_tick
	sim.scale_lod.clear()
	sim.scale_lod.enabled=sim.scale_lod_enabled
	# Force decision/cache rebuild after a state replacement.
	sim.previous_signature.clear()
	sim.decision_ids.clear()
	sim.pursuit_cache.clear()
	sim.uuid_rows.clear()
	sim.static_profiles.clear()
	sim.habitat_refuges.clear()
	sim.previous_flags.clear()
	sim.current_flags.clear()
	# Canonical validated snapshot is the recovery source. Capable native
	# worlds publish all numeric domains and graph bindings together.
	if not sim.restore_native_world():
		if sim.native_motion.active() and sim.native_motion.kernel.has_method("resident_clear"):
			sim.native_motion.kernel.resident_clear()
		sim.life.rebuild_native_age(sim)
		sim.ecology.balance.bind_native_stocks(sim.native_motion)
		sim.ecology.habitat.column.bind_native(sim.native_motion,sim.ecology.nutrients)
		sim.ecology.bind_native_environment(sim.native_motion)
		sim.bind_native_membership()
		sim.bind_native_vitals()
		sim.bind_native_graph()
	# A reference/old-ABI runtime cannot carry forward positive restored
	# native opportunity. Detached staging must not become a live owner.
	var column=sim.ecology.habitat.column
	if not column.rows.is_empty() and (column.native_kernel==null or not column.native_kernel.has_method("water_boundary_checkpoint")):
		if not column.shared_boundary_budget.is_empty() or OS.get_environment("NEONOCEAN_SHARED_RESOURCE_FRAME")=="1":
			column.reset_shared_boundary()
	return true

static func restore(sim,data: Dictionary,diagnostic:Dictionary={}) -> bool:
	var candidate=prepare(sim,data,false,diagnostic)
	if candidate==null:
		return false
	return adopt(sim,candidate)

static func finite_range(value:Variant,lo:float,hi:float) -> bool:
	return (value is int or value is float) and is_finite(float(value)) and float(value)>=lo and float(value)<=hi

static func validate_life_extensions(row:Dictionary) -> bool:
	if row.has("health_history") and not Health.valid(row.health_history):
		return false
	if row.has("companion_name"):
		var name:Variant=row.companion_name
		if not name is String or name.length()>32 or name!=name.strip_edges():
			return false
		for i in range(name.length()):
			var cp:int=name.unicode_at(i)
			if cp<32 or (cp>=127 and cp<=159):
				return false
	for key in ["favorite","environment_risk","air_risk"]:
		if row.has(key) and not row[key] is bool:
			return false
	for key in ["companion_seconds","reproductive_ready_at","age_at_death","age_at_removal"]:
		if row.has(key) and not finite_range(row[key],0.0,1e15):
			return false
	return true

static func validate_runtime_fields(sim,w:Dictionary,l:Dictionary,e:Dictionary) -> bool:
	if not l.mode in ["view","pet","natural"] or not w.foods is Array or w.foods.size()>Capacity.RELEASE_FOOD:
		return false
	for name in ["oxygen","quality","nutrients"]:
		if not finite_range(e.get(name),0.0,100.0):
			return false
	for row in l.lineage.values():
		if not row is Dictionary or not row.get("parents") is Array or not row.get("children") is Array or not validate_life_extensions(row):
			return false
		if row.has("origin") and (not row.origin in ["founder","immigration","birth","unknown"] or (row.origin!="unknown" and (row.origin=="birth")!=not row.parents.is_empty())):
			return false
	var favorite_count:=0
	for row in l.lineage.values():
		favorite_count+=int(bool(row.get("favorite",false)))
	if favorite_count>Capacity.FAVORITES:
		return false
	var ids:Dictionary={}
	for c in w.creatures:
		if not c is Dictionary or not c.get("spec") is Dictionary or not c.get("genome") is Dictionary or not c.get("personality") is Dictionary or not c.get("parents") is Array:
			return false
		if not validate_life_extensions(c):
			return false
		var founder_count:Variant=c.get("founder_count",2)
		if not (founder_count is int or founder_count is float) or not is_finite(float(founder_count)) or founder_count!=int(founder_count) or founder_count<2 or founder_count>sim.runtime_capacity_limit:
			return false
		if not decode(c.get("pos")) is Vector2 or not decode(c.get("vel")) is Vector2:
			return false
		for name in ["health","energy","satiety","stress"]:
			if not finite_range(c.get(name),0.0,100.0):
				return false
		if not finite_range(c.get("age_seconds"),0.0,1e15) or not finite_range(c.get("id"),1.0,2147483647.0) or c.id!=int(c.id) or ids.has(int(c.id)):
			return false
		ids[int(c.id)]=true
		if not c.spec.get("id") is String or not c.spec.get("shape") is String or not c.spec.get("food") is Array or not c.spec.get("school") is bool:
			return false
		if not CognitionProfiles.valid_resident_population(c):
			return false
		for key in ["hue","size","speed","boldness"]:
			if not finite_range(c.genome.get(key),-1e12,1e12):
				return false
	if not finite_range(w.get("next_id"),1.0,2147483647.0) or w.next_id!=int(w.next_id):
		return false
	for id in ids:
		if int(w.next_id)<=id:
			return false
	for food in w.foods:
		if not food is Dictionary or not decode(food.get("pos")) is Vector2 or not finite_range(food.get("age"),0.0,1e12) or not finite_range(food.get("speed"),0.0,1e12) or not food.get("used") is bool:
			return false
	var reserved:int=0
	for pair in l.pairs:
		if not pair is Dictionary or not pair.get("a") is String or not pair.get("b") is String or pair.a==pair.b or not l.lineage.has(pair.a) or not l.lineage.has(pair.b) or not finite_range(pair.get("count"),1.0,float(sim.runtime_capacity_limit)) or pair.count!=int(pair.count):
			return false
		if pair.has("sharedBreedingOrigin") and not Life.Rendezvous.valid_origin(pair.sharedBreedingOrigin,pair.a,pair.b):
			return false
		reserved+=int(pair.count)
	for brood in l.broods:
		if not brood is Dictionary or not brood.get("parents") is Array or brood.parents.is_empty() or not brood.get("spec") is Dictionary or not decode(brood.get("pos")) is Vector2 or not finite_range(brood.get("count"),1.0,float(sim.runtime_capacity_limit)) or brood.count!=int(brood.count):
			return false
		var brood_founder_count:Variant=brood.get("founder_count",2)
		if not (brood_founder_count is int or brood_founder_count is float) or not is_finite(float(brood_founder_count)) or brood_founder_count!=int(brood_founder_count) or brood_founder_count<2 or brood_founder_count>sim.runtime_capacity_limit:
			return false
		if brood.has("sharedBreedingOrigin") and (brood.parents.size()!=2 or brood.has("sharedGestation") or not Life.Rendezvous.valid_origin(brood.sharedBreedingOrigin,brood.parents[0],brood.parents[1])):
			return false
		if brood.has("incubator"):
			var builtin_handoff:bool=brood.spec.get("id")=="emperor_penguin" and brood.get("nursery")=="ice"
			var authored_handoff:bool=brood.spec.get("reproduction",{}).get("eggIncubation")=="father" and brood.get("nursery") in ["ice","shore","deep","freshwater"] and Life.reproductive_policy({"spec":brood.spec})[1]==brood.get("nursery")
			if not (builtin_handoff or authored_handoff) or brood.get("kind")!="egg" or not brood.get("laid") is bool or brood.parents.size()!=2 or not brood.get("incubator") is String or brood.incubator!=brood.parents[1] or brood.get("carrier")!=(brood.parents[1] if brood.laid else brood.parents[0]):
				return false
		if brood.has("blocked_since") or brood.has("blocked_reason"):
			if not finite_range(brood.get("blocked_since"),0.0,float(l.clock)) or not brood.get("blocked_reason") in ["nursery_unavailable","birth_resources_or_placement"]:
				return false
		for uid in brood.parents:
			if not uid is String:
				return false
			if not l.lineage.has(uid) and (not brood.has("sharedGestation") or not brood.sharedGestation is Dictionary or uid!=brood.sharedGestation.get("father")):
				return false
		if brood.has("sharedGestation") and (not brood.has("geneticsVersion") or OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR").is_empty()):
			return false
		if brood.has("sharedGestation"):
			for resident in w.creatures:
				if resident.uuid==brood.sharedGestation.get("father") or resident.uuid==brood.sharedGestation.get("childUUID"):
					return false
		if brood.has("geneticsVersion") and (brood.geneticsVersion!=Life.Genetics.VERSION or not Life.Genetics.valid_parent_sources(brood,l.lineage)):
			return false
		reserved+=int(brood.count)
	return w.creatures.size()+reserved<=sim.runtime_capacity_limit and l.lineage.size()+reserved<=Capacity.LINEAGE

static func restore_in_place(sim,data: Dictionary,diagnostic:Dictionary={}) -> bool:
	if data.get("schemaVersion")!=1:
		diagnostic["reason"]="schema_version_1"
		return false
	var profile_version: Variant=data.get("lifeProfileVersion",1)
	if not (profile_version is int or profile_version is float) or not is_finite(float(profile_version)) or profile_version!=int(profile_version) or profile_version<1 or profile_version>Life.PROFILE_VERSION:
		diagnostic["reason"]="life_profile_version_2"
		return false
	for k in ["world","life","ecology","territory","social","scene"]:
		if not data.get(k) is Dictionary:
			diagnostic["reason"]="required_section_3"
			return false
	var bootstrap: Variant=data.get("bootstrap",{})
	if not bootstrap is Dictionary:
		diagnostic["reason"]="bootstrap_4"
		return false
	if not bootstrap.is_empty() and (not bootstrap.get("config") is Dictionary or not bootstrap.get("requestId") is String or not bootstrap.has("modeRevision") or not bootstrap.has("lifetimeRevision")):
		diagnostic["reason"]="bootstrap_5"
		return false
	# A snapshot carries the world profile selected at first generation.  Bind
	# it before validating resident, lineage, pair, and brood capacities so a
	# world created at 200/300/etc. is not accidentally restored with the
	# process-default 100-resident ceiling (and vice versa).
	var snapshot_limit:int=sim.runtime_capacity_limit
	var bootstrap_config:Variant=bootstrap.get("config",{})
	if bootstrap_config is Dictionary and bootstrap_config.has("worldCapacity"):
		var requested_capacity:Variant=bootstrap_config.get("worldCapacity")
		if not (requested_capacity is int or requested_capacity is float) or not is_finite(float(requested_capacity)) or requested_capacity!=int(requested_capacity) or not Capacity.is_supported_profile(int(requested_capacity)):
			diagnostic["reason"]="bootstrap_capacity_profile"
			return false
		snapshot_limit=Capacity.runtime_limit(int(requested_capacity))
	var recorded_capacity:Variant=bootstrap.get("runtimeCapacity",null)
	if recorded_capacity!=null:
		if not (recorded_capacity is int or recorded_capacity is float) or not is_finite(float(recorded_capacity)) or recorded_capacity!=int(recorded_capacity) or not Capacity.is_supported_profile(int(recorded_capacity)):
			diagnostic["reason"]="bootstrap_runtime_capacity"
			return false
		if bootstrap_config is Dictionary and bootstrap_config.has("worldCapacity") and int(recorded_capacity)!=int(bootstrap_config.worldCapacity):
			diagnostic["reason"]="bootstrap_capacity_mismatch"
			return false
		if not (bootstrap_config is Dictionary and bootstrap_config.has("worldCapacity")):
			snapshot_limit=Capacity.runtime_limit(int(recorded_capacity))
	sim.runtime_capacity_limit=snapshot_limit
	if not sim.native_motion.bind_runtime_limit(snapshot_limit):
		diagnostic["reason"]="bootstrap_native_capacity"
		return false
	var w: Dictionary=data.world
	if w.has("regionLayout") and not Regions.valid_layout(w.regionLayout):
		diagnostic["reason"]="region_layout_6"
		return false
	var l: Dictionary=data.life
	var e: Dictionary=data.ecology
	var t: Dictionary=data.territory
	if not has_fields(w,WORLD_FIELDS+["rng"]) or not has_fields(l,LIFE_FIELDS+["rng"]) or not has_fields(e,ECO_FIELDS) or not has_fields(t,TERRITORY_FIELDS) or not data.social.get("relations") is Dictionary:
		diagnostic["reason"]="required_fields_7"
		return false
	if not w.creatures is Array or w.creatures.size()>sim.runtime_capacity_limit or not l.lineage is Dictionary or l.lineage.size()>Capacity.LINEAGE:
		diagnostic["reason"]="capacity_8"
		return false
	if not w.rng is String or not l.rng is String or not w.rng.is_valid_int() or not l.rng.is_valid_int() or str(int(w.rng))!=w.rng or str(int(l.rng))!=l.rng:
		diagnostic["reason"]="rng_9"
		return false
	if not compatible(sim,w,WORLD_FIELDS) or not compatible(sim.life,l,LIFE_FIELDS) or not compatible(sim.ecology,e,ECO_FIELDS) or not compatible(sim.ecology.territory,t,TERRITORY_FIELDS):
		diagnostic["reason"]="field_types_10"
		return false
	# Restore the exact numeric representation before checking the parent
	# source contract and binding the native graph. Old snapshots are valid.
	var exact_residents:Dictionary={}
	var exact_lineage:Dictionary={}
	for c in w.creatures:
		if c is Dictionary and c.has("genomeF64") and c.get("uuid") is String:
			exact_residents[c.uuid]=true
		if not c is Dictionary or not Life.Genetics.restore_exact(c,"genome"):
			diagnostic["reason"]="resident_genome_f64"
			return false
	for uid in l.lineage:
		var row:Variant=l.lineage[uid]
		if row is Dictionary and row.has("genomeF64"):
			exact_lineage[uid]=true
		if not row is Dictionary or not Life.Genetics.restore_exact(row,"genome"):
			diagnostic["reason"]="lineage_genome_f64"
			return false
	if not l.broods is Array:
		diagnostic["reason"]="brood_genome_f64"
		return false
	for brood in l.broods:
		if not brood is Dictionary or not Life.Genetics.restore_exact(brood,"genome_a") or not Life.Genetics.restore_exact(brood,"genome_b"):
			diagnostic["reason"]="brood_genome_f64"
			return false
		if brood.has("sharedGestation") and (not brood.sharedGestation is Dictionary or not Life.Genetics.restore_exact(brood.sharedGestation,"genome")):
			diagnostic["reason"]="shared_remote_genome_f64"
			return false
	if not validate_runtime_fields(sim,w,l,e):
		diagnostic["reason"]="runtime_fields_11"
		return false
	var credit: Variant=l.get("age_credit",l.accumulator)
	if l.time_scale!=int(l.time_scale) or l.time_scale<1 or l.time_scale>Life.MAX_TIME_SCALE or l.accumulator<0.0 or l.accumulator>=1.0:
		diagnostic["reason"]="life_clock_12"
		return false
	if not (credit is int or credit is float) or not is_finite(float(credit)) or credit<0.0 or credit>float(l.accumulator)*Life.MAX_TIME_SCALE+0.000001:
		diagnostic["reason"]="life_clock_13"
		return false
	if not e.detritus is Array or e.detritus.size()>96:
		diagnostic["reason"]="detritus_14"
		return false
	for item in e.detritus:
		if not item is Dictionary:
			diagnostic["reason"]="snapshot_field_15"
			return false
		var amount:Variant=item.get("amount")
		if not (amount is int or amount is float) or not is_finite(float(amount)) or amount<0.0 or amount>25.0:
			diagnostic["reason"]="numeric_amount_16"
			return false
	for brood in l.broods:
		if not brood is Dictionary:
			diagnostic["reason"]="brood_17"
			return false
		if brood.has("nursery") and (not brood.get("spec") is Dictionary or not brood.nursery in ["ice","shore","deep","freshwater"] or not brood.get("laid") is bool or Life.reproductive_policy({"spec":brood.spec})[1]!=brood.nursery):
			diagnostic["reason"]="brood_18"
			return false
	var seen: Dictionary={}
	for c in w.creatures:
		if not c is Dictionary or not c.get("uuid") is String or seen.has(c.uuid) or not l.lineage.has(c.uuid):
			diagnostic["reason"]="resident_identity_19"
			return false
		# Exact-format rows must not disagree with registered lineage even
		# when both individual binary64 projections are internally valid.
		# Legacy unversioned decimal-only rows keep their existing admission.
		if exact_residents.has(c.uuid) or exact_lineage.has(c.uuid):
			var record:Dictionary=l.lineage[c.uuid]
			if not Life.Genetics.equal_genome(c.get("genome"),record.get("genome")) or record.get("species_id")!=c.get("spec",{}).get("id"):
				diagnostic["reason"]="resident_lineage_genome_mismatch"
				return false
		if c.has("birth_origin"):
			if not c.birth_origin in ["founder","immigration","birth","unknown"] or l.lineage[c.uuid].get("origin")!=c.birth_origin or (c.birth_origin!="unknown" and (c.birth_origin=="birth")!=not c.parents.is_empty()):
				diagnostic["reason"]="resident_origin"
				return false
		var acclimation:Variant=c.get("thermal_acclimation",0.0)
		if not (acclimation is int or acclimation is float) or not is_finite(float(acclimation)) or absf(float(acclimation))>1.5:
			diagnostic["reason"]="thermal_acclimation_20"
			return false
		var load:Variant=c.get("parasite_load",0.0)
		if not (load is int or load is float) or not is_finite(float(load)) or float(load)<0.0 or float(load)>1.0:
			diagnostic["reason"]="snapshot_field_21"
			return false
		var juvenile:Variant=c.get("parasite_juvenile",0.0)
		if not (juvenile is int or juvenile is float) or not is_finite(float(juvenile)) or juvenile<0.0 or float(juvenile)+float(load)>1.000001:
			diagnostic["reason"]="snapshot_field_22"
			return false
		for key in ["digest_mass","gut_waste","structural_mass","body_growth_target"]:
			var amount:Variant=c.get(key,0.0)
			if not (amount is int or amount is float) or not is_finite(float(amount)) or amount<0.0 or (key=="gut_waste" and amount>25.0) or (key=="structural_mass" and amount>10000.0) or (key=="body_growth_target" and amount>1.0):
				diagnostic["reason"]="numeric_amount_23"
				return false
		var recovery:Variant=c.get("air_recovery",0.0)
		if not (recovery is int or recovery is float) or not is_finite(float(recovery)) or recovery<0.0 or recovery>float(c.spec.get("physiology",{}).get("recoverySeconds",3.0)):
			diagnostic["reason"]="air_recovery_24"
			return false
		var air:Variant=c.get("air_seconds",0.0)
		if not (air is int or air is float) or not is_finite(float(air)) or air<0.0 or air>600.0:
			diagnostic["reason"]="air_seconds_25"
			return false
		seen[c.uuid]=true
	apply_fields(sim,w,WORLD_FIELDS)
	# apply_fields decodes fresh dictionaries; seal the actual resident
	# projection, not the detached input that is about to be discarded.
	for resident in sim.creatures:
		if Life.Genetics.valid_genome(resident.get("genome")):
			resident.genome.make_read_only()
	sim.region_index.clear()
	if not sim.region_index.sync(sim.creatures):
		diagnostic["reason"]="region_membership_26"
		return false
	sim.region_scheduler.clear()
	sim.decision_tick=0
	if w.has("regionRuntime"):
		if not RegionScheduler.valid_state(w.regionRuntime) or not sim.region_scheduler.restore(w.regionRuntime):
			diagnostic["reason"]="region_scheduler_27"
			return false
		sim.decision_tick=int(w.regionRuntime.tick)
	# Optional additions retain compatibility with existing schema-1 saves.
	var managed:Variant=w.get("population_managed",{})
	var receipts:Variant=w.get("population_receipts",{})
	var rev:Variant=w.get("population_revision",0)
	if not managed is Dictionary or managed.size()>128 or not receipts is Dictionary or receipts.size()>32 or not (rev is int or rev is float) or not is_finite(float(rev)) or rev!=int(rev) or rev<0 or rev>2147483646:
		diagnostic["reason"]="population_metadata_28"
		return false
	var policy:Variant=w.get("habitat_policy","strict")
	if not policy is String or not sim.HABITAT_POLICIES.has(policy):
		diagnostic["reason"]="habitat_policy_29"
		return false
	sim.habitat_policy=policy
	sim.ecology.mixing_policy=policy
	sim.population_managed=managed
	# Restore integer fields exactly as they were before JSON serialization.
	for request in receipts:
		var entry:Variant=receipts[request]
		if not entry is Dictionary or not entry.get("fingerprint") is Dictionary or not entry.get("reply") is Dictionary:
			diagnostic["reason"]="snapshot_field_30"
			return false
		var fp:Dictionary=entry.fingerprint
		var reply:Dictionary=entry.reply
		for value in [fp.get("revision"),reply.get("revision")]:
			if not (value is int or value is float) or not is_finite(float(value)) or value!=int(value) or value<0 or value>2147483646:
				diagnostic["reason"]="snapshot_field_31"
				return false
		if reply.get("ok")!=true or int(reply.revision)!=int(fp.revision)+1 or int(reply.revision)>int(rev):
			diagnostic["reason"]="snapshot_field_32"
			return false
		fp.revision=int(fp.revision)
		if fp.has("worldEpoch"):
			var epoch:Variant=fp.worldEpoch
			if not fp.get("worldId") is String or not fp.get("ownerHash") is String or fp.ownerHash.length()!=64 or not (epoch is int or epoch is float) or not is_finite(float(epoch)) or epoch!=int(epoch) or epoch<0 or epoch>2147483646:
				diagnostic["reason"]="snapshot_field_33"
				return false
			fp.worldEpoch=int(epoch)
		reply.revision=int(reply.revision)
		if fp.get("op")=="population_expand":
			var expansion:=preload("res://core/scale_expansion.gd").normalize(fp.get("additions"))
			if expansion.is_empty():
				diagnostic["reason"]="snapshot_field_34"
				return false
			fp.additions=expansion
			var total:=0
			for sid in expansion:
				total+=int(expansion[sid])
			if not reply.get("affected") is Array or reply.affected.size()!=total:
				diagnostic["reason"]="snapshot_field_35"
				return false
			var unique:Dictionary={}
			for uid in reply.affected:
				if not uid is String or uid.length()!=36 or unique.has(uid):
					diagnostic["reason"]="snapshot_field_36"
					return false
				unique[uid]=true
		if fp.has("count"):
			var count:Variant=fp.count
			if not (count is int or count is float) or not is_finite(float(count)) or count!=int(count) or count<1 or count>12:
				diagnostic["reason"]="snapshot_field_37"
				return false
			fp.count=int(count)
	sim.population_receipts=receipts
	sim.population_revision=int(rev)
	apply_fields(sim.life,l,LIFE_FIELDS)
	# Derived hint only; canonical life rows are validated independently.
	var native_layout: Variant=l.get("nativeAgeLayout",{})
	sim.life.restored_age_layout=native_layout.duplicate() if native_layout is Dictionary and native_layout.size()<=sim.runtime_capacity_limit else {}
	# Legacy schema-1 events have no sequence. They are a retained prefix;
	# once a sequence exists, every following event must increase strictly.
	var sequence: Variant=l.get("event_sequence",0)
	if not finite_range(sequence,0.0,1e15) or sequence!=int(sequence):
		diagnostic["reason"]="event_sequence_38"
		return false
	var previous_sequence:=0
	for event in sim.life.events:
		if event.has("sequence"):
			var value: Variant=event.sequence
			if not finite_range(value,1.0,float(sequence)) or value!=int(value) or int(value)<=previous_sequence:
				diagnostic["reason"]="event_sequence_39"
				return false
			previous_sequence=int(value)
		elif previous_sequence>0:
			diagnostic["reason"]="event_sequence_40"
			return false
	if previous_sequence!=int(sequence):
		diagnostic["reason"]="event_sequence_41"
		return false
	sim.life.event_sequence=int(sequence)
	# Optional credit preserves the age of a partial tick across saves.
	sim.life.age_credit=float(l.get("age_credit",sim.life.accumulator))
	var reproductive:Variant=l.get("reproduction_credit",minf(sim.life.age_credit,sim.life.accumulator*Life.MAX_REPRODUCTION_SCALE))
	if not finite_range(reproductive,0.0,sim.life.accumulator*Life.MAX_REPRODUCTION_SCALE+0.000001):
		diagnostic["reason"]="reproduction_credit_42"
		return false
	sim.life.reproduction_credit=float(reproductive)
	if profile_version==1:
		for c in sim.creatures:
			Life.migrate_legacy_age(c)
	if profile_version<Life.PROFILE_VERSION:
		for c in sim.creatures:
			if profile_version<3 or not Life.V3_IDS.has(str(c.spec.get("id",""))):
				Life.migrate_real_age(c)
	# Derived phase is never trusted from disk; old schema-1 snapshots work.
	for c in sim.creatures:
		c.growth_phase=Life.growth_stage(c)
	apply_fields(sim.ecology,e,ECO_FIELDS)
	apply_fields(sim.ecology.territory,t,TERRITORY_FIELDS)
	sim.ecology.social.relations=decode(data.social.relations)
	var combat: Dictionary=data.get("combat",{}) if data.get("combat",{}) is Dictionary else {}
	for key in ["strikes","defenses","interventions"]:
		var value: Variant=combat.get(key,0)
		if value is int or value is float:
			sim.ecology.combat.set(key,clampi(int(value),0,2147483647))
	sim.rng.state=int(w.rng)
	sim.life.rng.state=int(l.rng)
	if data.has("balance"):
		if not data.balance is Dictionary or not sim.ecology.balance.restore(data.balance):
			diagnostic["reason"]="balance_43"
			return false
		if not sim.ecology.balance.ledger.restore(data.balance.get("resourceLedger"),sim.ecology.balance.stock_total(),sim.ecology.waste_total()):
			diagnostic["reason"]="resource_ledger_44"
			return false
	else:
		sim.ecology.balance.reset()
		sim.ecology.balance.ledger.reset(sim.ecology.balance.stock_total(),sim.ecology.waste_total())
	if not sim.ecology.balance.restore_oxygen(data.get("balance",{}).get("oxygenFlow"),float(sim.ecology.oxygen)):
		diagnostic["reason"]="oxygen_ledger_45"
		return false
	var body_total:=0.0
	var balance_data:Dictionary=data.get("balance",{})
	var recorded_masses:Variant=balance_data.get("bodyShadowMasses")
	var has_mass_index:bool=balance_data.has("bodyShadowMasses")
	if has_mass_index and (not recorded_masses is Dictionary or recorded_masses.size()!=sim.creatures.size() or not balance_data.has("bodyShadowCurrent") or not balance_data.get("bodyShadow") is Dictionary):
		diagnostic["reason"]="body_index_46"
		return false
	for c in sim.creatures:
		var mass:float=sim.ecology.Balance.structural_mass(c)
		if not finite_range(mass,0.0,10000.0):
			diagnostic["reason"]="body_mass_47"
			return false
		# Freeze legacy fallback at the measured opening, not a future age stage.
		if has_mass_index:
			# An indexed snapshot must contain the actual persisted field. In
			# particular a proxy cannot silently discard nonzero raw tissue.
			var persisted:Variant=c.get("structural_mass")
			if not finite_range(persisted,0.0,10000.0) or absf(float(persisted)-mass)>maxf(1e-8,mass*1e-12):
				diagnostic["reason"]="body_mass_48"
				return false
			var recorded:Variant=recorded_masses.get(c.uuid)
			if not finite_range(recorded,0.0,10000.0) or absf(float(recorded)-mass)>maxf(1e-8,mass*1e-12):
				diagnostic["reason"]="body_index_49"
				return false
		c.structural_mass=mass
		body_total+=mass
	if has_mass_index:
		var recorded_total:Variant=balance_data.get("bodyShadowCurrent")
		if not finite_range(recorded_total,0.0,1000000.0) or absf(float(recorded_total)-body_total)>maxf(1e-8,body_total*1e-12):
			diagnostic["reason"]="body_total_50"
			return false
	if not sim.ecology.balance.body_shadow.restore(balance_data.get("bodyShadow"),body_total):
		diagnostic["reason"]="body_ledger_51"
		return false
	var material:Variant=data.get("balance",{}).get("materialLedger")
	if not sim.ecology.balance.material.restore(material,sim.creatures,float(sim.ecology.nutrients),sim.ecology.balance.stock_total(),sim.ecology.waste_total()):
		diagnostic["reason"]="material_ledger_52"
		return false
	if bootstrap.has("initialCount"):
		var initial:Variant=bootstrap.initialCount
		if not finite_range(initial,1.0,float(sim.runtime_capacity_limit)) or initial!=floor(float(initial)) or (bootstrap.get("config",{}).has("initialCount") and initial!=bootstrap.config.initialCount):
			diagnostic["reason"]="bootstrap_53"
			return false
	sim.bootstrap_config=bootstrap.duplicate(true)
	if not sim.ecology.habitat.restore(data.get("regionalEnvironment"),str(bootstrap.get("config",{}).get("biomeId",""))):
		diagnostic["reason"]="bootstrap_54"
		return false
	if sim.ecology.habitat.vent_enabled!=bool(bootstrap.get("config",{}).get("ventField",false)):
		diagnostic["reason"]="bootstrap_55"
		return false
	if sim.ecology.habitat.active():
		var regional:Variant=data.get("regionalEnvironment")
		var column:Variant=regional.get("waterColumn") if regional is Dictionary else null
		if column is Array and column.is_empty():
			column=null
		if not sim.ecology.habitat.column.restore(column,sim.ecology.habitat.bands(),float(sim.ecology.nutrients)):
			diagnostic["reason"]="water_column_56"
			return false
		if not sim.ecology.habitat.column.restore_shared_boundary(regional.get("sharedBoundaryBudget") if regional is Dictionary else null):
			diagnostic["reason"]="shared_boundary_budget"
			return false
	elif data.get("regionalEnvironment") is Dictionary and data.regionalEnvironment.has("sharedBoundaryBudget"):
		diagnostic["reason"]="shared_boundary_inactive"
		return false
	sim.ecology.sync_region(sim)
	sim.life.reconcile_reproductive_policy(sim)
	# Old shape-based transient goals are never restored into the new policy.
	sim.ecology.hunt_targets.clear()
	sim.ecology.pack_targets.clear()
	sim.ecology.guard_targets.clear()
	if not sim.cognition.restore(data.get("cognition"),sim.creatures,sim.cognition.clock_for(sim),sim.decision_tick):
		diagnostic["reason"]="cognition_57"
		return false
	if not sim.ecology.adaptation_experiment.restore(data.get("adaptation"),sim.creatures,sim.bundled_region_specs):
		diagnostic["reason"]="adaptation_owner_or_schema"
		return false
	if sim.life.mode!="natural" or not sim.ecology.environment_enabled:
		sim.ecology.adaptation_experiment.clear()
	# Collapse repeated immutable catalog payloads after all resident and brood
	# fields have been adopted. Dynamic rows remain independent.
	if sim.has_method("canonicalize_runtime_species"):
		sim.canonicalize_runtime_species()
	sim.world_ready=true
	return true

static func compensate(sim,seconds: float,enabled: bool) -> int:
	# Opt-in bounded wall time, age only. Never replay metabolism or births.
	if not enabled or sim.life.mode=="view" or not is_finite(seconds) or seconds<=0.0:
		return 0
	var count:=floori(minf(seconds,300.0))
	sim.life.advance_offline_age(sim,float(count))
	return count
