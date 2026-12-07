extends RefCounted
const Graph=preload("res://core/world_graph.gd")
const BundledCatalog=preload("res://core/bundled_species_catalog.gd")
const Capacity=preload("res://core/capacity_contract.gd")
const Visitors=preload("res://core/visitor_capacity.gd")
# Transient projection only, never part of local creature, lineage or stock roots.
var visitor_capacity=Visitors.new()
const SharedGroupMotion=preload("res://core/shared_group_motion.gd")
var shared_group_motion:Dictionary={}
const MicroRuntime=preload("res://core/micro_runtime.gd")
var micro_runtime=MicroRuntime.new()
const Cognition=preload("res://core/cognition_runtime.gd")
const CognitionProfiles=preload("res://core/cognition_profiles.gd")
var cognition=Cognition.new()
var graph_kernel=null
var lifecycle_fault:=false
var journal_session:String=""
var journal_generation:int=0
static var journal_lock=Mutex.new()
static var journal_serial:int=0
const Vitals=preload("res://core/vital_state.gd")
## Fixed-step state, independent of rendering. All coordinates are logical pixels.
signal ocean_event(event: Dictionary)
const Life = preload("res://core/life_engine.gd")
var life = Life.new()
const StageDiet=preload("res://core/life_stage_diet.gd")
const Ecology = preload("res://core/ecosystem_engine.gd")
var ecology = Ecology.new()
const Grid = preload("res://core/spatial_grid.gd")
const Behavior = preload("res://core/ocean_behavior.gd")
const ScienceRules=preload("res://core/science_rules.gd")
var science_rules=ScienceRules.new()
var grid = Grid.new()
const Regions=preload("res://core/region_index.gd")
const ScaleLOD=preload("res://core/scale_lod.gd")
var region_index=Regions.new()
var scale_lod=ScaleLOD.new()
# Release capacity remains 100 by default.  A bounded SCALE profile can opt in
# through Capacity.runtime_limit(); the selected limit is captured per world
# epoch so a live world cannot change capacity halfway through a transaction.
## Implemented development controls are enabled unless explicitly disabled.
## Supervisor still supplies "1"; direct supported launches now match it.
var scale_lod_enabled:=OS.get_environment("NEONOCEAN_SCALE_SIM_LOD")!="0"
var scale_region_budget_enabled:=OS.get_environment("NEONOCEAN_SCALE_REGION_BUDGET")!="0"
const RegionScheduler=preload("res://core/region_scheduler.gd")
const RegionBudget=preload("res://core/region_budget.gd")
var region_scheduler=RegionScheduler.new()
var food_grid=Grid.new()
var tick_us: int=0
var movement_us: int=0
var ecology_us: int=0
var life_us: int=0
var positions: Array[Vector2]=[]
var velocities: Array[Vector2]=[]
var food_positions: Array[Vector2]=[]
var live: Dictionary={}
var shape_diets: Array=[]
var shapes: Array[String]=[]
var species_ids: Array[String]=[]
var predators: Array[bool]=[]
var hungry: Array[bool]=[]
const NeighborSolver=preload("res://core/neighbor_solver.gd")
var neighbor_solver=NeighborSolver.new()
var parallel_neighbors:=OS.get_environment("NEONOCEAN_PARALLEL")=="1"
var schooling: Array[bool]=[]
var escape: Array[bool]=[]
var eligible: Array[bool]=[]
# Decision cadence only; motion, contacts and ecology retain fixed 30Hz ticks.
var decision_interval:=clampi(int(OS.get_environment("NEONOCEAN_AI_INTERVAL")) if OS.has_environment("NEONOCEAN_AI_INTERVAL") else 3,1,4)
var decision_tick:=0
# Current-tick steering evidence; never a decision input.
var observe_decisions:Dictionary={}
# Experimental background cached steering only; all motion/physiology ticks remain fixed.
var background_steering_interval:int=0
var background_previous_lod:bool=false
var background_previous_region_budget:bool=false
var background_steering_audit:Dictionary={}
var background_clock_audit=ScaleLOD.new()
var previous_signature: Array=[]
var decision_ids: Array=[]
var food_by_kind: Dictionary={}
var food_kind_grids: Dictionary={}
var pursuit_cache: Dictionary={}
# Snapshot-local rows resolve durable UUIDs. Never store a mutable row as identity.
var uuid_rows: Dictionary={}
# Ephemeral, bounded by live individuals; recalculated on ecology cadence.
var habitat_refuges:Dictionary={}
var native_food_positions:=PackedVector2Array()
var native_food_kinds:=PackedInt32Array()
var native_food_used:=PackedInt32Array()
var extended_backend:=false
var food_query_us:=0
var pursuit_us:=0
var snapshot_us:=0
var food_index_us:=0
var behavior_us:=0
var integration_us:=0
var native_us:=0
var native_batch_calls:=0
var native_scalar_calls:=0
var indexed_neighbors_used:=false
var exact_neighbors_used:=false
const NativeMotion=preload("res://core/native_motion.gd")
var native_motion=NativeMotion.new()
var membership_kernel=null
var vitals_kernel=null
var resident_motion_enabled:=false
var native_backend: String="gdscript"
var runtime_capacity_limit:int=Capacity.RELEASE_RESIDENTS
var shape_codes:=PackedInt32Array()
var species_codes:=PackedInt32Array()
var diet_masks:=PackedInt32Array()
var speeds:=PackedFloat64Array()
var phases:=PackedFloat64Array()
var directions:=PackedFloat64Array()
var native_positions:=PackedVector2Array()
var native_velocities:=PackedVector2Array()
var native_desired:=PackedVector2Array()
var static_profiles: Dictionary={}
## One immutable definition per species/resource version.  Resident rows keep
## their own dynamic state; only the static catalog payload is shared.
var species_spec_pool: Dictionary={}
## Founder population is a world-local quota input, not part of the immutable
## species definition. This keeps shared rows compact without changing the
## reproduction ceiling established by a bundled or installed population.
var founder_counts: Dictionary={}
var species_numbers: Dictionary={}
var next_species_number:=0
var previous_flags:=PackedInt32Array()
var current_flags:=PackedInt32Array()
const SIZE := Vector2(1280, 720)
const STEP := 1.0 / 30.0
const MAX_FOOD := Capacity.RELEASE_FOOD
const FOOD_TYPES := ["flake", "meat", "krill", "shrimp", "plankton"]
var creatures: Array[Dictionary] = []
var foods: Array[Dictionary] = []
var rng := RandomNumberGenerator.new()
var elapsed: float = 0.0
var consumed: int = 0
var next_id: int = 1
var current := Vector2.ZERO

var world_ready: bool=true
var bootstrap_config: Dictionary={}

func setup(seed_value: int = 42,spawn_defaults: bool=true) -> bool:
	# A new world epoch is an explicit teardown, not a vent refill.
	if graph_kernel!=null and graph_kernel.has_method("graph_clear"):
		graph_kernel.graph_clear()
	graph_kernel=null
	lifecycle_fault=false
	visitor_capacity.clear()
	shared_group_motion.clear()
	micro_runtime.clear()
	cognition.clear()
	science_rules.clear()
	region_index.clear()
	region_scheduler.clear()
	scale_lod.clear()
	observe_decisions.clear()
	scale_lod.enabled=scale_lod_enabled
	world_ready=spawn_defaults
	runtime_capacity_limit=Capacity.runtime_limit()
	bootstrap_config.clear()
	native_motion.start()
	native_motion.bind_runtime_limit(runtime_capacity_limit)
	native_backend=native_motion.backend
	static_profiles.clear()
	species_spec_pool.clear()
	founder_counts.clear()
	species_numbers.clear()
	next_species_number=0
	previous_flags.clear()
	current_flags.clear()
	rng.seed = seed_value
	life.reset(seed_value)
	ecology.reset()
	ecology.balance.bind_native_stocks(native_motion)
	ecology.habitat.column.bind_native(native_motion,ecology.nutrients)
	ecology.bind_native_environment(native_motion)
	creatures.clear()
	bind_native_membership()
	bind_native_vitals()
	bind_native_graph()
	installed_specs.clear()
	population_managed.clear()
	population_receipts.clear()
	population_revision=0
	habitat_policy="strict"
	foods.clear()
	previous_signature.clear()
	decision_ids.clear()
	pursuit_cache.clear()
	uuid_rows.clear()
	habitat_refuges.clear()
	decision_tick=0
	elapsed = 0.0
	consumed = 0
	next_id = 1
	current=Vector2.ZERO
	# All world instances use the process-shared frozen catalog.  Dynamic
	# population counts are read before canonicalisation and never written back
	# to the pooled definition, so worlds remain isolated while static payloads
	# are retained once per resource version.
	var shared:=BundledCatalog.load_shared()
	if shared.is_empty():
		return false
	bundled_region_specs=shared
	if spawn_defaults:
		for spec in bundled_region_specs.values():
			_spawn_species(spec)
	return region_index.sync(creatures)

const MAX_VISIBLE_CREATURES := Capacity.RELEASE_RESIDENTS
var installed_specs: Dictionary = {}
# Explicitly managed species are not replenished by scene/OTA defaults.
var population_managed: Dictionary = {}
var population_revision: int = 0
var population_receipts: Dictionary = {}

func introduce_combat_species() -> void:
	if not world_ready or not bootstrap_config.is_empty():
		return
	var known: Dictionary={}
	for record in life.lineage.values():
		known[record.species_id]=true
	for spec in BundledCatalog.load_shared().values():
		if spec.id in ["humpback_whale","pilot_whale","sperm_whale"] and not population_managed.has(spec.id) and not known.has(spec.id) and life.available(self)>=int(spec.count):
			_spawn_species(spec)

func _graph_binding_roots() -> Dictionary:
	var roots:Dictionary={"lineage":life._lineage,"events":life._events,"pairs":life._pairs,"broods":life._broods,"social":ecology.social._relations,"sites":ecology.territory._sites,"contests":ecology.territory._contests,"cooldowns":ecology.territory._cooldowns,"retreats":ecology.territory._retreats,"detritus":ecology._detritus,"environmentHistory":ecology.habitat._event_history,"environmentPhases":ecology.habitat._phases,"ventReagents":ecology.habitat._vent_reagents,"oxygenFlow":ecology.balance._oxygen_flow}
	# Keep 14-root ABI compatibility when running a previous extension.
	if native_motion.active() and native_motion.kernel.has_method("bed_commit"):
		roots["bed"]=ecology.habitat.bed._graph_binding_root()
	return roots

func bind_auxiliary() -> void:
	var kernel=graph_kernel
	ecology.habitat.graph_kernel=kernel
	ecology.habitat.bed.graph_kernel=kernel if kernel!=null and kernel.has_method("bed_commit") else null
	ecology.balance.graph_kernel=kernel
	ecology.habitat.aux_kernel=null
	ecology.balance.aux_kernel=null
	if kernel!=null and kernel.has_method("aux_sync"):
		var opening:Dictionary=ecology.habitat.auxiliary_opening()
		opening.merge({"hazard_kind":ecology.balance.hazard_kind,"hazard_until":ecology.balance.hazard_until,"hazard_count":ecology.balance.hazard_count})
		if kernel.aux_sync(opening):
			ecology.habitat.aux_kernel=kernel
			ecology.balance.aux_kernel=kernel

func renew_journal_scope() -> void:
	# Keep the V1 decimal:decimal wire format, but allocate monotonically
	# across contexts rather than assuming microsecond timestamps are unique.
	journal_lock.lock()
	journal_serial=maxi(journal_serial+1,Time.get_ticks_usec())
	journal_session=str(OS.get_process_id())+":"+str(journal_serial)
	journal_lock.unlock()
	journal_generation=0
	if native_motion.active() and native_motion.kernel.has_method("renew_read_scope"):
		journal_generation=int(native_motion.kernel.renew_read_scope())

func bind_native_graph() -> void:
	graph_kernel=null
	renew_journal_scope()
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and native_motion.active():
		var kernel=native_motion.kernel
		if kernel.has_method("graph_bind") and kernel.has_method("graph_mutate") and kernel.has_method("graph_checkpoint") and kernel.graph_bind(_graph_binding_roots(),rng,life.rng):
			graph_kernel=kernel
	life.graph_kernel=graph_kernel
	ecology.graph_kernel=graph_kernel
	ecology.social.graph_kernel=graph_kernel
	ecology.territory.graph_kernel=graph_kernel
	bind_auxiliary()

func graph_consistent() -> bool:
	if lifecycle_fault:
		return false
	if graph_kernel==null or not graph_kernel.has_method("graph_verify"):
		return true
	if graph_kernel.has_method("graph_verify_roots"):
		if not graph_kernel.graph_verify_roots(_graph_binding_roots()):
			return false
		# Detect detached auxiliary owners as well as replaced graph handles.
		if ecology.habitat.aux_kernel!=graph_kernel or ecology.balance.aux_kernel!=graph_kernel:
			return false
		var opening:Dictionary=ecology.habitat.auxiliary_opening()
		opening.merge({"hazard_kind":ecology.balance.hazard_kind,"hazard_until":ecology.balance.hazard_until,"hazard_count":ecology.balance.hazard_count})
		return graph_kernel.aux_checkpoint()==opening
	if not graph_kernel.graph_verify():
		return false
	var checkpoint:Dictionary=graph_kernel.graph_checkpoint()
	if checkpoint.is_empty():
		return true
	var roots:=_graph_binding_roots()
	for key in roots:
		if checkpoint.get(key)!=roots[key]:
			return false
	return true

func native_graph_checkpoint() -> Dictionary:
	if graph_kernel==null:
		return {}
	var checkpoint:Dictionary=graph_kernel.graph_checkpoint()
	if checkpoint.is_empty():
		return {}
	# Legacy tests and external script extensions may replace a container
	# rather than write through its handle. Never persist a stale graph.
	var roots:=_graph_binding_roots()
	for key in roots:
		if checkpoint.get(key)!=roots[key]:
			if graph_kernel.has_method("graph_verify"):
				graph_kernel.graph_verify()
				push_error("native graph projection diverged")
				return checkpoint
			graph_kernel.graph_clear()
			return {}
	return checkpoint

