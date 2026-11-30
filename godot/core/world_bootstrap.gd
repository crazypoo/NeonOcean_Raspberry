extends RefCounted
## First-world generation only. The request has already been owner-authorized by
## the radio service. Revalidate its shape and derive all population on-device.
const Catalog=preload("res://core/ocean_catalog.gd")
const STARTERS=["pacific_reef","atlantic_reef","indian_reef","indian_seagrass","pacific_kelp","atlantic_shelf","pacific_deep","atlantic_deep","indian_deep","arctic_ice","arctic_shelf","southern_ice","southern_shelf","southern_open","arctic_deep"]

static func whole(v: Variant,low: int,high: int) -> bool:
	return (v is int or v is float) and is_finite(float(v)) and v==floor(float(v)) and v>=low and v<=high

static func generate(sim,scenes,record: Dictionary) -> bool:
	if sim.world_ready or not sim.creatures.is_empty() or not sim.life.lineage.is_empty():
		return false
	if record.size()!=5 or record.get("schemaVersion")!=1 or not record.get("requestId") is String or record.requestId.length()!=36 or not record.get("config") is Dictionary:
		return false
	if not whole(record.get("modeRevision"),0,4294967294) or not whole(record.get("lifetimeRevision"),0,4294967294):
		return false
	var c: Dictionary=record.config
	if c.size()!=(7 if c.has("ventField") else 6) or c.get("catalogVersion")!=1 or c.get("acceptProvisional")!=true or not ["view","pet","natural"].has(c.get("mode")) or not whole(c.get("timeScale"),1,365) or not STARTERS.has(c.get("biomeId")):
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
	var seed: Dictionary=b.seedPopulation.duplicate(true)
	var expected:int=int(b.seedCapacity)
	if c.get("ventField",false)==true:
		seed["tube_worm"]=3
		expected+=3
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
	if total<1 or total>80 or total!=expected:
		return false
	sim.bootstrap_config=record.duplicate(true)
	sim.bootstrap_config.seedSpecies=seed.keys()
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
	for sid in seed:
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
	if sim.creatures.size()!=total:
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
