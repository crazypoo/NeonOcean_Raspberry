extends RefCounted
## First-world generation only. The request has already been owner-authorized by
## the radio service. Revalidate its shape and derive all population on-device.
const Catalog=preload("res://core/ocean_catalog.gd")
const Founders=preload("res://core/scale_founders.gd")
const Capacity=preload("res://core/capacity_contract.gd")
const STARTERS=["pacific_reef","atlantic_reef","indian_reef","indian_seagrass","pacific_kelp","atlantic_shelf","pacific_deep","atlantic_deep","indian_deep","arctic_ice","arctic_shelf","southern_ice","southern_shelf","southern_open","arctic_deep"]
const INITIAL_BIRTH_RESERVE:=20

static func whole(v: Variant,low: int,high: int) -> bool:
	return (v is int or v is float) and is_finite(float(v)) and v==floor(float(v)) and v>=low and v<=high

static func generate(sim,scenes,record: Dictionary) -> bool:
	if sim.world_ready or not sim.creatures.is_empty() or not sim.life.lineage.is_empty():
		return false
	var seed_value:int=sim.rng.seed
	var ok:=generate_uncommitted(sim,scenes,record)
	if not ok and not sim.bootstrap_config.is_empty():
		# Only an empty, never-published world is eligible for this reset.
		# Persistence still refuses the first save after generation failure.
		if not sim.setup(seed_value,false):
			sim.lifecycle_fault=true
		sim.world_ready=false
	return ok

static func generate_uncommitted(sim,scenes,record:Dictionary) -> bool:
	if record.size()!=5 or record.get("schemaVersion")!=1 or not record.get("requestId") is String or record.requestId.length()!=36 or not record.get("config") is Dictionary:
		return false
	if not whole(record.get("modeRevision"),0,4294967294) or not whole(record.get("lifetimeRevision"),0,4294967294):
		return false
	var c: Dictionary=record.config
	var required:Array=["catalogVersion","oceanId","biomeId","mode","timeScale","acceptProvisional"]
	for key in required:
		if not c.has(key):
			return false
	for key in c:
		if not required.has(key) and key not in ["ventField","initialCount","worldCapacity"]:
			return false
	if c.get("catalogVersion")!=1 or c.get("acceptProvisional")!=true or not ["view","pet","natural"].has(c.get("mode")) or not whole(c.get("timeScale"),1,365) or not STARTERS.has(c.get("biomeId")):
		return false
	var catalog=Catalog.new()
	if not catalog.load_catalog():
		return false
	var b: Dictionary=catalog.biome(str(c.biomeId))
	if b.is_empty() or b.oceanId!=c.get("oceanId") or b.get("activation")!="catalog_only" or not b.get("runtime",{}).get("ready",false):
		return false
	if c.has("ventField") and (c.ventField!=true or c.mode!="natural" or b.get("runtime",{}).get("ventFieldAvailable",false)!=true):
		return false
	var defs: Dictionary=sim.population_definitions()
	var runtime_limit:int=sim.runtime_capacity_limit
	var seed: Dictionary=b.seedPopulation.duplicate(true)
	var expected:int=int(b.seedCapacity)
	if c.get("ventField",false)==true:
		seed["tube_worm"]=3
		expected+=3
	if c.has("worldCapacity"):
		if not c.has("initialCount") or not whole(c.worldCapacity,Capacity.RELEASE_RESIDENTS,Capacity.NATIVE_EXPLORATION_MAX) or not Capacity.is_supported_profile(int(c.worldCapacity)):
			return false
		runtime_limit=Capacity.runtime_limit(int(c.worldCapacity))
	if c.has("initialCount"):
		if not whole(c.initialCount,1,Capacity.NATIVE_EXPLORATION_MAX):
			return false
		expected=int(c.initialCount)
		seed=Founders.plan(seed,expected,int(c.worldCapacity) if c.has("worldCapacity") else -1)
		if seed.is_empty():
			return false
	var total:=0
	for sid in seed:
		if not defs.has(sid) or not whole(seed[sid],1,20):
			return false
		var spec:Dictionary=defs[sid]
		var thermal:Array=sim.ecology.Balance.profile({"spec":spec})
		var temp:float=(float(b.environment.temperatureC[0])+float(b.environment.temperatureC[1]))*0.5
		if temp<float(thermal[3]) or temp>float(thermal[4]) or (not b.runtime.surfaceAccess and sim.ecology.habitat.Behavior.BREATHERS.has(spec.shape)):
			return false
		total+=int(seed[sid])
	if total<1 or total>runtime_limit-INITIAL_BIRTH_RESERVE or total!=expected:
		return false
	# Bind the requested world profile only after the request has passed all
	# shape, catalog, and founder checks. The process environment is the
	# default; a persisted worldCapacity is the authoritative per-world ceiling.
	if not sim.native_motion.bind_runtime_limit(runtime_limit):
		return false
	sim.bootstrap_config=record.duplicate(true)
	sim.runtime_capacity_limit=runtime_limit
	# Persist the effective profile even when the request used the launch
	# default. A world restored on another Pi must not silently fall back to
	# that machine's environment profile.
	sim.bootstrap_config["runtimeCapacity"]=int(c.worldCapacity) if c.has("worldCapacity") else Capacity.profile_population()
	sim.bootstrap_config.seedSpecies=seed.keys()
	sim.bootstrap_config.initialCount=total
	if not sim.ecology.habitat.configure(str(c.biomeId)):
		return false
	if c.get("ventField",false)==true and not sim.ecology.habitat.configure_vent():
		return false
	sim.ecology.temperature=(float(b.environment.temperatureC[0])+float(b.environment.temperatureC[1]))*0.5
	sim.ecology.salinity=(float(b.environment.salinityPSU[0])+float(b.environment.salinityPSU[1]))*0.5
	sim.ecology.light=float(b.environment.light)
	for sid in seed:
		var spec:Dictionary=defs[sid]
		if sim.habitat_spawn_layer(spec,(float(spec.min_y)+float(spec.max_y))*0.5,false).is_empty():
			return false
	# Only authorized catalog seed IDs. Custom resource installation does not
	# auto-spawn; legacy scenes cannot append unrelated founders.
	var ordered:Array=seed.keys()
	if c.has("initialCount"):
		ordered.sort()
	for sid in ordered:
		var spec: Dictionary=defs[sid].duplicate(true)
		if not sim.ecology.habitat.can_reside(spec):
			return false
		spec.count=int(seed[sid])
		if c.get("ventField",false)==true and sid=="tube_worm":
			for i in range(int(spec.count)):
				var pos:Vector2=sim.ecology.habitat.VENT_CENTER+Vector2((float(i)-1.0)*45.0,0.0)
				if sim._spawn_individual(spec,pos,1.0).is_empty():
					return false
		else:
			sim._spawn_species(spec)
	if sim.lifecycle_fault or sim.creatures.size()!=total or sim.life.lineage.size()!=total:
		return false
	sim.ecology.habitat.sync_column(sim.ecology)
	if not sim.ecology.habitat.has_surface():
		for key in ["phyto","seaweed"]:
			sim.ecology.balance.take(key,float(sim.ecology.balance.stocks[key]))
		# Initial deep-water stocks are an explicitly accounted provision.
		sim.ecology.balance.grow("benthos",120.0)
	sim.life.set_mode(str(c.mode))
	sim.life.time_scale=int(c.timeScale)
	scenes.mode_override=str(c.mode)
	scenes.mode_revision=int(record.modeRevision)
	scenes.lifetime_revision=int(record.lifetimeRevision)
	return true