func native_world_changes(cursor:int) -> PackedInt64Array:
	var kernel=ecology.environment_kernel
	if kernel==null:
		return PackedInt64Array()
	if kernel.has_method("world_changes_full"):
		return kernel.world_changes_full(cursor)
	if kernel.has_method("world_changes"):
		return kernel.world_changes(cursor)
	return PackedInt64Array()

# Validated schema-1 adoption reconstructs all native numeric domains
# together. The graph and RNG handles refer to the same adopted containers.
func restore_native_world() -> bool:
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not native_motion.active() or not native_motion.kernel.has_method("world_restore"):
		return false
	var kernel=native_motion.kernel
	var with_motion:bool=native_motion.extended() and not parallel_neighbors and OS.get_environment("NEONOCEAN_NATIVE_COMPACT")!="0" and kernel.has_method("resident_integrate") and kernel.has_method("resident_ice")
	life.collect_native_age_rows(self)
	var rows:=PackedFloat64Array()
	for c in creatures:
		rows.append_array(native_vital_row(c,with_motion,true))
	var layout:=PackedInt32Array()
	var used:Dictionary={}
	if life.restored_age_layout.size()==life.native_age_ids.size():
		for uid in life.native_age_ids:
			var slot:Variant=life.restored_age_layout.get(uid,-1)
			if not (slot is int or slot is float) or not is_finite(float(slot)) or slot<0 or slot>=runtime_capacity_limit or slot!=int(slot) or used.has(int(slot)):
				layout.clear()
				break
			layout.append(int(slot))
			used[int(slot)]=true
	var opening:=PackedFloat64Array()
	for key in ecology.balance.STOCK_KEYS:
		opening.append(float(ecology.balance.stocks[key]))
	var column=ecology.habitat.column
	var water_rows:=PackedFloat64Array()
	for row in column.rows:
		water_rows.append(float(row.nutrients))
		water_rows.append(float(row.fraction))
	var input:Dictionary={"ids":life.native_age_ids,"vitals":rows,"width":14 if with_motion else 10,"ages":life.native_age_rows,"slots":layout,"stocks":opening,"material":ecology.balance.native_material_opening(),"environment":PackedFloat64Array([ecology.oxygen,ecology.quality,ecology.temperature,ecology.salinity,ecology.aeration,ecology.light]),"water":water_rows,"nutrients":ecology.nutrients,"graph":_graph_binding_roots()}
	if kernel.has_method("water_spatial"):
		input["waterSpatial"]=column.packed_spatial()
	if kernel.has_method("water_boundary_checkpoint"):
		input["waterBoundary"]=column.packed_boundary()
	var revision:int=kernel.world_restore(input,rng,life.rng)
	if revision<0:
		return false
	# All native domains have been published at the one restore fence.
	life.native_age_revision=revision
	life.native_age_committed.clear()
	life.restored_age_layout={}
	membership_kernel=kernel
	vitals_kernel=kernel
	resident_motion_enabled=with_motion
	ecology.balance.physiology_kernel=kernel
	ecology.balance.stock_kernel=kernel
	ecology.balance.material.native_kernel=kernel
	column.native_kernel=kernel
	column.native_total=ecology.nutrients
	column._boundary_restore.clear()
	if not kernel.has_method("water_boundary_checkpoint") and not column.rows.is_empty():
		column.reset_shared_boundary()
	ecology.environment_kernel=kernel
	graph_kernel=kernel
	life.graph_kernel=kernel
	ecology.graph_kernel=kernel
	ecology.social.graph_kernel=kernel
	ecology.territory.graph_kernel=kernel
	bind_auxiliary()
	renew_journal_scope()
	return true

func native_world_checkpoint() -> Dictionary:
	var kernel=vitals_kernel
	if kernel==null or not resident_motion_enabled or graph_kernel!=kernel or ecology.environment_kernel!=kernel or ecology.balance.stock_kernel!=kernel or ecology.balance.material.native_kernel!=kernel or ecology.habitat.column.native_kernel!=kernel or not kernel.has_method("world_checkpoint"):
		return {}
	var ids:=PackedStringArray()
	for c in creatures:
		ids.append(str(c.uuid))
	var checkpoint:Dictionary=kernel.world_checkpoint(ids)
	if checkpoint.is_empty():
		return {}
	# Legacy read-view extensions may bypass a writer. Reject stale native
	# output rather than overwriting the canonical save with inconsistent rows.
	var roots:=_graph_binding_roots()
	for key in roots:
		if checkpoint.graph.get(key)!=roots[key]:
			return {}
	if checkpoint.ages!=life.native_age_rows or float(checkpoint.nutrients)!=ecology.nutrients:
		return {}
	if checkpoint.environment!=PackedFloat64Array([ecology.oxygen,ecology.quality,ecology.temperature,ecology.salinity,ecology.aeration,ecology.light]):
		return {}
	if checkpoint.material!=ecology.balance.native_material_opening():
		return {}
	for i in range(ecology.balance.STOCK_KEYS.size()):
		if checkpoint.stocks[i]!=float(ecology.balance.stocks[ecology.balance.STOCK_KEYS[i]]):
			return {}
	var column=ecology.habitat.column
	if checkpoint.water.size()!=column.rows.size()*2:
		return {}
	for i in range(column.rows.size()):
		if checkpoint.water[i*2]!=float(column.rows[i].nutrients) or checkpoint.water[i*2+1]!=float(column.rows[i].fraction):
			return {}
	if checkpoint.has("waterSpatial") and checkpoint.waterSpatial!=column.packed_spatial():
		return {}
	return checkpoint

func native_world_delta(cursor:PackedInt64Array,width:int=8) -> Dictionary:
	if vitals_kernel==null or not resident_motion_enabled or not vitals_kernel.has_method("world_delta"):
		return {}
	if vitals_kernel.has_method("world_delta_scoped"):
		if journal_generation<=0:
			return {}
		return vitals_kernel.world_delta_scoped(journal_generation,cursor,width)
	return vitals_kernel.world_delta(cursor,width)

func bind_native_vitals() -> void:
	vitals_kernel=null
	ecology.balance.physiology_kernel=null
	resident_motion_enabled=false
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not native_motion.active():
		return
	var kernel=native_motion.kernel
	for method in ["vitals_sync","vitals_add","vitals_remove","vitals_commit","vitals_clear"]:
		if not kernel.has_method(method):
			return
	var with_motion:bool=native_motion.extended() and not parallel_neighbors and OS.get_environment("NEONOCEAN_NATIVE_COMPACT")!="0" and kernel.has_method("resident_integrate") and kernel.has_method("resident_ice")
	var ids:=PackedStringArray()
	var rows:=PackedFloat64Array()
	for c in creatures:
		ids.append(str(c.uuid))
		rows.append_array(native_vital_row(c,with_motion,kernel.has_method("phys_set")))
	if kernel.vitals_sync(ids,rows):
		vitals_kernel=kernel
		resident_motion_enabled=with_motion
		if kernel.has_method("phys_set"):
			ecology.balance.physiology_kernel=kernel

func native_vital_row(c:Dictionary,with_motion:bool,with_physiology:bool=false) -> PackedFloat64Array:
	var row:=PackedFloat64Array([float(c.health),float(c.energy),float(c.stress),float(c.satiety)])
	if with_motion:
		row.append_array(PackedFloat64Array([c.pos.x,c.pos.y,c.vel.x,c.vel.y]))
	if with_physiology:
		for key in Vitals.PHYS_KEYS:
			row.append(float(c.get(key,0.0)))
	return row

func add_native_vitals(c:Dictionary) -> void:
	if vitals_kernel!=null and not vitals_kernel.vitals_add(str(c.uuid),native_vital_row(c,resident_motion_enabled,vitals_kernel.has_method("phys_set"))):
		vitals_kernel.vitals_clear()
		vitals_kernel=null
		resident_motion_enabled=false

func remove_native_vitals(uid:String) -> void:
	if vitals_kernel!=null and not vitals_kernel.vitals_remove(uid):
		vitals_kernel.vitals_clear()
		vitals_kernel=null
		resident_motion_enabled=false

func bind_native_membership() -> void:
	membership_kernel=null
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not native_motion.active():
		return
	var kernel=native_motion.kernel
	if not kernel.has_method("member_sync") or not kernel.has_method("member_commit") or not kernel.has_method("member_clear"):
		return
	var ids:=PackedStringArray()
	for c in creatures:
		ids.append(str(c.uuid))
	if kernel.member_sync(ids):
		membership_kernel=kernel

# Native identity writes are issued once at the actual lifecycle boundary.
# On inconsistency detach and continue the authorized canonical transaction.
func commit_native_member(uid:String,add:bool) -> void:
	if membership_kernel!=null and not membership_kernel.member_commit(uid,add):
		membership_kernel.member_clear()
		membership_kernel=null

func _spawn_species(spec: Dictionary) -> void:
	var count: int = mini(int(spec.count), life.available(self))
	var shared_spec:Dictionary=canonical_species_spec(spec)
	founder_counts[species_definition_key(shared_spec)]=maxi(2,int(spec.get("count",2)))
	for i in range(count):
		var pos := Vector2(rng.randf_range(100, SIZE.x - 100), rng.randf_range(float(spec.min_y), float(spec.max_y)))
		var dir := -1.0 if rng.randf() < 0.5 else 1.0
		_spawn_individual(shared_spec,pos,dir)

func _spawn_individual(spec: Dictionary, pos: Vector2, dir: float, parents: Array = [], genome: Dictionary = {}, generation: int = 0,require_oxygen:bool=false,immigrant:bool=false,birth_label:String="",reservation:Dictionary={}) -> Dictionary:
	var authored_founder_count:int=int(spec.get("count",0)) if spec.has("count") else 0
	spec=canonical_species_spec(spec)
	if authored_founder_count>0:
		founder_counts[species_definition_key(spec)]=maxi(authored_founder_count,int(founder_counts.get(species_definition_key(spec),0)))
	if ecology.habitat.active():
		var selected:=habitat_spawn_layer(spec,pos.y,false,require_oxygen or not parents.is_empty())
		if selected.is_empty() and not require_oxygen and habitat_policy=="fantasy" and parents.is_empty() and Ecology.FoodWeb.DIET.has(spec.id):
			selected=habitat_spawn_layer(spec,pos.y,true)
		if selected.is_empty():
			return {}
		pos.y=float(selected.y)
	return _register_individual(spec,pos,dir,parents,genome,generation,immigrant,birth_label,reservation)

# Register only after a placement is validated; population_add preflights
# the entire batch before this synchronous commit phase.
func _register_individual(spec:Dictionary,pos:Vector2,dir:float,parents:Array=[],genome:Dictionary={},generation:int=0,immigrant:bool=false,birth_label:String="",reservation:Dictionary={}) -> Dictionary:
	# Capture the founding request before canonicalisation. `count` is not
	# resident/static data and must not be reintroduced into the shared row.
	var authored_founder_count:int=int(spec.get("count",0)) if spec.has("count") else 0
	if lifecycle_fault or (immigrant and not parents.is_empty()):
		return {}
	var shared_child: String=""
	if reservation.has("sharedGestation"):
		if OS.get_environment("NEONOCEAN_SHARED_GESTATION_DIR").is_empty() or OS.get_environment("NEONOCEAN_SHARED_GESTATION_BIRTH")!="1" or life.mode!="natural" or not ecology.balance.native_lifecycle_available(self,"birth_graph_commit") or float(reservation.get("remaining_biological",-1))!=0.0:
			return {}
		shared_child=str(reservation.sharedGestation.get("childUUID",""))
		if shared_child.is_empty() or life._lineage.has(shared_child) or not Life.Genetics.valid_parent_sources(reservation,life._lineage):
			return {}
		for resident in creatures:
			if resident.uuid==shared_child or resident.uuid==reservation.sharedGestation.father:
				return {}
	# Reject invalid new natural offspring before any RNG, material, ID
	# or graph commit. Legacy imported genomes are not rewritten here.
	if life.mode=="natural" and not parents.is_empty():
		if not Life.Genetics.valid_genome(genome) or generation<1 or parents.size()>2:
			return {}
		var seen:Dictionary={}
		for parent in parents:
			if not parent is String or parent.is_empty() or seen.has(parent):
				return {}
			seen[parent]=true
			var row:Dictionary=life._lineage.get(parent,{})
			if not row.is_empty() and (row.get("species_id")!=spec.get("id") or int(row.get("generation",-1))>=generation):
				return {}
	spec=canonical_species_spec(spec)
	var definition_key:String=species_definition_key(spec)
	var founder_count:int=authored_founder_count if authored_founder_count>0 else int(founder_counts.get(definition_key,0))
	if founder_count<=0 and reservation.has("founder_count"):
		founder_count=int(reservation.get("founder_count",0))
	if founder_count<=0 and not parents.is_empty():
		for parent in creatures:
			if str(parent.get("uuid","")) in parents and int(parent.get("founder_count",0))>0:
				founder_count=int(parent.get("founder_count",0))
				break
	if founder_count<=0:
		founder_count=2
	founder_counts[definition_key]=maxi(founder_count,int(founder_counts.get(definition_key,0)))
	var credit:=0
	if not reservation.is_empty():
		if parents.is_empty() or not life.owns_reservation(reservation):
			return {}
		credit=1
	if not Capacity.admits(creatures.size(),life.reserved_count(),life._lineage.size(),1,credit,runtime_capacity_limit):
		return {}
	var old_world_rng:int=rng.state
	var c := {"id": next_id, "spec": spec, "founder_count": founder_count, "pos": pos, "vel": Vector2.ZERO if Behavior.ANCHORED.has(spec.shape) else Vector2(dir * float(spec.speed), 0), "dir": dir, "phase": rng.randf_range(0, TAU), "satiety": 82.0, "last_expression": -10.0, "offscreen_dt": 0.0, "last_action": -100.0, "action": "cruise"}
	if spec.get("id","")=="orca":
		var founder_model:String=OS.get_environment("NEONOCEAN_ORCA_FOUNDER_MODEL")
		# Keep legacy process-only comparison separate from explicit saved labels.
		if not parents.is_empty() or not founder_model.is_empty():
			c[CognitionProfiles.ORCA_FIELD]=CognitionProfiles.initial_population_model(spec,parents,creatures,founder_model)
	c["birth_origin"]="birth" if not parents.is_empty() else ("immigration" if immigrant else "founder")
	var founder_variant:bool=not world_ready and bootstrap_config.get("config",{}).has("initialCount") and parents.is_empty()
	if founder_variant:
		# Deterministic bounded variation before native registration.
		c["founder_age_variant"]=true
	var native_registered:=false
	var graph_committed:=false
	var birth_event:Dictionary={}
	if not reservation.is_empty() and (int(reservation.get("count",0))<=0 or reservation.get("parents",[])!=parents or int(reservation.get("generation",-1))!=generation):
		rng.state=old_world_rng
		return {}
	if life.mode=="natural" and not reservation.is_empty() and not Life.Genetics.valid_parent_sources(reservation,life._lineage):
		rng.state=old_world_rng
		return {}
	if not parents.is_empty() and (life.mode=="natural" or ecology.balance.native_lifecycle_available(self,"birth_graph_commit")):
		if genome.is_empty() and life.mode=="natural":
			rng.state=old_world_rng
			return {}
		var prospective:Dictionary={"spec":spec,"stage":"juvenile","genome":genome}
		var cost:=Ecology.Balance.structural_mass(prospective) if life.mode=="natural" else 0.0
		if ecology.balance.native_lifecycle_available(self,"birth_register_commit"):
			# Prepare the newborn without publishing lineage or consuming its ID.
			var old_life_rng:int=life.rng.state
			life.register(c,parents,genome,generation,false)
			if not shared_child.is_empty():
				c.uuid=shared_child
			c.structural_mass=Ecology.Balance.structural_mass(c)
			c.body_growth_target=0.35
			if not birth_label.is_empty():
				birth_event=life.prepare_event("creature.life.birth",c,birth_label,Life.Rendezvous.birth_details(reservation,c.parents))
			graph_committed=ecology.balance.native_lifecycle_available(self,"birth_graph_commit")
			if not ecology.balance.fund_birth(self,parents,cost,c,birth_event,reservation):
				life.rng.state=old_life_rng
				rng.state=old_world_rng
				return {}
			native_registered=true
		else:
			if not ecology.balance.fund_birth(self,parents,cost):
				rng.state=old_world_rng
				return {}
	next_id += 1
	if native_registered:
		life.commit_registration(c,graph_committed)
	else:
		life.register(c,parents,genome,generation)
		c.structural_mass=Ecology.Balance.structural_mass(c)
		c.body_growth_target=0.35 if not parents.is_empty() else 1.0
		if founder_variant:
			c.body_growth_target=minf(0.85 if c.stage=="elder" else 1.0,Life.size_factor(c)/maxf(0.001,float(c.genome.size)))
			c.structural_mass=Ecology.Balance.body_target(c)
	var origin:String="births" if not parents.is_empty() else ("immigration" if immigrant else "founders")
	ecology.balance.body_shadow.add(origin,float(c.structural_mass))
	if life.mode!="natural" and not parents.is_empty():
		ecology.balance.body_shadow.add("unfundedBirth",float(c.structural_mass))
	if not native_registered:
		commit_native_member(str(c.uuid),true)
		add_native_vitals(c)
	creatures.append(c)
	if not reservation.is_empty() and not graph_committed:
		Graph.put(life.graph_kernel,"broods",reservation,"count",int(reservation.count)-1)
	if not birth_label.is_empty():
		if birth_event.is_empty():
			birth_event=life.prepare_event("creature.life.birth",c,birth_label,Life.Rendezvous.birth_details(reservation,c.parents))
		life.publish_event(self,birth_event,graph_committed)
	return c

func spawn_child(spec: Dictionary, origin: Vector2, parents: Array, genome: Dictionary, generation: int,birth_label:String="",reservation:Dictionary={}) -> Dictionary:
	# Brood slot is reserved before conception; still enforce absolute limits.
	if creatures.size()>=runtime_capacity_limit or life.lineage.size()>=Life.MAX_LINEAGE:
		return {}
	var current:Dictionary=spec
	if not bundled_region_specs.has(spec.id):
		# A reserved brood may only deliver the exact currently active
		# version. Revoked/inactive or changed versions wait for resolution.
		if not installed_specs.has(spec.id) or installed_specs[spec.id]!=spec:
			return {}
		if ecology.habitat.active() and not custom_habitat_allows(current):
			return {}
	var birth_rng:int=rng.state
	var bounds: Vector2 = Behavior.bounds(current.shape)
	var pos := Vector2(clampf(origin.x+rng.randf_range(-18,18),bounds.x,bounds.y),clampf(origin.y+rng.randf_range(-8,8),float(current.min_y),float(current.max_y)))
	if ecology.habitat.active() and habitat_spawn_layer(current,pos.y,false,true).is_empty():
		rng.state=birth_rng
		return {} # keep the reserved brood pending, never fabricate a safe birth
	var child:=_spawn_individual(current,pos,1.0,parents,genome,generation,true,false,birth_label,reservation)
	if child.is_empty():
		rng.state=birth_rng
	return child


func apply_installed_species(specs: Dictionary) -> void:
	static_profiles.clear()
	species_numbers.clear()
	next_species_number=0
	previous_flags.clear()
	decision_ids.clear()
	# Installation is catalog-only in every world, including legacy.
	# Residents keep their full saved spec. Future explicit adds use the
	# active signed version; deactivation never rewrites existing bodies.
	installed_specs = specs.duplicate(true)

func _freeze_species_value(value:Variant) -> void:
	if value is Dictionary:
		for key in value:
			_freeze_species_value(value[key])
		value.make_read_only()
	elif value is Array:
		for child in value:
			_freeze_species_value(child)
		value.make_read_only()

func canonical_species_spec(spec:Dictionary) -> Dictionary:
	if spec.is_empty():
		return spec
	var canonical:Dictionary=BundledCatalog.canonical(spec)
	var sid:String=str(canonical.get("id",""))
	var version:String=str(canonical.get("resourceVersion","bundled"))
	species_spec_pool[sid+"@"+version]=canonical
	return canonical

func species_definition_key(spec:Dictionary) -> String:
	return str(spec.get("id",""))+"@"+str(spec.get("resourceVersion","bundled"))

func canonicalize_runtime_species() -> void:
	for c in creatures:
		if c.get("spec") is Dictionary:
			var legacy_count:int=int(c.spec.get("count",0))
			c.spec=canonical_species_spec(c.spec)
			if int(c.get("founder_count",0))<=0:
				c.founder_count=maxi(2,legacy_count)
			founder_counts[species_definition_key(c.spec)]=maxi(int(founder_counts.get(species_definition_key(c.spec),0)),int(c.get("founder_count",2)))
	for brood in life.broods:
		if brood.get("spec") is Dictionary:
			var legacy_brood_count:int=int(brood.spec.get("count",0))
			brood.spec=canonical_species_spec(brood.spec)
			if not brood.has("founder_count"):
				brood.founder_count=maxi(2,legacy_brood_count)

func population_definitions() -> Dictionary:
	# setup already loads the immutable bundled definitions. No disk/JSON
	# round-trip every ten seconds or each population request.
	var result:Dictionary=bundled_region_specs.duplicate()
	result.merge(installed_specs,true)
	return result

# Optional resources are never automatically introduced. Use current regional
# association and temperature, not the client's location.
var regional_catalog
var bundled_region_specs:Dictionary={}
# V1.4 optional signed game habitat. Old custom packs remain manually
# addable in surface worlds only, within the generic shape thermal profile.
func custom_habitat_reason(spec:Dictionary) -> String:
	var reason:=custom_habitat_reason_in(spec,ecology.habitat,ecology.temperature,ecology.salinity)
	if reason!="ok" or not ecology.habitat.active():
		return reason
	return local_admission_reason(spec,ecology.habitat,ecology.temperature,ecology.salinity,ecology.oxygen,ecology.light,false)

func custom_habitat_reason_in(spec:Dictionary,h,temperature:float,salinity:float) -> String:
	if spec.is_empty():
		return "species_unavailable"
	if not h.can_reside(spec):
		return "surface_required"
	if not h.active():
		return "regional_world_required" if spec.has("habitat") else "ok"
	if not h.has_surface() and spec.get("shape") in ["phyto","seaweed"]:
		return "light_required"
	var declared:Variant=spec.get("habitat")
	if declared==null:
		if not h.has_surface():
			return "custom_habitat"
		var limits:Array=Ecology.Balance.profile({"spec":spec})
		if temperature<float(limits[3]):
			return "temperature_low"
		if temperature>float(limits[4]):
			return "temperature_high"
		return "ok"
	if not declared is Dictionary or not declared.get("biomes") is Array:
		return "custom_habitat"
	if not declared.biomes.has(h.biome):
		return "region_mismatch"
	for k in ["temperatureC","salinityPSU","depthMeters"]:
		var span:Variant=declared.get(k)
		if not span is Array or span.size()!=2:
			return "custom_habitat"
		for value in span:
			if not (value is int or value is float) or not is_finite(float(value)):
				return "custom_habitat"
		if float(span[0])>float(span[1]):
			return "custom_habitat"
	if temperature<float(declared.temperatureC[0]):
		return "temperature_low"
	if temperature>float(declared.temperatureC[1]):
		return "temperature_high"
	if salinity<float(declared.salinityPSU[0]):
		return "salinity_low"
	if salinity>float(declared.salinityPSU[1]):
		return "salinity_high"
	if h.depth(float(spec.min_y))<float(declared.depthMeters[0]) or h.depth(float(spec.max_y))>float(declared.depthMeters[1]):
		return "depth_mismatch"
	return "ok"

func custom_habitat_allows(spec:Dictionary) -> bool:
	return custom_habitat_reason(spec)=="ok"

# Manual admission policy belongs to this world, not to the global life mode.
const HABITAT_POLICIES := ["strict","free","fantasy"]
var habitat_policy: String="strict"

func habitat_spawn_layer(spec:Dictionary,y:float,allow_thermal_risk:bool=false,require_oxygen:bool=false) -> Dictionary:
	var thermal:=Ecology.Balance.thermal_bounds({"spec":spec},"strict")
	return ecology.habitat.best_layer(spec,thermal,y,ecology.temperature,ecology.salinity,ecology.oxygen,ecology.light,allow_thermal_risk,require_oxygen)

func update_habitat_refuge(c:Dictionary,assessment:Dictionary) -> void:
	if not ecology.habitat.active() or Behavior.ANCHORED.has(c.spec.shape) or (assessment.hard.is_empty() and assessment.risks.is_empty()):
		return
	var thermal:=Ecology.Balance.thermal_bounds(c,habitat_policy)
	var best:Dictionary=ecology.habitat.best_layer(c.spec,thermal,float(c.pos.y),ecology.temperature,ecology.salinity,ecology.oxygen,ecology.light,true,false,true)
	if not best.is_empty() and (not assessment.hard.is_empty() or float(best.score)+0.15<float(assessment.score)) and absf(float(best.y)-float(c.pos.y))>4.0:
		habitat_refuges[c.uuid]=float(best.y)

func habitat_recommendations(sid:String) -> Array:
	var result:Array=[]
	var scores:Dictionary={}
	var spec:Dictionary=installed_specs.get(sid,bundled_region_specs.get(sid,{}))
	if spec.is_empty():
		return result
	if regional_catalog==null:
		regional_catalog=preload("res://core/ocean_catalog.gd").new()
		if not regional_catalog.load_catalog():
			regional_catalog=null
			return result
	var candidates:Array=[]
	if Ecology.FoodWeb.DIET.has(sid):
		for biome in Ecology.FoodWeb.REGIONS:
			if Ecology.FoodWeb.REGIONS[biome].has(sid):
				candidates.append(biome)
	else:
		var declared:Variant=spec.get("habitat")
		if declared is Dictionary and declared.get("biomes") is Array:
			candidates=declared.biomes.duplicate()
	for biome in candidates:
		var profile:Dictionary=regional_catalog.biome(str(biome))
		if profile.is_empty():
			continue
		if not profile.get("runtime",{}).get("surfaceAccess",false) and (Ecology.Behavior.BREATHERS.has(spec.shape) or spec.shape in ["phyto","seaweed"]):
			continue
		var probe=ecology.habitat.get_script().new()
		probe.profile=profile
		probe.biome=str(biome)
		var env:Dictionary=profile.environment
		var t:float=(float(env.temperatureC[0])+float(env.temperatureC[1]))*0.5
		var salt:float=(float(env.salinityPSU[0])+float(env.salinityPSU[1]))*0.5
		if not Ecology.FoodWeb.DIET.has(sid) and custom_habitat_reason_in(spec,probe,t,salt)!="ok":
			continue
		if local_admission_reason(spec,probe,t,salt,90.0,float(env.light),false)!="ok":
			continue
		var thermal:=Ecology.Balance.thermal_bounds({"spec":spec},"strict")
		var layer:Dictionary=probe.best_layer(spec,thermal,(float(spec.min_y)+float(spec.max_y))*0.5,t,salt,90.0,float(env.light),false)
		if not layer.is_empty():
			result.append(biome)
			scores[biome]=float(layer.score)
	result.sort_custom(func(a,b): return str(a)<str(b) if is_equal_approx(float(scores[a]),float(scores[b])) else float(scores[a])<float(scores[b]))
	return result

# Single source of truth for manual admission and its diagnostic. Automatic
# immigration retains strict regional eligibility independently of this policy.
func local_admission_reason(spec:Dictionary,h,temperature:float,salinity:float,oxygen:float,light:float,relaxed:bool) -> String:
	var thermal:=Ecology.Balance.thermal_bounds({"spec":spec},"strict")
	var band:Vector2=h.activity_band(spec)
	var y:float=(band.x+band.y)*0.5
	var layer:Dictionary=h.best_layer(spec,thermal,y,temperature,salinity,oxygen,light,relaxed)
	if not layer.is_empty():
		return "ok"
	var a:Dictionary=h.local_assessment(spec,thermal,y,temperature,salinity,oxygen,light)
	if not a.hard.is_empty():
		return str(a.hard[0])
	for risk in a.risks:
		if risk!="low_oxygen" and (not relaxed or not str(risk).begins_with("temperature_")):
			return str(risk)
	return "depth_mismatch"

func habitat_reason(sid:String,policy:String="strict") -> String:
	var reason:=base_habitat_reason(sid,policy)
	if reason!="ok" or not ecology.habitat.active():
		return reason
	var spec:Dictionary=installed_specs.get(sid,bundled_region_specs.get(sid,{}))
	if not Ecology.FoodWeb.DIET.has(sid):
		return reason # custom_habitat_reason already ran shared local check
	return local_admission_reason(spec,ecology.habitat,ecology.temperature,ecology.salinity,ecology.oxygen,ecology.light,policy=="fantasy")

func base_habitat_reason(sid:String,policy:String="strict") -> String:
	ecology.sync_region(self)
	var spec:Dictionary=installed_specs.get(sid,bundled_region_specs.get(sid,{}))
	if spec.is_empty():
		return "species_unavailable"
	if not Ecology.FoodWeb.DIET.has(sid):
		# Signed custom resources retain all declared constraints in every mode.
		return custom_habitat_reason(spec)
	if policy=="strict" and not Ecology.FoodWeb.region_allows(ecology.biome_id,sid):
		return "region_mismatch"
	if ecology.habitat.active() and not ecology.habitat.can_reside(spec):
		return "surface_required"
	if ecology.habitat.active() and not ecology.habitat.has_surface() and spec.shape in ["phyto","seaweed"]:
		return "light_required"
	if policy!="fantasy" and not ecology.habitat.active():
		if Ecology.Balance.REGIONAL_PROFILES.has(sid):
			var p:Array=Ecology.Balance.REGIONAL_PROFILES[sid]
			if ecology.temperature<float(p[3]):
				return "temperature_low"
			if ecology.temperature>float(p[4]):
				return "temperature_high"
		elif ecology.habitat.active():
			var limits:Array=Ecology.Balance.profile({"spec":spec})
			if ecology.temperature<float(limits[3]):
				return "temperature_low"
			if ecology.temperature>float(limits[4]):
				return "temperature_high"
	if policy=="strict" and Ecology.Balance.REGIONAL_PROFILES.has(sid) and not bootstrap_config.is_empty():
		if regional_catalog==null:
			regional_catalog=preload("res://core/ocean_catalog.gd").new()
			if not regional_catalog.load_catalog():
				regional_catalog=null
				return "catalog_unavailable"
		var b:Dictionary=regional_catalog.biome(str(bootstrap_config.config.biomeId))
		if not (b.get("availableSpecies",[]).has(sid) or b.get("visitorSpecies",[]).has(sid) or b.get("seedPopulation",{}).has(sid)):
			return "region_mismatch"
	return "ok"

func regional_available(sid:String) -> bool:
	return habitat_reason(sid,"strict")=="ok"

func population_admission(sid:String) -> String:
	if not world_ready:
		return "initialize_world_first"
	return habitat_reason(sid,habitat_policy)

func population_set_policy(cmd:Dictionary) -> Dictionary:
	if not world_ready:
		return {"ok":false,"error":"initialize_world_first"}
	var policy:Variant=cmd.get("policy")
	var request:Variant=cmd.get("request")
	var rev:Variant=cmd.get("revision")
	if not policy is String or not HABITAT_POLICIES.has(policy) or not request is String or request.length()!=36 or not (rev is int or rev is float) or not is_finite(float(rev)) or rev!=int(rev):
		return {"ok":false,"error":"invalid"}
	var fingerprint:Dictionary={"op":"population_policy","policy":policy,"request":request,"revision":int(rev)}
	if cmd.has("worldId") and cmd.has("worldEpoch"):
		fingerprint.worldId=cmd.worldId
		fingerprint.worldEpoch=int(cmd.worldEpoch)
		if cmd.has("ownerHash"):
			fingerprint.ownerHash=cmd.ownerHash
	if population_receipts.has(request):
		var old:Dictionary=population_receipts[request]
		return old.reply if old.fingerprint==fingerprint else {"ok":false,"error":"conflict"}
	if int(rev)!=population_revision or population_revision>=2147483646:
		return {"ok":false,"error":"conflict"}
	habitat_policy=policy
	ecology.mixing_policy=policy
	population_revision+=1
	var reply:Dictionary={"ok":true,"revision":population_revision,"affected":[],"habitatPolicy":habitat_policy}
	population_receipts[request]={"fingerprint":fingerprint,"reply":reply}
	while population_receipts.size()>32:
		population_receipts.erase(population_receipts.keys()[0])
	return reply

# Advisory read-only policy preview, grouped by species for the bounded wire reply.
# It includes existing animals on every catalog page, not only listed species.
func population_policy_impact() -> Dictionary:
	var impact:Dictionary={"strict":{},"free":{},"fantasy":{}}
	var reasons_by_species:Dictionary={}
	for c in creatures:
		var sid:String=str(c.spec.id)
		if not reasons_by_species.has(sid):
			var by_policy:Dictionary={}
			for policy in HABITAT_POLICIES:
				by_policy[policy]=habitat_reason(sid,policy)
			reasons_by_species[sid]=by_policy
		for policy in HABITAT_POLICIES:
			var current:Dictionary=ecology.habitat.local_assessment(c.spec,Ecology.Balance.thermal_bounds(c,policy),float(c.pos.y),ecology.temperature,ecology.salinity,ecology.oxygen,ecology.light)
			var hard:Array=current.hard.duplicate()
			if c.action in ["surface","nursery"] and ecology.habitat.has_surface():
				hard.erase("depth_mismatch") # a transient breathing/nursery route is not residence
			if reasons_by_species[sid][policy]!="ok" or not hard.is_empty() or not current.risks.is_empty():
				impact[policy][sid]=int(impact[policy].get(sid,0))+1
	return impact

func population_habitat_diagnostic(spec:Dictionary,reason:String) -> Dictionary:
	if spec.is_empty():
		return {}
	var thermal:=Ecology.Balance.thermal_bounds({"spec":spec},"strict")
	var y:float=(float(spec.min_y)+float(spec.max_y))*0.5
	var a:=habitat_spawn_layer(spec,y,habitat_policy=="fantasy" and Ecology.FoodWeb.DIET.has(spec.id))
	if a.is_empty():
		a=ecology.habitat.local_assessment(spec,thermal,y,ecology.temperature,ecology.salinity,ecology.oxygen,ecology.light)
	var reasons:Array=[]
	if reason!="ok":
		reasons.append(reason)
	for r in a.hard+a.risks:
		if not reasons.has(r):
			reasons.append(r)
	var p:Dictionary=a.profile
	var risk: String="high" if reason!="ok" or not a.hard.is_empty() else "warning" if not reasons.is_empty() else "none"
	return {"reasons":reasons,"risk":risk,"current":a.current,"ranges":{"temperatureC":p.temperatureC,"preferredTemperatureC":p.preferredTemperatureC,"salinityPSU":p.salinityPSU,"depthMeters":p.depthMeters,"oxygenIndex":[40.0,100.0],"lightIndex":[0.0,1.0]}}

func region_status() -> Dictionary:
	# Detached diagnostic allowances are bounded shares, never physical
	# per-cell stock balances. Do not sum repeated global resource pools.
	var index=region_index
	if not region_index.matches_rows(creatures):
		# Command-side updates may precede the next tick; read them without
		# publishing a new movement revision from a diagnostics call.
		index=Regions.new()
		if not index.sync(creatures):
			return {}
	var result:Dictionary=index.summary()
	result.erase("revision")
	var counts:Dictionary=scale_lod.summary() if scale_lod_enabled else {"experimental":false,"full":creatures.size(),"near":0,"far":0,"anchored":0,"biologyCadence":1}
	result["simulationLOD"]=counts
	var demand:Array=result.regions
	for row in demand:
		row["bodyMass"]=0.0
		row["foodItems"]=0
		row["detritusMass"]=0.0
	for c in creatures:
		var cell:int=Regions.cell(c.pos)
		if cell>=0:
			demand[cell].bodyMass+=Ecology.Balance.structural_mass(c)
	for food in foods:
		var cell:int=Regions.cell(food.pos)
		if cell>=0 and not bool(food.used):
			demand[cell].foodItems+=1
	for item in ecology.detritus:
		var cell:int=Regions.cell(item.pos)
		if cell>=0:
			demand[cell].detritusMass+=float(item.amount)
	result["globalCapacity"]={"residentLimit":runtime_capacity_limit,"available":life.available(self),"reservedBirths":life.reserved_count()}
	result["populationCounts"]=Capacity.population_counts(creatures,Ecology.Balance.PROXY_STOCKS)
	result["sharedResourcePools"]=ecology.balance.stocks.duplicate(true)
	result["resourceScope"]="world"
	result["regionalAdmissionEnabled"]=scale_region_budget_enabled
	var recruitment:Array=RegionBudget.build(self)
	result["regionalConstraints"]=RegionBudget.constraints(self,recruitment)
	if scale_region_budget_enabled:
		result["regionalRecruitment"]=recruitment
	result["regionLODStates"]=scale_lod.regional_states(creatures)
	result["regionClockAudit"]=scale_lod.clock_audit.duplicate(true)
	result["decisionScheduler"]=region_scheduler.last_stats.duplicate()
	result["regionalEventLane"]=ecology.region_events.summary()
	return result

func capacity_status() -> Dictionary:
	var native_ceiling:int=runtime_capacity_limit
	if native_motion.active() and native_motion.kernel.has_method("scale_kernel_capacity"):
		native_ceiling=int(native_motion.kernel.scale_kernel_capacity())
	var initial_count:int=int(bootstrap_config.get("initialCount",0))
	# Zero means historical founder count unknown, not the survivor count.
	var result:=Capacity.describe(creatures.size(),life.reserved_count(),life.lineage.size(),native_ceiling,visible_count(),initial_count,runtime_capacity_limit)
	result.merge(Capacity.population_counts(creatures,Ecology.Balance.PROXY_STOCKS))
	result.visitorPool=visitor_capacity.status()
	if native_motion.active() and native_motion.kernel.has_method("scale_memory_profile"):
		result.nativeMemory=native_motion.kernel.scale_memory_profile()
	return result

func population_catalog(after:String="",exact:String="",filters:Dictionary={}) -> Dictionary:
	var definitions:=population_definitions()
	var counts:Dictionary={}
	var names:Dictionary={}
	var favorites:Dictionary={}
	for c in creatures:
		if bool(c.get("favorite",false)):
			favorites[c.spec.id]=true
		counts[c.spec.id]=int(counts.get(c.spec.id,0))+1
		if c.spec.has("displayName"):
			names[c.spec.id]=c.spec.displayName
	var ids:Array=definitions.keys()
	for sid in counts:
		if not definitions.has(sid):
			ids.append(sid)
	ids.sort()
	var rows:Array=[]
	var next:Variant=null
	for sid in ids:
		if not exact.is_empty() and sid!=exact:
			continue
		if not after.is_empty() and str(sid)<=after:
			continue
		var spec:Dictionary=definitions.get(sid,{})
		var query:String=str(filters.get("query","")).to_lower()
		var label:String=str(spec.get("displayName",names.get(sid,""))).to_lower()
		var aliases:Array=filters.get("matchingIds",[])
		if not query.is_empty() and not str(sid).to_lower().contains(query) and not label.contains(query) and not aliases.has(sid):
			continue
		if bool(filters.get("favoritesOnly",false)) and not favorites.has(sid):
			continue
		if not str(filters.get("shape","")).is_empty() and spec.get("shape")!=filters.shape:
			continue
		var region:String=str(filters.get("biome",""))
		if not region.is_empty():
			var declared:Dictionary=spec.get("habitat",{})
			if not Ecology.FoodWeb.REGIONS.get(region,[]).has(sid) and not declared.get("biomes",[]).has(region):
				continue
		var reason:String=population_admission(sid)
		if bool(filters.get("availableOnly",false)) and (reason!="ok" or life.available(self)<=0):
			continue
		if rows.size()==12:
			next=rows[-1].id
			break
		var row:Dictionary={"id":sid,"count":int(counts.get(sid,0)),"available":reason=="ok","managed":population_managed.has(sid),"engineLoaded":definitions.has(sid),"habitatReason":reason,"recommendedBiomes":habitat_recommendations(sid),"favorite":favorites.has(sid),"shape":spec.get("shape","")}
		if not spec.is_empty():
			row.habitatDiagnostic=population_habitat_diagnostic(spec,reason)
		if reason=="ok" and habitat_policy=="fantasy" and Ecology.FoodWeb.DIET.has(sid):
			var risk:String=habitat_reason(sid,"free")
			if risk in ["temperature_low","temperature_high"]:
				row.habitatWarning=risk
		var name:Variant=definitions.get(sid,{}).get("displayName",names.get(sid))
		if name is String and not name.is_empty():
			row.displayName=name
		rows.append(row)
	return {"ok":true,"revision":population_revision,"capacity":life.available(self),"capacityV1":capacity_status(),"species":rows,"next":next,"habitatPolicy":habitat_policy,"habitatBiome":ecology.biome_id if not ecology.biome_id.is_empty() else "legacy","habitatTemperature":ecology.temperature,"policyImpact":population_policy_impact()}

func population_list(sid:String,after:String="") -> Dictionary:
	var candidates:Array[Dictionary]=[]
	for c in creatures:
		if c.spec.id==sid and (after.is_empty() or str(c.uuid)>after):
			candidates.append(c)
	candidates.sort_custom(func(a:Dictionary,b:Dictionary)->bool: return str(a.uuid)<str(b.uuid))
	var rows:Array=[]
	for c in candidates.slice(0,8):
		rows.append({"uuid":c.uuid,"sex":c.sex,"stage":c.stage,"age":c.age_seconds,"health":c.health,"energy":c.energy,"satiety":c.satiety,"stress":c.stress,"action":c.action,"companionName":str(c.get("companion_name","")),"favorite":bool(c.get("favorite",false)),"protected":bool(c.protected),"cognition":cognition.summary(c)})
	var next:Variant=rows[-1].uuid if candidates.size()>8 else null
	return {"ok":true,"revision":population_revision,"individuals":rows,"next":next}

const ScaleExpansion=preload("res://core/scale_expansion.gd")

# Separate entry point is accessible only from the durable candidate path.
func population_expand_candidate(cmd:Dictionary) -> Dictionary:
	if lifecycle_fault or not world_ready:
		return {"ok":false,"error":"engine_uncertain"}
	var request:Variant=cmd.get("request")
	var rev:Variant=cmd.get("revision")
	if not request is String or request.length()!=36 or not (rev is int or rev is float) or not is_finite(float(rev)) or rev<0 or rev>2147483645 or rev!=int(rev):
		return {"ok":false,"error":"invalid"}
	var additions:=ScaleExpansion.normalize(cmd.get("additions"))
	if additions.is_empty():
		return {"ok":false,"error":"invalid"}
	var fingerprint:Dictionary=cmd.duplicate(true)
	fingerprint.erase("token")
	fingerprint.erase("id")
	fingerprint.revision=int(rev)
	fingerprint.additions=additions
	if fingerprint.has("worldEpoch"):
		fingerprint.worldEpoch=int(fingerprint.worldEpoch)
	if population_receipts.has(request):
		var old:Dictionary=population_receipts[request]
		return old.reply if old.fingerprint==fingerprint else {"ok":false,"error":"conflict"}
	if int(rev)!=population_revision:
		return {"ok":false,"error":"conflict"}
	var result:=ScaleExpansion.apply(self,additions)
	if not result.ok:
		return result
	population_revision+=1
	var reply:Dictionary={"ok":true,"revision":population_revision,"affected":result.affected}
	population_receipts[request]={"fingerprint":fingerprint,"reply":reply}
	while population_receipts.size()>32:
		population_receipts.erase(population_receipts.keys()[0])
	return reply

func population_mutate(cmd:Dictionary) -> Dictionary:
	if lifecycle_fault:
		return {"ok":false,"error":"engine_uncertain"}
	if not world_ready:
		return {"ok":false,"error":"initialize_world_first"}
	var request:Variant=cmd.get("request")
	var rev:Variant=cmd.get("revision")
	var sid:Variant=cmd.get("speciesId")
	if not request is String or request.length()!=36 or not (rev is int or rev is float) or not is_finite(float(rev)) or rev!=int(rev) or not sid is String or sid.length()>48:
		return {"ok":false,"error":"invalid"}
	# JSON restores numbers as floats; normalize wire integers before storing or comparing.
	var fingerprint:Dictionary=cmd.duplicate(true)
	fingerprint.erase("token")
	fingerprint.erase("id")
	fingerprint.erase("resourceVersion") # server-side admission fence, not user intent
	fingerprint.revision=int(rev)
	if fingerprint.has("worldEpoch"):
		fingerprint.worldEpoch=int(fingerprint.worldEpoch)
	if cmd.get("op")=="population_add":
		var wire_count:Variant=cmd.get("count")
		if not (wire_count is int or wire_count is float) or not is_finite(float(wire_count)) or wire_count!=int(wire_count) or wire_count<1 or wire_count>12:
			return {"ok":false,"error":"invalid"}
		fingerprint.count=int(wire_count)
	if population_receipts.has(request):
		var old:Dictionary=population_receipts[request]
		return old.reply if old.fingerprint==fingerprint else {"ok":false,"error":"conflict"}
	if int(rev)!=population_revision or population_revision>=2147483646:
		return {"ok":false,"error":"conflict"}
	if cmd.op!="population_companion" and not population_managed.has(sid) and population_managed.size()>=128:
		return {"ok":false,"error":"capacity_or_species"}
	var affected:Array=[]
	if cmd.op=="population_add":
		if cmd.get("resourceVersion",null)=="":
			return {"ok":false,"error":"species_unavailable"}
		var definitions:=population_definitions()
		var amount:Variant=cmd.get("count")
		var reason:String=population_admission(sid)
		if reason!="ok":
			return {"ok":false,"error":reason}
		if not (amount is int or amount is float) or not is_finite(float(amount)) or amount!=int(amount) or int(amount)<1 or int(amount)>12:
			return {"ok":false,"error":"invalid"}
		if int(amount)>life.available(self):
			return {"ok":false,"error":"capacity_full"}
		var spec:Dictionary=definitions[sid]
		if cmd.has("resourceVersion") and spec.get("resourceVersion")!=cmd.resourceVersion:
			return {"ok":false,"error":"catalog_unavailable"}
		var placements:Array[Vector2]=[]
		var directions:Array[float]=[]
		var random_state:int=rng.state
		for i in range(int(amount)):
			var pos:=Vector2(rng.randf_range(100,SIZE.x-100),rng.randf_range(float(spec.min_y),float(spec.max_y)))
			if ecology.habitat.active():
				var selected:=habitat_spawn_layer(spec,pos.y,false)
				if selected.is_empty() and habitat_policy=="fantasy" and Ecology.FoodWeb.DIET.has(spec.id):
					selected=habitat_spawn_layer(spec,pos.y,true)
				if selected.is_empty():
					rng.state=random_state
					return {"ok":false,"error":"depth_mismatch"}
				pos.y=float(selected.y)
			placements.append(pos)
			directions.append(-1.0 if rng.randf()<0.5 else 1.0)
		for i in range(placements.size()):
			var c:=_register_individual(spec,placements[i],directions[i])
			affected.append(c.uuid)
	elif cmd.op=="population_companion":
		var uid:Variant=cmd.get("uuid")
		var name:Variant=cmd.get("name")
		if not uid is String or uid.length()!=36 or not name is String or name.length()>32 or name!=name.strip_edges() or not cmd.get("favorite") is bool or not cmd.get("protected") is bool:
			return {"ok":false,"error":"invalid"}
		for i in range(name.length()):
			var cp:int=name.unicode_at(i)
			if cp<32 or (cp>=127 and cp<=159):
				return {"ok":false,"error":"invalid"}
		var selected:Dictionary={}
		for c in creatures:
			if c.uuid==uid and c.spec.id==sid:
				selected=c
				break
		if selected.is_empty():
			return {"ok":false,"error":"not_found"}
		if cmd.favorite and not bool(selected.get("favorite",false)):
			var count:=0
			for row in life.lineage.values():
				count+=int(bool(row.get("favorite",false)))
			if count>=Capacity.FAVORITES:
				return {"ok":false,"error":"favorite_capacity"}
		selected.companion_name=name
		selected.favorite=cmd.favorite
		selected.protected=cmd.protected
		life.update_lineage_field(uid,"companion_name",name)
		life.update_lineage_field(uid,"favorite",cmd.favorite)
		affected.append(uid)
	elif cmd.op=="population_remove":
		var uid:Variant=cmd.get("uuid")
		if not uid is String or uid.length()!=36:
			return {"ok":false,"error":"invalid"}
		var selected:Dictionary={}
		for c in creatures:
			if c.uuid==uid and c.spec.id==sid:
				selected=c
				break
		if selected.is_empty():
			return {"ok":false,"error":"not_found"}
		if bool(selected.get("protected",false)):
			return {"ok":false,"error":"protected_individual"}
		# Do not break an in-flight brood or courtship. Retry after it finishes.
		for pair in life.pairs:
			if pair.a==uid or pair.b==uid:
				return {"ok":false,"error":"reproduction_busy"}
		for brood in life.broods:
			if brood.parents.has(uid):
				return {"ok":false,"error":"reproduction_busy"}
		life.update_lineage_field(uid,"removed_at",life.clock)
		life.update_lineage_field(uid,"age_at_removal",float(selected.age_seconds))
		life.emit(self,"creature.life.removed",selected,"Moved",{"cause":"owner_removal"})
		ecology.balance.drain_reserves(selected,true)
		ecology.balance.body_shadow.add("removals",Ecology.Balance.structural_mass(selected))
		commit_native_member(str(uid),false)
		remove_native_vitals(str(uid))
		creatures.erase(selected)
		cognition.forget_resident(str(uid))
		ecology.adaptation_experiment.forget_resident(str(uid))
		micro_runtime.objects.release(str(uid),decision_tick)
		ecology.hunt_cooldown.erase(uid)
		ecology.hunt_targets.erase(uid)
		ecology.pack_targets.erase(uid)
		ecology.guard_targets.erase(uid)
		affected.append(uid)
	else:
		return {"ok":false,"error":"invalid"}
	if cmd.op!="population_companion":
		population_managed[sid]=true
	population_revision+=1
	var reply:Dictionary={"ok":true,"revision":population_revision,"affected":affected}
	population_receipts[request]={"fingerprint":fingerprint,"reply":reply}
	while population_receipts.size()>32:
		population_receipts.erase(population_receipts.keys()[0])
	return reply

func visible_count() -> int:
	var result := 0
	for c in creatures:
		if Behavior.visible(c.pos):
			result += 1
	return result

func drop_food(x: float, count: int = 8, kind: String = "flake") -> int:
	if lifecycle_fault or not world_ready:
		return 0
	if not FOOD_TYPES.has(kind) or not is_finite(x):
		return 0
	var accepted := clampi(count, 0, MAX_FOOD - foods.size())
	for i in range(accepted):
		foods.append({"pos": Vector2(clampf(x + rng.randf_range(-25, 25), 8, SIZE.x - 8), 12), "kind": kind, "age": 0.0, "speed": rng.randf_range(25, 44), "used": false})
	return accepted

func static_profile(spec: Dictionary) -> Dictionary:
	# Static behaviour data is keyed by the immutable definition identity, not
	# only the species id. A restored resident may legitimately carry an older
	# signed resource version while the catalog exposes a newer one.
	spec=canonical_species_spec(spec)
	var sid: String=spec.id
	var profile_key:String=sid+"@"+str(spec.get("resourceVersion","bundled"))
	var shape: String=spec.shape
	var cached: Dictionary=static_profiles.get(profile_key,{})
	# Existing individuals may retain an older spec after restoring a world.
	if not cached.is_empty() and is_same(cached.spec,spec):
		return cached
	var code: int=NativeMotion.SHAPES.find(shape)
	var diet: Array=Ecology.diet_for(spec)
	var mask:=0 # shape mask intentionally empty; species hunt uses exact grid path
	if not species_numbers.has(sid):
		species_numbers[sid]=next_species_number
		next_species_number+=1
	var food_mask:=0
	for kind in spec.food:
		var food_code: int=FOOD_TYPES.find(kind)
		if food_code>=0:
			food_mask|=1<<food_code
	cached={"food_mask":food_mask,"spec":spec,"shape":code,"species":species_numbers[sid],"diet":diet,"mask":mask,"anchored":Behavior.ANCHORED.has(shape),"migratory":Behavior.MIGRATORY.has(shape),"predator":not diet.is_empty() and not Ecology.filter_feeder(spec) and not Behavior.ANCHORED.has(shape),"producer":Ecology.PRODUCERS.has(shape),"school":bool(spec.get("school",false)),"breather":Behavior.BREATHERS.has(shape),"speed":float(spec.speed)}
	static_profiles[profile_key]=cached
	return cached

func configure_background_steering(interval:int) -> void:
	var next:int=clampi(interval,2,4) if interval>0 else 0
	if next==background_steering_interval:
		return
	if next>0 and background_steering_interval==0:
		background_previous_lod=scale_lod_enabled
		background_previous_region_budget=scale_region_budget_enabled
	elif next==0:
		scale_lod_enabled=background_previous_lod
		scale_region_budget_enabled=background_previous_region_budget
	background_steering_interval=next
	# Do not stack two experimental regional decision models.
	if next>0:
		scale_lod_enabled=false
		scale_region_budget_enabled=false
	previous_signature.clear()
	decision_ids.clear()
	pursuit_cache.clear()
	neighbor_solver.results.clear()
	background_clock_audit.clear()
	background_steering_audit.clear()

func background_decision_stride(c:Dictionary,profile:Dictionary,hunting:bool) -> int:
	if ScaleLOD.urgent(c,profile,hunting,life.mode) or (life.mode!="view" and (habitat_refuges.has(c.uuid) or (not foods.is_empty() and float(c.satiety)<95.0))):
		return 1
	return maxi(decision_interval,background_steering_interval)

func tick(dt: float = STEP) -> void:
	visitor_capacity.expire(Time.get_ticks_msec())
	if lifecycle_fault:
		return
	if not is_finite(dt) or dt<=0.0 or decision_tick>=RegionScheduler.MAX_TICK:
		return
	if graph_kernel!=null and graph_kernel.has_method("graph_faulted") and graph_kernel.graph_faulted():
		return # do not advance a world with rejected graph writes
	if not world_ready:
		return
	# Rules are refreshed only at the fixed-step boundary.  Invalid, oversized
	# or absent projections fail closed and never enter ecology ownership.
	science_rules.refresh_if_changed()
	if not shared_group_motion.is_empty() and not SharedGroupMotion.active(shared_group_motion,Time.get_unix_time_from_system(),Time.get_ticks_msec()):
		shared_group_motion.clear()
	scale_lod.enabled=scale_lod_enabled
	# Include command-side births/removals before detecting tick crossings.
	if not region_index.matches_rows(creatures) and not region_index.sync(creatures):
		lifecycle_fault=true
		return
	var started:=Time.get_ticks_usec()
	native_batch_calls=0
	native_scalar_calls=0
	indexed_neighbors_used=false
	exact_neighbors_used=false
	elapsed += dt
	ecology.sync_region(self)
	# Default-on per-world snapshot; native writes still use their owner.
	if micro_runtime.enabled:
		micro_runtime.begin_tick(self)
	cognition.begin_tick(self)
	for food in foods:
		food.age += dt
		var fp: Vector2 = food.pos
		fp.y = minf(SIZE.y - 26, fp.y + maxf(5.0,float(food.speed)+current.y) * dt)
		fp.x = clampf(fp.x + (sin(elapsed + fp.y * 0.012) * 5.0 + current.x) * dt, 8, SIZE.x - 8)
		food.pos = fp
	extended_backend=native_motion.extended() and not parallel_neighbors and not (life.mode!="view" and ecology.predation_enabled and ecology.combat.intensity>0)
	food_positions.clear()
	food_by_kind.clear()
	if extended_backend:
		native_food_positions.resize(foods.size())
		native_food_kinds.resize(foods.size())
		native_food_used.resize(foods.size())
		for i in range(foods.size()):
			native_food_positions[i]=foods[i].pos
			native_food_kinds[i]=FOOD_TYPES.find(foods[i].kind)
			native_food_used[i]=int(foods[i].used)
		native_batch_calls+=1
		extended_backend=native_motion.kernel.prepare_food(native_food_positions,native_food_kinds,native_food_used)
	if not extended_backend:
		for i in range(foods.size()):
			var food: Dictionary=foods[i]
			food_positions.append(food.pos)
			var kind: String=food.kind
			if not food_by_kind.has(kind):
				food_by_kind[kind]=[]
			food_by_kind[kind].append(i)
		# Per-food-kind index eliminates wrong-kind scanning under continuous feeding.
		for kind in food_by_kind:
			if not food_kind_grids.has(kind):
				food_kind_grids[kind]=Grid.new()
			var local: Array[Vector2]=[]
			for i in food_by_kind[kind]:
				local.append(food_positions[i])
			food_kind_grids[kind].rebuild(local)
	var skipped_food_index:=extended_backend
	# Compact integration can keep exact hunting eligibility in the script while
	# moving only the final numeric transform to native code.
	var air_kernel=null
	if native_motion.active() and OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and native_motion.kernel.has_method("air_transition"):
		air_kernel=native_motion.kernel
	var compact_integration: bool=native_motion.extended() and not parallel_neighbors and native_motion.kernel.has_method("integrate_compact") and OS.get_environment("NEONOCEAN_NATIVE_COMPACT")!="0"
	var indexed:=Time.get_ticks_usec()
	food_index_us=indexed-started
	# Snapshot positions before decisions to avoid update-order bias in schooling.
	positions.clear()
	velocities.clear()
	live.clear()
	uuid_rows.clear()
	shapes.clear()
	species_ids.clear()
	shape_diets.clear()
	predators.clear()
	hungry.clear()
	schooling.clear()
	escape.clear()
	eligible.clear()
	ecology.sync_region(self)
	var hunting: bool=life.mode!="view" and ecology.predation_enabled and ecology.combat.intensity>0
	var ids: Array=[]
	var n:=creatures.size()
	var native_ok: bool=native_motion.active()
	# Do not allocate packed bridge arrays on the reference/script-only path.
	if native_ok:
		shape_codes.resize(n)
		species_codes.resize(n)
		diet_masks.resize(n)
		speeds.resize(n)
		phases.resize(n)
		directions.resize(n)
		native_positions.resize(n)
		native_velocities.resize(n)
	current_flags.resize(n)
	var profiles: Array[Dictionary]=[]
	var lod_tiers:Array[int]=[]
	var lod_regions:Array[int]=[]
	var lod_critical:Array[bool]=[]
	neighbor_solver.cadence.clear()
	neighbor_solver.selection_override.clear()
	var hunt_threshold: float=ecology.hunt_threshold(self)
	for i in range(n):
		var c: Dictionary=creatures[i]
		var profile:=static_profile(c.spec)
		profiles.append(profile)
		positions.append(c.pos)
		velocities.append(c.vel)
		live[c.uuid] = c
		uuid_rows[c.uuid]=i
		var shape: String=c.spec.shape
		shapes.append(shape)
		species_ids.append(c.spec.id)
		shape_diets.append(profile.diet)
		predators.append(profile.predator)
		var is_hungry: bool=float(c.satiety)<hunt_threshold
		hungry.append(is_hungry)
		var school: bool=profile.school
		var can_escape: bool=hunting and not profile.producer
		schooling.append(school)
		escape.append(can_escape)
		var critical:bool=scale_lod_enabled and (ScaleLOD.urgent(c,profile,hunting,life.mode) or (life.mode!="view" and (habitat_refuges.has(c.uuid) or (not foods.is_empty() and float(c.satiety)<95.0))))
		var lod:int=scale_lod.classify(c.uuid,c.pos,critical,profile.anchored) if scale_lod_enabled else ScaleLOD.FULL
		lod_tiers.append(lod)
		if background_steering_interval>0:
			neighbor_solver.cadence.append(background_decision_stride(c,profile,hunting))
		elif scale_lod_enabled:
			neighbor_solver.cadence.append(ScaleLOD.interval_for(lod,decision_interval))
		if scale_lod_enabled:
			lod_regions.append(Regions.cell(c.pos))
			lod_critical.append(critical)
		var active: bool=(Behavior.visible(c.pos,250.0) or (scale_lod_enabled and (critical or lod!=ScaleLOD.SLEEP))) and not profile.anchored and (school or can_escape)
		eligible.append(active)
		ids.append(c.uuid)
		var flags: int=int(profile.predator)|int(is_hungry)<<1|int(school)<<2|int(can_escape)<<3|int(active)<<4
		# Packed signature replaces nested arrays. Species, shape and flags invalidate stale decisions.
		current_flags[i]=(int(profile.species)<<10)|((int(profile.shape)+1)<<5)|flags
		if native_ok:
			shape_codes[i]=profile.shape
			species_codes[i]=profile.species
			diet_masks[i]=profile.mask
			speeds[i]=profile.speed
			phases[i]=c.phase
			directions[i]=c.dir
			native_positions[i]=c.pos
			native_velocities[i]=c.vel
		
	if scale_lod_enabled:
		var wake:Dictionary=ScaleLOD.wake_mask(lod_regions,lod_critical)
		for i in range(n):
			if wake.has(lod_regions[i]):
				lod_tiers[i]=ScaleLOD.FULL
				scale_lod.tiers[ids[i]]=ScaleLOD.FULL
				neighbor_solver.cadence[i]=1
		scale_lod.retain(ids)
	if not extended_backend:
		grid.rebuild(positions)
	neighbor_solver.positions=positions
	neighbor_solver.velocities=velocities
	neighbor_solver.shapes=shapes
	neighbor_solver.species_ids=species_ids
	neighbor_solver.diets=shape_diets
	neighbor_solver.species_diets=true
	neighbor_solver.threat_rows=[]
	# Immutable directed index rows, computed before any individual moves.
	for i in range(n):
		var threats:Dictionary={}
		if hunting and predators[i] and hungry[i] and StageDiet.can_hunt(creatures[i]) and float(creatures[i].health)>0.0 and float(creatures[i].energy)>=20.0 and not ecology.hunt_cooldown.has(creatures[i].uuid) and not ecology.combat.recovering(creatures[i],ecology.clock):
			for j in grid.cached_nearby(positions[i],165.0):
				if i!=j and eligible[j] and escape[j] and species_ids[i]!=species_ids[j] and positions[i].distance_squared_to(positions[j])<27225.0 and float(creatures[j].health)>0.0 and ecology.eligible_encounter(creatures[i],creatures[j]) and ecology.combat.can_target(creatures[i],creatures[j],live):
					threats[j]=true
		neighbor_solver.threat_rows.append(threats)
	neighbor_solver.predators=predators
	neighbor_solver.hungry=hungry
	neighbor_solver.schooling=schooling
	neighbor_solver.escape=escape
	neighbor_solver.eligible=eligible
	neighbor_solver.grid=grid
	neighbor_solver.parallel=parallel_neighbors
	var signature:Array=[hunting]
	if background_steering_interval>0:
		signature.append(neighbor_solver.cadence.duplicate())
	if scale_lod_enabled:
		signature.append(lod_tiers)
		signature.append(lod_regions)
	var invalidated: bool=ids!=decision_ids or current_flags!=previous_flags or previous_signature!=signature
	if scale_lod_enabled:
		neighbor_solver.selection_override=region_scheduler.plan(decision_tick,lod_regions,neighbor_solver.cadence,invalidated)
	if invalidated:
		pursuit_cache.clear()
	decision_ids=ids
	previous_signature=signature
	var old_flags:=previous_flags
	previous_flags=current_flags
	current_flags=old_flags
	snapshot_us=Time.get_ticks_usec()-indexed
	var native_started:=Time.get_ticks_usec()
	native_desired=PackedVector2Array()
	native_backend="gdscript"
	if native_ok:
		native_batch_calls+=1
		native_desired=native_motion.kernel.desired_batch(shape_codes,speeds,phases,directions,elapsed)
	if native_ok and native_desired.size()==n:
		native_backend=native_motion.backend
	if native_ok and native_desired.size()==n and not parallel_neighbors and not hunting:
		native_batch_calls+=1
		var solved: bool=neighbor_solver.solve_native(native_motion.kernel,native_positions,native_velocities,shape_codes,species_codes,diet_masks,decision_tick,decision_interval,invalidated)
		indexed_neighbors_used=solved and native_motion.indexed_enabled
		extended_backend=solved and extended_backend
	elif native_ok and native_desired.size()==n and not parallel_neighbors and hunting and native_motion.exact_neighbors():
		native_batch_calls+=1
		exact_neighbors_used=neighbor_solver.solve_native_exact(native_motion.kernel,native_positions,native_velocities,shape_codes,species_codes,decision_tick,decision_interval,invalidated)
		# Exact steering does not authorize native food/capture/integration paths.
		extended_backend=false
	else:
		if extended_backend:
			grid.rebuild(positions)
		extended_backend=false
		neighbor_solver.solve(decision_tick,decision_interval,invalidated)
	if skipped_food_index and not extended_backend:
		for i in range(foods.size()):
			var food: Dictionary=foods[i]
			food_positions.append(food.pos)
			var kind: String=food.kind
			if not food_by_kind.has(kind):
				food_by_kind[kind]=[]
			food_by_kind[kind].append(i)
		# Per-food-kind index eliminates wrong-kind scanning under continuous feeding.
		for kind in food_by_kind:
			if not food_kind_grids.has(kind):
				food_kind_grids[kind]=Grid.new()
			var local: Array[Vector2]=[]
			for i in food_by_kind[kind]:
				local.append(food_positions[i])
			food_kind_grids[kind].rebuild(local)
		native_backend="gdscript"
	native_us=Time.get_ticks_usec()-native_started if native_ok else 0
	behavior_us=0
	integration_us=0
	food_query_us=0
	pursuit_us=0
	var adaptation_motion:bool=ecology.AdaptationExperiment.motion_enabled() and life.mode=="natural" and ecology.environment_enabled and habitat_policy in ["free","fantasy"]
	for index in range(creatures.size()):
		var c: Dictionary = creatures[index]
		var p: Vector2 = positions[index]
		var v: Vector2 = velocities[index]
		var spec: Dictionary = c.spec
		var profile: Dictionary=profiles[index]
		var speed: float=profile.speed
		var shape: String=shapes[index]
		var anchored: bool=profile.anchored
		var migratory: bool=profile.migratory
		var local_dt: float = dt
		var air_model:bool=profile.breather and life.mode!="view" and ecology.environment_enabled and ecology.habitat.air_enabled(spec)
		var air_due:bool=air_model and ecology.habitat.has_surface() and ecology.habitat.needs_air(c)
		var neighbor:Vector3=neighbor_solver.results[index]
		var refuge_due:bool=life.mode!="view" and ecology.environment_enabled and habitat_refuges.has(c.uuid)
		# Camera is never an input. Experimental tiers may defer only the
		# old hidden-margin movement path; urgent individuals are full cadence.
		var offscreen: bool = not Behavior.visible(p, 250.0)
		if scale_lod_enabled:
			offscreen=lod_tiers[index]==ScaleLOD.FAR and not ScaleLOD.urgent(c,profile,hunting,life.mode)
			# Keep reference motion/air/contact paths in living worlds. Only
			# view-mode noncritical motion can accumulate movement credit.
			if life.mode!="view":
				offscreen=false
		# A pending respiratory emergency cannot wait for hidden-margin motion cadence.
		# Likewise keep an already selected environmental refuge on the full path.
		# View mode retains its presentation-only cadence; no cognition switch
		# can disable the authoritative physiology or refuge owner.
		if life.mode!="view" and (air_due or refuge_due or neighbor.z>0.5):
			offscreen=false
		if offscreen:
			c.offscreen_dt += dt
			if float(c.offscreen_dt) < 0.19:
				continue
			local_dt = float(c.offscreen_dt)
			c.offscreen_dt = 0.0
		else:
			local_dt += float(c.offscreen_dt)
			c.offscreen_dt = 0.0
		var behavior_started:=Time.get_ticks_usec()
		var desired: Vector2=native_desired[index] if native_desired.size()==n and not Behavior.special_motion(spec) else Behavior.desired(c,elapsed)
		var cached_goal: Dictionary={}
		var cognitive_role:Dictionary={}
		var cognitive_goal:Dictionary={}
		var micro_route_selected:bool=false
		var routine_migration_selected:bool=false
		var goal_checked:=false
		var observe_reason:String=""
		c.action = "cruise"
		observe_reason="baseline_cruise"
		if anchored:
			c.action = "anchored"
			observe_reason="anchored"
		desired+=Vector2(neighbor.x,neighbor.y)
		var fleeing: bool=neighbor.z>0.5
		if fleeing:
			c.action = "escape"
			observe_reason="nearby_threat"
			if shape == "squid" and elapsed - float(c.last_action) > 6.0:
				c.last_action = elapsed
				ocean_event.emit({"type":"creature.escape.ink", "id":c.id, "position":p, "text":"*ink*"})
		# Food-web pursuit: use cooperative target if planned, otherwise local snapshot.
		# Feeding, surface visits and escape retain priority.
		if hunting and not air_due and not shape_diets[index].is_empty() and not offscreen and not anchored and not fleeing and float(c.satiety)<hunt_threshold and float(c.energy)>=20.0 and StageDiet.can_hunt(c) and not ecology.hunt_cooldown.has(c.uuid) and not ecology.combat.recovering(c,ecology.clock) and (str(c.partner_uuid).is_empty() or float(c.satiety)<55.0):
			cached_goal=ecology.steering(c,live)
			goal_checked=true
			var goal: Dictionary=cached_goal
			if goal.get("action","")=="pursuit" and micro_runtime.allow_pursuit(self,c,live):
				var pursuit_position:Vector2=goal.pos
				if cognition.enabled() and micro_runtime.enabled and ecology.pack_targets.has(c.uuid):
					var assignment:Dictionary=ecology.pack_targets[c.uuid]
					var observed_target:Dictionary=live.get(ecology.hunt_targets.get(c.uuid,""),{})
					if not observed_target.is_empty() and assignment.has("role"):
						var role_target:Vector2=cognition.role_position(c,observed_target,str(assignment.role),float(assignment.flank))
						if micro_runtime.allow_motion(p,role_target,c):
							pursuit_position=role_target
							cognitive_role={"role":assignment.role,"leader":assignment.leader,"target":observed_target.uuid,"position":role_target}
				desired=(pursuit_position-p).normalized()*speed*1.3
				c.action="pursuit"
				observe_reason="eligible_prey"
			elif shape!="orca":
				var pursuit_started:=Time.get_ticks_usec()
				var target_uuid: String=str(pursuit_cache.get(c.uuid,""))
				var target_index: int=int(uuid_rows.get(target_uuid,-1))
				if neighbor_solver.chooses(decision_tick,index,decision_interval,invalidated) or (target_index>=0 and (target_index>=positions.size() or p.distance_squared_to(positions[target_index])>=32400.0)):
					var closest:=32400.0
					target_index=-1
					if extended_backend and not hunting:
						native_scalar_calls+=1
						target_index=native_motion.kernel.nearest_prey(index)
					else:
						for j in grid.cached_nearby(p,180.0):
							if j==index or species_ids[j]==species_ids[index] or float(creatures[j].health)<=0.0 or not ecology.eligible_encounter(c,creatures[j]) or not ecology.combat.can_target(c,creatures[j],live):
								continue
							var dist: float=p.distance_squared_to(positions[j])
							if dist<closest:
								closest=dist
								target_index=j
					pursuit_cache[c.uuid]=str(creatures[target_index].uuid) if target_index>=0 else ""
				if target_index>=0 and target_index<creatures.size() and float(creatures[target_index].health)>0.0 and ecology.eligible_encounter(c,creatures[target_index]) and ecology.combat.can_target(c,creatures[target_index],live) and micro_runtime.can_detect(self,c,creatures[target_index]):
					desired=(positions[target_index]-p).normalized()*speed*1.3
					c.action="pursuit"
					observe_reason="eligible_prey"
				pursuit_us+=Time.get_ticks_usec()-pursuit_started
		# Predictive air seeking, with legacy visual fallback.
		if profile.breather and (air_due if air_model else fposmod(elapsed + float(c.phase) * 4.0, 28.0) < 6.0) and ecology.habitat.has_surface():
			desired.y = -speed
			if air_model:
				desired=ecology.habitat.air_velocity(c,speed,current)
			c.action = "surface"
			observe_reason="surface_route"
			if not offscreen and p.y <= (ecology.habitat.SURFACE_Y if ecology.habitat.active() else float(spec.min_y)) + 12.0 and elapsed - float(c.last_action) > 20.0:
				c.last_action = elapsed
				ocean_event.emit({"type":"creature.surface", "id":c.id, "position":p, "text":"puff"})
		# Retreat has priority over foraging/courtship, but not immediate escape or surfacing.
		if life.mode!="view" and not anchored and not offscreen and not fleeing and c.action!="surface" and ecology.territory_enabled and ecology.territory.retreats.has(c.uuid):
			var retreat_goal: Dictionary = ecology.territory.goal(c)
			desired=(Vector2(retreat_goal.pos)-p).limit_length(speed*1.2)
			c.action="retreat"
			observe_reason="territory_retreat"
		var best_index_native: int=-1
		var target: Dictionary = {}
		var best := 260.0 * 260.0
		var allowed_food:Array=spec.food if life.mode=="view" else (spec.food if life.mode=="pet" and not StageDiet.milk_dependent(c) else Ecology.Balance.manual_food(c))
		if not foods.is_empty() and not allowed_food.is_empty() and not offscreen and not fleeing and c.action not in ["surface","retreat"] and float(c.satiety) < (68.0 if not str(c.partner_uuid).is_empty() else 95.0):
			var food_started:=Time.get_ticks_usec()
			if extended_backend:
				var stage_mask:=0
				for kind in allowed_food:
					var code:=FOOD_TYPES.find(kind)
					if code>=0:
						stage_mask|=1<<code
				native_scalar_calls+=1
				var chosen: int=native_motion.kernel.nearest_food(p,stage_mask)
				if chosen>=0:
					target=foods[chosen]
					best_index_native=chosen
			else:
				var best_index:=2147483647
				for kind in allowed_food:
					if not food_by_kind.has(kind):
						continue
					var indices: Array=food_by_kind[kind]
					for local_index in food_kind_grids[kind].cached_nearby(p,260.0):
						var food_index: int=indices[local_index]
						var food: Dictionary=foods[food_index]
						if food.used:
							continue
						var distance_sq: float=p.distance_squared_to(food.pos)
						if distance_sq<best or (distance_sq==best and not target.is_empty() and food_index<best_index):
							best=distance_sq
							best_index=food_index
							target=food
			food_query_us+=Time.get_ticks_usec()-food_started
		if not target.is_empty():
			var fp: Vector2 = target.pos
			if not anchored:
				desired = (fp - p).normalized() * speed * 1.25
				c.action = "feed"
				observe_reason="compatible_food"
			if p.distance_to(fp) < 24.0 * maxf(0.6, float(spec.scale)):
				target.used = true
				if extended_backend:
					native_scalar_calls+=1
					native_motion.kernel.consume_food(best_index_native)
				consumed += 1
				if life.mode!="view":
					ecology.balance.ledger.add("foodConsumed",1.0)
					ecology.add_waste(p,0.12,"uneaten_food")
				if life.mode=="natural":
					ecology.balance.feed(c,0.88,true,ecology)
				else:
					Vitals.adjust(c,Vitals.SATIETY,7.0,vitals_kernel)
					if life.mode!="view":
						ecology.balance.queue_waste(c,0.22,true,ecology)
				if life.mode!="view" and not lifecycle_fault:
					if cognition.record(c,"food",p,Cognition.clock_for(self),decision_tick):
						cognition.observe_committed(self,c,live)
				if elapsed - float(c.last_expression) > 1.5:
					c.last_expression = elapsed
					ocean_event.emit({"type":"creature.feeding.success", "id":c.id, "position":p, "text":"gulp" if rng.randf() < 0.5 else "*chomp*"})
		if life.mode != "view" and life.breeding_enabled and not anchored and not offscreen and not fleeing and c.action not in ["surface","retreat","feed"] and float(c.satiety)>=55.0 and not str(c.partner_uuid).is_empty():
			var mate: Dictionary=live.get(c.partner_uuid,{})
			if not mate.is_empty():
				desired = (Vector2(mate.pos)-p).limit_length(speed*0.95)
				c.action = "courtship"
				observe_reason="active_pair"
		# Active contests and seeking a home interrupt non-urgent pursuit, never escape/surface/feeding.
		if life.mode!="view" and not anchored and not offscreen and not fleeing and c.action in ["cruise","pursuit","courtship"] and ecology.territory_enabled and ecology.territory.PREFERRED.has(shape) and (ecology.territory.engaged(c.uuid) or (c.action!="courtship" and float(c.satiety)>=55.0)):
			var home_goal: Dictionary=ecology.territory.goal(c)
			if home_goal.get("action","") in ["territory","challenge"]:
				desired=(Vector2(home_goal.pos)-p).limit_length(speed*1.15)
				c.action=home_goal.action
				observe_reason="territory_goal"
		if life.mode!="view" and not anchored and not offscreen and c.action=="cruise" and StageDiet.nursing_fraction(c)>0.0:
			var nursing_mother:=StageDiet.mother(c,live)
			if not nursing_mother.is_empty():
				var offset:Vector2=Vector2(nursing_mother.pos)-p
				if offset.length_squared()>900.0:
					desired=offset.limit_length(speed)
					c.action="follow"
					observe_reason="nursing_follow"
		elif life.mode!="view" and not anchored and not offscreen and c.action=="cruise" and c.stage=="juvenile":
			for parent_id in c.parents:
				var parent: Dictionary=live.get(parent_id,{})
				if Ecology.Social.care_allowed(parent,c,"follow") and ecology.runtime_region_pair(parent.spec,c.spec) and p.distance_squared_to(parent.pos)<pow(Ecology.Social.care_radius(parent,"follow"),2.0):
					var offset: Vector2=Vector2(parent.pos)-p
					if offset.length_squared()>2025.0:
						desired=offset.limit_length(speed)
						c.action="follow"
						observe_reason="parent_follow"
					break
		if life.mode!="view" and not anchored and not offscreen and c.action=="cruise":
			var local_goal: Dictionary=cached_goal if goal_checked else ecology.steering(c,live)
			if local_goal.get("action","")=="guard" and cognition.enabled() and micro_runtime.enabled:
				local_goal=ecology.active_guard(self,c,live)
			if local_goal.get("action","") in ["territory","challenge","retreat","scavenge","guard","follow"]:
				var offset: Vector2 = Vector2(local_goal.pos)-p
				desired=offset.limit_length(speed)
				c.action=local_goal.action
				observe_reason="local_ecology_goal"
		# Renewable owner-local group coordination; never override survival.
		if c.has("sharedGroup") or c.has("sharedGroupProposal") or c.has("sharedGroupLinks"):
			var route:Dictionary=shared_group_motion.get("rows",{}).get(str(c.uuid),{})
			var group_goal:Dictionary=preload("res://core/shared_school.gd").group_goal(c,life.mode=="natural" and ecology.environment_enabled and ecology.balance.boundary_mode(ecology)=="open",route)
			if not group_goal.is_empty() and not anchored and not offscreen and not fleeing and not air_due and not refuge_due and (c.action=="cruise" or (c.action=="follow" and observe_reason=="local_ecology_goal")):
				desired=(Vector2(group_goal.pos)-p).limit_length(speed)
				c.action="follow"
				observe_reason="shared_group_steering"
		# Temporary bilateral school steering is subordinate to local goals.
		if c.has("sharedSchool"):
			var school_goal:Dictionary=preload("res://core/shared_school.gd").goal(c,ecology.clock,life.mode=="natural" and ecology.environment_enabled and ecology.balance.boundary_mode(ecology)=="open")
			if not school_goal.is_empty() and not anchored and not offscreen and not fleeing and not air_due and c.action=="cruise":
				desired=(Vector2(school_goal.pos)-p).limit_length(speed)
				c.action="follow"
				observe_reason="shared_school_steering"
		# A current parental guard outranks discretionary pursuit or courtship,
		# but not feeding, retreat, respiratory or environmental emergencies.
		if hunting and not anchored and not offscreen and not fleeing and not air_due and not habitat_refuges.has(c.uuid) and c.action in ["cruise","pursuit","courtship","follow","scavenge","territory","guard"]:
			var guard:Dictionary=ecology.active_guard(self,c,live)
			if not guard.is_empty():
				desired=(Vector2(guard.pos)-p).limit_length(speed)
				c.action="guard"
				observe_reason="parental_guard"
		if hunting and not anchored and not offscreen and not fleeing and not air_due and c.action!="surface" and shape in Ecology.Combat.LARGE:
			var combat_goal:Dictionary=ecology.combat.goal(c,live,ecology.clock)
			if not combat_goal.is_empty():
				desired=(Vector2(combat_goal.pos)-p).limit_length(speed*1.3)
				c.action=combat_goal.action
				observe_reason="combat_goal"
				fleeing=c.action=="combat_retreat"
				if c.action=="combat_rest":
					desired*=0.2
		if not anchored and not fleeing and c.action not in ["surface","escape","combat_retreat","defend","intervene"]:
			var nursery:Dictionary=life.nursery_goal(c,ecology)
			if not nursery.is_empty():
				desired=(Vector2(nursery.pos)-p).limit_length(speed)
				c.action="nursery"
				observe_reason="nursery_goal"
		var resting_on_ice:bool=false
		if c.action=="cruise" and ecology.habitat.active() and not anchored and life.mode!="view" and ecology.environment_enabled:
			var migration:float=ecology.habitat.seasonal_goal(c)
			if migration!=0.0:
				desired.x+=migration*speed*0.35
				observe_reason="seasonal_steering"
			# Rest on the logical platform, only with ample air reserve.
			if ecology.habitat.ice_rest_available(c) and float(c.energy)<45.0 and float(c.get("air_seconds",0.0))<ecology.habitat.breath_limit(spec)*0.25:
				resting_on_ice=true
				observe_reason="ice_rest"
				desired=(ecology.habitat.ice_rest_target(c)-p).limit_length(speed*0.6)
				if p.distance_to(ecology.habitat.ice_rest_target(c))<30.0:
					Vitals.adjust(c,Vitals.ENERGY,(dt if scale_lod_enabled else local_dt)*0.5,vitals_kernel)
		# Risk steering persists between ecology samples, not a one-frame pulse.
		# Air, immediate escape, nursery and protective actions retain priority.
		if life.mode!="view" and ecology.environment_enabled and not anchored and not offscreen and not fleeing and not resting_on_ice and c.action in ["cruise","pursuit","courtship","territory","scavenge","combat_rest","follow"] and habitat_refuges.has(c.uuid):
			var target_y:float=float(habitat_refuges[c.uuid])
			desired.y=clampf((target_y-p.y)*0.6-current.y,-speed,speed)
			c.action="cruise"
			observe_reason="environment_refuge"
		# Experimental local choices never supersede immediate escape, air or nursery.
		if micro_runtime.enabled and not anchored and not offscreen and not fleeing and not air_due and not refuge_due and not resting_on_ice and c.action=="cruise" and life.mode!="view" and ecology.environment_enabled:
			var micro_goal: Dictionary = micro_runtime.goal(self,c,index,decision_tick)
			# A retained inspection may continue over ordinary benthic drift,
			# but never over a shelter, feeding, detour or retained route.
			var inspect_override:bool=micro_goal.get("kind","")=="local_benthic" and (cognition.retains_inspection(str(c.uuid)) or micro_runtime.objects.holds(str(c.uuid)))
			var social_override:bool=micro_goal.get("kind","")=="local_migration" and cognition.social_migration_window(c,index,decision_tick)
			if micro_goal.is_empty() or inspect_override or social_override:
				cognitive_goal=cognition.goal(self,c,index,decision_tick,social_override)
			if not cognitive_goal.is_empty():
				observe_reason="cognitive_goal"
				desired=(Vector2(cognitive_goal.position)-p).limit_length(speed*0.6)
			elif not micro_goal.is_empty():
				observe_reason="local_micro_route"
				micro_route_selected=true
				routine_migration_selected=micro_goal.get("kind","")=="local_migration"
				desired=(Vector2(micro_goal.position)-p).limit_length(speed)
		# Child guidance is a local response to committed parent motion,
		# subordinate to the current MICRO route and survival priorities.
		if micro_runtime.enabled and not anchored and not offscreen and not fleeing and not air_due and not resting_on_ice and life.mode!="view" and ecology.environment_enabled and not habitat_refuges.has(c.uuid) and c.action in ["cruise","follow"] and (cognitive_goal.is_empty() or cognitive_goal.get("kind")=="explore") and (not micro_route_selected or routine_migration_selected) and c.stage=="juvenile":
			var follow_guide:Dictionary=cognition.guide_follow_goal(self,c)
			if not follow_guide.is_empty():
				cognition.interrupt(str(c.uuid))
				cognitive_goal=follow_guide
				micro_route_selected=false
				desired=(Vector2(follow_guide.position)-p).limit_length(speed*0.6)
				c.action="follow"
				observe_reason="child_guidance"
		# Final priority fence, before shared script/native integration.
		if air_due:
			desired=ecology.habitat.air_velocity(c,speed,current)
			c.action="surface"
			observe_reason="air_due"
			fleeing=false
			resting_on_ice=false
		# Refuges keep the ordinary cruise action for compatibility; that is
		# not evidence of discretionary exploration or an accepted role.
		var suppress_cognition:bool=air_due or refuge_due or fleeing or resting_on_ice or micro_route_selected
		if suppress_cognition:
			cognition.interrupt(str(c.uuid))
			cognitive_goal={}
			cognitive_role={}
		# Automatic science can only adjust the already selected steering vector;
		# respiratory, refuge, escape and rest paths remain authoritative.
		desired=science_rules.steer(c,desired,speed,elapsed,c.action,life.mode=="view" or air_due or refuge_due or fleeing or resting_on_ice)
		var adaptation_factor:float=1.0
		if adaptation_motion and not anchored and not offscreen and not suppress_cognition and cognitive_goal.is_empty() and cognitive_role.is_empty() and cached_goal.is_empty() and spec.id in ecology.AdaptationExperiment.PILOT_IDS and bundled_region_specs.get(spec.id,{})==spec:
			adaptation_factor=ecology.adaptation_experiment.cruise_factor(c,ecology.clock,ecology.habitat.light_at(p.y,ecology.light))
			desired*=adaptation_factor
		if c.action in ["cruise","anchored","courtship","territory","challenge","scavenge","guard","follow"]:
			desired *= Life.motion_factor(c)
		behavior_us+=Time.get_ticks_usec()-behavior_started
		var integration_started:=Time.get_ticks_usec()
		# Habitat bands are logical world coordinates. Migrants wrap only beyond both hidden margins.
		var band:Vector2=ecology.habitat.activity_band(spec)
		if band.x>band.y:
			band=Vector2(float(spec.min_y),float(spec.max_y))
		var low:float=ecology.habitat.SURFACE_Y if (ecology.habitat.active() or air_due) and (c.action in ["surface","nursery"] or resting_on_ice) else band.x
		var high:float=band.y
		# After recovery (or restore into an older render band) swim back,
		# rather than teleporting to the normal activity band in one tick.
		if (ecology.habitat.active() or air_model) and not anchored and not air_due and c.action!="nursery" and not resting_on_ice:
			if p.y<low:
				desired.y=maxf(desired.y,minf(speed,(low-p.y)*0.7)-current.y)
				low=p.y
			elif p.y>high:
				desired.y=minf(desired.y,-minf(speed,(p.y-high)*0.7)-current.y)
				high=p.y
		if air_due:
			migratory=false # do not wrap out of the selected breathing route
		var bounds: Vector2=Behavior.bounds(shape)
		var motion_flags: int=int(anchored)|int(migratory)<<1|int(fleeing)<<2
		var integrated_ok:=false
		var resident_committed:=false
		var micro_collision: bool = micro_runtime.enabled and not anchored and not air_due and c.action!="nursery" and ecology.environment_enabled and life.mode!="view"
		var effective_current: Vector2 = micro_runtime.movement_current(self,p,current) if micro_collision else current
		var opening_position: Vector2 = p
		if resident_motion_enabled and vitals_kernel!=null:
			if compact_integration:
				native_scalar_calls+=1
				var committed: Vector4
				if micro_collision and vitals_kernel.has_method("resident_integrate_checked"):
					var proposed: Vector4 = native_motion.kernel.integrate_compact(p,v,desired,effective_current,speed,local_dt,bounds,Vector2(low,high),motion_flags)
					var endpoint: Vector2 = Vector2(proposed.x,proposed.y)
					var blocked: bool = proposed.is_finite() and absf(endpoint.x-p.x)<SIZE.x and not micro_runtime.allow_motion(p,endpoint,c)
					committed=vitals_kernel.resident_integrate_checked(str(c.uuid),Vector4(p.x,p.y,v.x,v.y),desired,effective_current,speed,local_dt,bounds,Vector2(low,high),motion_flags,blocked)
				else:
					# Old native binaries retain ownership; no mirror-only correction.
					# Preview can stop a blocked movement with the existing owner call.
					var resident_flags: int = motion_flags
					if micro_collision:
						var proposed: Vector4 = native_motion.kernel.integrate_compact(p,v,desired,effective_current,speed,local_dt,bounds,Vector2(low,high),motion_flags)
						var endpoint: Vector2 = Vector2(proposed.x,proposed.y)
						if proposed.is_finite() and absf(endpoint.x-p.x)<SIZE.x and not micro_runtime.allow_motion(p,endpoint,c):
							resident_flags|=1
						micro_runtime.collision_backend="native_legacy_stop"
					committed=vitals_kernel.resident_integrate(str(c.uuid),Vector4(p.x,p.y,v.x,v.y),desired,effective_current,speed,local_dt,bounds,Vector2(low,high),resident_flags)
				if committed.is_finite():
					p=Vector2(committed.x,committed.y)
					v=Vector2(committed.z,committed.w)
					integrated_ok=true
					resident_committed=true
				else:
					resident_motion_enabled=false
			else:
				resident_motion_enabled=false
		if not integrated_ok and compact_integration:
			native_scalar_calls+=1
			var result: Vector4=native_motion.kernel.integrate_compact(p,v,desired,effective_current,speed,local_dt,bounds,Vector2(low,high),motion_flags)
			if result.is_finite():
				p=Vector2(result.x,result.y)
				v=Vector2(result.z,result.w)
				integrated_ok=true
		elif not integrated_ok and extended_backend and (migratory or bounds==Vector2(12,1268)):
			# Legacy API 3 uses hard-coded horizontal bounds.
			native_scalar_calls+=1
			var integrated: PackedVector2Array=native_motion.kernel.integrate(p,v,desired,effective_current,speed,local_dt,low,high,motion_flags)
			if integrated.size()==2 and integrated[0].is_finite() and integrated[1].is_finite():
				p=integrated[0]
				v=integrated[1]
				integrated_ok=true
		if not integrated_ok:
			if not migratory and not anchored:
				if p.x < 95.0:
					desired.x = maxf(desired.x, speed)
				elif p.x > SIZE.x - 95.0:
					desired.x = minf(desired.x, -speed)
			if p.y < low:
				desired.y += (low - p.y) * 2.0
			elif p.y > high:
				desired.y -= (p.y - high) * 2.0
			if not anchored:
				desired += effective_current
			if anchored:
				desired = Vector2.ZERO
				v = Vector2.ZERO
			v = v.lerp(desired.limit_length(speed * (1.8 if fleeing else 1.3)), minf(1.0, local_dt * 2.5))
			p += v * local_dt
			if migratory:
				p.x = wrapf(p.x, bounds.x, bounds.y)
			else:
				p.x = clampf(p.x, bounds.x, bounds.y)
			p.y = clampf(p.y, low, high)
		# Nonresident compact/legacy/reference integrators are pure calculations.
		# Native resident transactions are fenced before their single commit above.
		if micro_collision and not resident_committed:
			if absf(p.x-opening_position.x)<SIZE.x and not micro_runtime.allow_motion(opening_position,p,c):
				p=opening_position
				v=Vector2.ZERO
		if ecology.habitat.active() and ecology.environment_enabled and life.mode!="view":
			var ice_limit:float=ecology.habitat.ice_collision_y(c,p)
			if p.y<ice_limit:
				if resident_committed:
					native_scalar_calls+=1
					var corrected:Vector4=vitals_kernel.resident_ice(str(c.uuid),Vector4(p.x,p.y,v.x,v.y),ice_limit)
					if corrected.is_finite():
						p=Vector2(corrected.x,corrected.y)
						v=Vector2(corrected.z,corrected.w)
					else:
						resident_motion_enabled=false
						resident_committed=false
				if not resident_committed:
					p.y=ice_limit
					v.y=maxf(0.0,v.y)
		c.pos = p
		if not observe_reason.is_empty():
			observe_decisions[str(c.uuid)]={"action":str(c.action),"reason":observe_reason,"tick":decision_tick}
		if adaptation_factor<1.0 and not lifecycle_fault:
			ecology.adaptation_experiment.settle_cruise(c,adaptation_factor,opening_position,p,local_dt,vitals_kernel)
		micro_runtime.publish_motion(c,p)
		if life.mode!="view":
			if not lifecycle_fault and not suppress_cognition:
				# Guide receipt must validate against the still-retained plan;
				# intent arrival may consume that plan immediately afterward.
				cognition.publish_guide_motion(c,cognitive_goal,opening_position,p)
				var arrived:bool=false
				if cognitive_goal.get("kind")!="object_carry":
					arrived=cognition.publish_intent(c,cognitive_goal,opening_position,p,Cognition.clock_for(self),decision_tick)
				if micro_runtime.objects.holds(str(c.uuid)) or cognitive_goal.get("kind")=="object_grab":
					micro_runtime.objects.commit(micro_runtime.layout,c,cognitive_goal,opening_position,p,micro_runtime.radius(c),decision_tick,arrived)
				cognition.publish_play_motion(c,cognitive_goal,opening_position,p)
				cognition.publish_motion(c,opening_position,p,Cognition.clock_for(self),decision_tick,index)
			else:
				micro_runtime.objects.release(str(c.uuid),decision_tick)
			cognition.invalidate_role(c,cognitive_role)
			if not lifecycle_fault and not cognitive_role.is_empty() and Cognition.hunt_ready(c):
				cognition.publish_role_motion(c,cognitive_role,opening_position,p,Cognition.clock_for(self))
		if life.mode!="view" and ecology.environment_enabled:
			# Deferred view-mode movement credit is not respiratory time.
			var physiology_dt:float=dt if scale_lod_enabled else local_dt
			ecology.habitat.air_step(c,p,physiology_dt,life.mode=="natural",life.natural_death,air_kernel,vitals_kernel)
		c.vel = v
		if absf(v.x) > 3.0:
			c.dir = signf(v.x)
		integration_us+=Time.get_ticks_usec()-integration_started
	if life.mode!="view":
		for food in foods:
			if not food.used and float(food.age)>=35.0:
				ecology.balance.ledger.add("foodExpired",1.0)
				ecology.add_waste(food.pos,1.0,"uneaten_food")
	foods = foods.filter(func(f: Dictionary) -> bool: return not f.used and float(f.age) < 35.0)
	if life.mode!="view" and not lifecycle_fault:
		cognition.finish_play(self)
	var moved:=Time.get_ticks_usec()
	var life_before:float=life.clock+life.accumulator
	var eco_before:float=ecology.clock+ecology.accumulator
	var living:bool=life.mode!="view"
	ecology.tick(self,dt)
	var ecological:=Time.get_ticks_usec()
	if not lifecycle_fault:
		life.tick(self,dt)
	if background_steering_interval>0 and not lifecycle_fault:
		var clock_ok:bool=background_clock_audit.audit_clock(life_before,eco_before,life.clock+life.accumulator,ecology.clock+ecology.accumulator,dt,living)
		background_steering_audit={"interval":background_steering_interval,"decisionsEvaluated":neighbor_solver.evaluated,"residents":n,"clock":background_clock_audit.clock_audit.duplicate(true)}
		if not clock_ok:
			lifecycle_fault=true
			push_error("background steering lost biological time")
	if scale_lod_enabled and not lifecycle_fault and not scale_lod.audit_clock(life_before,eco_before,life.clock+life.accumulator,ecology.clock+ecology.accumulator,dt,living):
		lifecycle_fault=true
		push_error("regional LOD lost biological or ecological time")
	# Derived membership is published only after movement/lifecycle. No
	# extra birth/death event, resource transfer or coordinate rewrite.
	if not region_index.sync(creatures):
		lifecycle_fault=true
		push_error("spatial membership rejected; world fenced")
	var finished:=Time.get_ticks_usec()
	movement_us=moved-started
	ecology_us=ecological-moved
	life_us=finished-ecological
	tick_us=finished-started
	decision_tick+=1
