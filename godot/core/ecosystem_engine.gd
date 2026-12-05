extends RefCounted
const Graph=preload("res://core/world_graph.gd")
var graph_kernel=null
const Vitals=preload("res://core/vital_state.gd")
const StageDiet=preload("res://core/life_stage_diet.gd")
const Health=preload("res://core/health_history.gd")
## Arcade food web and water budget. Values are game indices, not aquarium advice.
const Behavior = preload("res://core/ocean_behavior.gd")
const Life = preload("res://core/life_engine.gd")
const Social = preload("res://core/social_engine.gd")
const Territory = preload("res://core/territory_engine.gd")
const Combat = preload("res://core/combat_engine.gd")
const Grid = preload("res://core/spatial_grid.gd")
const Balance = preload("res://core/ecobalance.gd")
const FoodWeb = preload("res://core/food_web.gd")
var balance=Balance.new()
const AdaptationExperiment=preload("res://core/adaptation_experiment.gd")
var adaptation_experiment=AdaptationExperiment.new()
const RegionEvents=preload("res://core/region_events.gd")
var region_events=RegionEvents.new()
var biome_id:String=""
const Habitat=preload("res://core/regional_environment.gd")
var habitat=Habitat.new()
const DIET := {
	"fish":["zoo"],"clownfish":["zoo"],"seahorse":["krill","zoo"],
	"shark":["fish","clownfish","krill","squid","seal"],
	"orca":["fish","clownfish","squid","seal","shark","whale","humpback","pilot","sperm","turtle"],
	"whale":["krill","zoo"],"humpback":["krill","zoo","fish"],"pilot":["squid","fish"],"sperm":["squid","fish"],"dolphin":["fish","squid"],"seal":["fish","squid","krill"],
	"turtle":["seaweed","jelly"],"squid":["fish","shrimp","krill"],"octopus":["shrimp","crab","snail"],
	"shrimp":["phyto","zoo"],"krill":["phyto"],"crab":["snail","shrimp"],"hermit":["seaweed"],
	"starfish":["snail"],"snail":["seaweed"],"jelly":["zoo","krill"],
	"coral":["zoo"],"anemone":["shrimp","zoo"],"seaweed":[],"phyto":[],"zoo":["phyto"]
}
const REGIONAL_DIET := {
	"giant_pacific_octopus":["crab","shrimp","snail","fish"],
	"hawaiian_monk_seal":["fish","squid","octopus"],
	"pacific_bluefin_tuna":["fish","squid","krill"],
	"japanese_spider_crab":["snail","shrimp"],
	"atlantic_cod":["fish","shrimp","krill"],
	"atlantic_herring":["zoo","krill"],
	"north_atlantic_right_whale":["zoo","krill"],
	"atlantic_goliath_grouper":["fish","crab","shrimp","octopus"],
	"queen_conch":["seaweed"],
	"indian_ocean_humpback_dolphin":["fish","squid"],
	"seychelles_anemonefish":["zoo"],
	"seagrass":[],
	"beluga":["fish","squid","shrimp"],
	"bowhead_whale":["zoo","krill"],
	"greenland_shark":["fish","squid"],
	"arctic_cod":["zoo","krill"],
	"ringed_seal":["fish","krill"],
	"ice_algae":[],
	"leopard_seal":["fish","squid","krill","seal"],
	"antarctic_silverfish":["zoo","krill"],
	"antarctic_krill":["phyto"],
	"giant_squid":["fish","squid","shrimp"],
	"cold_water_coral":["zoo"],
	"kelp":[],
	"sea_otter":["snail","crab","starfish"],
	"wolf_eel":["crab","snail","fish"],
	"american_lobster":["shrimp","snail"],
	"dugong":["seaweed"],
	"west_indian_ocean_coelacanth":["fish","shrimp","squid","krill"],
	"reef_manta_ray":["zoo","krill"],
	"whale_shark":["zoo","krill"],
	"narwhal":["fish","shrimp","squid","krill"],
	"walrus":["snail","crab"],
	"emperor_penguin":["fish","shrimp","squid","krill"],
	"adelie_penguin":["fish","shrimp","squid","krill"],
	"crabeater_seal":["krill"],
	"deep_sea_anglerfish":["fish","shrimp","squid","krill"],
	"deep_sea_brittle_star":[],
	"sea_cucumber":[],
	"sea_urchin":["seaweed"],
	"garibaldi":["zoo","krill"],
	"california_sheephead":["fish","shrimp","squid","krill"],
	"pacific_halibut":["fish","shrimp","squid","krill"],
	"chum_salmon":["fish","shrimp","squid","krill"],
	"pacific_sardine":["zoo","krill"],
	"black_rockfish":["fish","shrimp","squid","krill"],
	"california_sea_lion":["fish","shrimp","squid","krill"],
	"pacific_white_sided_dolphin":["fish","shrimp","squid","krill"],
	"crown_of_thorns":["coral"],
	"giant_clam":["zoo"],
	"atlantic_mackerel":["zoo","krill"],
	"haddock":["fish","shrimp","squid","krill"],
	"european_hake":["fish","shrimp","squid","krill"],
	"atlantic_bluefin_tuna":["fish","shrimp","squid","krill"],
	"harbor_porpoise":["fish","shrimp","squid","krill"],
	"gray_seal":["fish","shrimp","squid","krill"],
	"queen_angelfish":["zoo","krill"],
	"stoplight_parrotfish":["seaweed"],
	"caribbean_spiny_lobster":["shrimp","snail"],
	"atlantic_sea_scallop":["zoo"],
	"powder_blue_tang":["seaweed"],
	"regal_angelfish":["zoo","krill"],
	"moorish_idol":["zoo","krill"],
	"humphead_wrasse":["fish","shrimp","squid","krill"],
	"giant_trevally":["fish","shrimp","squid","krill"],
	"indian_mackerel":["zoo","krill"],
	"longnose_butterflyfish":["zoo","krill"],
	"indian_ocean_bottlenose":["fish","shrimp","squid","krill"],
	"tiger_shark":["fish","shrimp","squid","krill"],
	"giant_tiger_prawn":["phyto","zoo"],
	"shorthorn_sculpin":["fish","shrimp","squid","krill"],
	"arctic_char":["fish","shrimp","squid","krill"],
	"capelin":["zoo","krill"],
	"northern_shrimp":["phyto","zoo"],
	"bearded_seal":["fish","shrimp","squid","krill"],
	"harp_seal":["fish","shrimp","squid","krill"],
	"hooded_seal":["fish","shrimp","squid","krill"],
	"arctic_copepod":["phyto"],
	"weddell_seal":["fish","shrimp","squid","krill"],
	"southern_elephant_seal":["fish","shrimp","squid","krill"],
	"chinstrap_penguin":["fish","shrimp","squid","krill"],
	"gentoo_penguin":["fish","shrimp","squid","krill"],
	"antarctic_toothfish":["fish","shrimp","squid","krill"],
	"mackerel_icefish":["fish","shrimp","squid","krill"],
	"crystal_krill":["phyto"],
	"antarctic_squid":["fish","shrimp","squid","krill"],
	"green_sea_turtle":["seaweed"],
	"hawksbill_turtle":["jelly","anemone"],
	"oceanic_manta":["zoo","krill"],
	"moon_jelly":["fish","shrimp","squid","krill"],
	"common_octopus":["fish","shrimp","squid","krill"],
	"tube_worm":["zoo"],
	"marine_diatoms":[],
	"marine_dinoflagellates":[]
}
static func diet_for(spec: Dictionary) -> Array:
	return FoodWeb.prey_ids(spec)
const FILTER_FEEDERS := ["whale","humpback","coral","krill"]
const SCAVENGERS := ["shrimp","crab","hermit","starfish","snail"]
const PRODUCERS := ["seaweed","phyto"]
const REGIONAL_FILTER_FEEDERS := ["reef_manta_ray","oceanic_manta","whale_shark","crabeater_seal","north_atlantic_right_whale","bowhead_whale","giant_clam","atlantic_sea_scallop","tube_worm"]
static func filter_feeder(spec:Dictionary) -> bool:
	return FoodWeb.filter_feeder(spec)
static func scavenger(spec:Dictionary) -> bool:
	return FoodWeb.scavenger(spec)

const STEP := 0.2
const MAX_DETRITUS := 96
var combat = Combat.new()
var social = Social.new()
var territory = Territory.new()
var grid = Grid.new()
var clock: float = 0.0
var accumulator: float = 0.0
var water_accumulator: float = 0.0
var social_accumulator: float = 0.0
var hunt_cooldown: Dictionary = {}
var hunt_targets: Dictionary = {}
var pack_targets: Dictionary = {}
var guard_targets: Dictionary = {}
var _detritus: Array[Dictionary] = []
var detritus: Array[Dictionary]:
	get:
		return Graph.read(graph_kernel,"detritus",_detritus)
	set(value):
		if Graph.read_isolated(graph_kernel):
			push_error("cannot replace native-owned detritus projection")
			return
		_detritus=value

# Native owner writes; backing values remain the compatible synchronous read view.
var environment_kernel=null
var oxygen: float = 90.0:
	set(value):
		oxygen=commit_environment(0,oxygen,value)
var quality: float = 95.0:
	set(value):
		quality=commit_environment(1,quality,value)
var nutrients: float = 12.0
var temperature: float = 24.0:
	set(value):
		temperature=commit_environment(2,temperature,value)
var salinity: float = 35.0:
	set(value):
		salinity=commit_environment(3,salinity,value)
var aeration: float = 0.7:
	set(value):
		aeration=commit_environment(4,aeration,value)
var light: float = 0.8:
	set(value):
		light=commit_environment(5,light,value)
var captures: int = 0
var cooperative_captures: int = 0
var scavenged: float = 0.0
var symbioses: int = 0
var predation_enabled: bool = true
var lethal_predation: bool = true # effective only in natural mode
var territory_enabled: bool = true
var symbiosis_enabled: bool = true
var environment_enabled: bool = true

func bind_native_environment(motion) -> void:
	environment_kernel=null
	if OS.get_environment("NEONOCEAN_NATIVE_LIFE")=="0" or not motion.active():
		return
	var kernel=motion.kernel
	for method in ["environment_sync","environment_commit","environment_clear","environment_checkpoint"]:
		if not kernel.has_method(method):
			return
	if kernel.environment_sync(PackedFloat64Array([oxygen,quality,temperature,salinity,aeration,light])):
		environment_kernel=kernel

func commit_environment(field:int,before:float,value:float) -> float:
	if environment_kernel!=null:
		var committed:float=environment_kernel.environment_commit(field,before,value)
		if is_finite(committed):
			return committed
		environment_kernel.environment_clear()
		environment_kernel=null
	return value

func apply_native_oxygen(value:float) -> void:
	var kernel=environment_kernel
	environment_kernel=null
	oxygen=value
	environment_kernel=kernel

func environment_checkpoint() -> PackedFloat64Array:
	if environment_kernel!=null:
		var rows:PackedFloat64Array=environment_kernel.environment_checkpoint()
		if rows.size()==6:
			return rows
	return PackedFloat64Array([oxygen,quality,temperature,salinity,aeration,light])

func reset() -> void:
	adaptation_experiment.clear()
	graph_kernel=null
	environment_kernel=null
	habitat.graph_kernel=null
	habitat.aux_kernel=null
	habitat.bed.graph_kernel=null
	mixing_policy="strict"
	biome_id=""
	habitat.clear()
	balance.reset()
	region_events.clear()
	combat.reset()
	social.reset()
	territory.reset()
	clock=0.0
	accumulator=0.0
	water_accumulator=0.0
	social_accumulator=0.0
	hunt_cooldown.clear()
	hunt_targets.clear()
	pack_targets.clear()
	guard_targets.clear()
	_detritus.clear()
	oxygen=90.0
	quality=95.0
	nutrients=12.0
	temperature=24.0
	salinity=35.0
	aeration=0.7
	light=0.8
	captures=0
	cooperative_captures=0
	scavenged=0.0
	symbioses=0
	predation_enabled=true
	lethal_predation=true
	territory_enabled=true
	symbiosis_enabled=true
	environment_enabled=true

static func eats(predator: Dictionary, prey: Dictionary) -> bool:
	return predator.uuid!=prey.uuid and FoodWeb.allows(predator.spec,prey.spec) and StageDiet.allows(predator,prey)

static func dangerous(predator: Dictionary, prey: Dictionary) -> bool:
	return eats(predator,prey) and not filter_feeder(predator.spec) and not FoodWeb.producer(prey.spec) and not Behavior.ANCHORED.has(predator.spec.shape)

func add_waste(pos: Vector2, amount: float,kind: String="detritus",from_pool:bool=false) -> void:
	if not is_finite(amount) or amount<=0.0:
		return
	if not environment_enabled or not pos.is_finite():
		if from_pool:
			balance.material.add("externalOutput",amount)
		return
	if not from_pool:
		balance.material.add("externalInput",amount)
	balance.ledger.add("detritusAdded",amount)
	var retained:=0.0
	if _detritus.size()<MAX_DETRITUS:
		retained=minf(25.0,amount)
		Graph.append(graph_kernel,"detritus",_detritus,{"pos":Vector2(clampf(pos.x,12.0,1268.0),clampf(pos.y,35.0,690.0)),"amount":retained,"kind":kind})
	var overflow:=amount-retained
	if overflow>0.0:
		balance.ledger.add("detritusOverflow",overflow)
		balance.mineralize(self,overflow,pos.y)

func waste_total() -> float:
	var total := 0.0
	for item in _detritus:
		total += float(item.amount)
	return total

# A game-scale encounter bound, not a biological body-mass model.
# Orca pack/large encounters retain the established combat engine.
static func encounter_allowed(a:Dictionary,b:Dictionary) -> bool:
	if not eats(a,b):
		return false
	# Authored filter-feeders may graze producers or filter plankton-sized
	# creatures, but do not inherit the built-in large-encounter bypass.
	if not FoodWeb.DIET.has(a.spec.id) and filter_feeder(a.spec):
		return FoodWeb.producer(b.spec) or Balance.proxy_stock(b.spec) in ["zoo","krill"] or Balance.biomass(b)<=Balance.biomass(a)*0.25
	if a.spec.id=="orca" or filter_feeder(a.spec) or FoodWeb.producer(b.spec):
		return true
	return Balance.biomass(b)<=Balance.biomass(a)*4.0

var mixing_policy: String="strict"

func runtime_region_spec(spec:Dictionary) -> bool:
	if mixing_policy!="strict" and FoodWeb.DIET.has(str(spec.get("id",""))):
		return habitat.can_reside(spec) and (habitat.has_surface() or not spec.get("shape") in ["phyto","seaweed"])
	return FoodWeb.region_spec(biome_id,spec)

func runtime_region_pair(a:Dictionary,b:Dictionary) -> bool:
	return runtime_region_spec(a) and runtime_region_spec(b)

func sync_region(sim) -> void:
	mixing_policy=sim.habitat_policy
	biome_id=str(sim.bootstrap_config.get("config",{}).get("biomeId",""))
	if biome_id!=habitat.biome:
		habitat.configure(biome_id)

func eligible_encounter(a:Dictionary,b:Dictionary) -> bool:
	return runtime_region_pair(a.spec,b.spec) and habitat.can_reside(a.spec) and habitat.can_reside(b.spec) and encounter_allowed(a,b)

func closest_target(c: Dictionary, candidates: Array, radius: float) -> Dictionary:
	var best: Dictionary = {}
	var distance := radius*radius
	for other in candidates:
		if not eligible_encounter(c,other) or float(other.health)<=0.0:
			continue
		var d: float = c.pos.distance_squared_to(other.pos)
		if d<distance:
			distance = d
			best = other
	return best

# A live reservation is just a bounded tag on actual organic matter.
func meal_active(item:Dictionary) -> bool:
	var meal:Variant=item.get("sharedMeal")
	if not meal is Dictionary or item.get("kind")!="carcass":
		return false
	var expiry:Variant=meal.get("expiresAt")
	return (OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")=="1" and environment_enabled and balance.boundary_mode(self)=="open"
		and (expiry is float or expiry is int) and is_finite(float(expiry)) and float(expiry)>Time.get_unix_time_from_system()
		and float(expiry)<=Time.get_unix_time_from_system()+120.000001 and meal.get("phase") in ["donor","arrived"])

# V2 donor material remains reserved through a policy pause, habitat
# change or restart until its signed expiry. Policy gates new transfers,
# not already committed rights. Never let a local scavenger consume it.
func meal_reserved(item:Dictionary) -> bool:
	var tag:Variant=item.get("sharedMeal")
	if not tag is Dictionary or tag.get("version")!=2 or tag.get("phase")!="donor" or item.get("kind")!="carcass":
		return false
	var expiry:Variant=tag.get("expiresAt")
	return (expiry is int or expiry is float) and is_finite(float(expiry)) and float(expiry)>Time.get_unix_time_from_system()

func meal_access(c:Dictionary,item:Dictionary) -> bool:
	if meal_reserved(item):
		return false
	if not meal_active(item):
		return scavenger(c.spec)
	var meal:Dictionary=item.sharedMeal
	return meal.get("phase")=="arrived" and meal.get("actor")==c.uuid and c.spec.id=="orca" and c.stage=="adult" and float(c.health)>0.0 and not c.protected and not c.get("favorite",false) and str(c.get("companion_name","")).is_empty() and not c.get("environment_risk",false) and not c.get("air_risk",false)

func steering(c: Dictionary, live: Dictionary) -> Dictionary:
	if predation_enabled and not hunt_cooldown.has(c.uuid) and hunt_targets.has(c.uuid):
		var other: Dictionary = live.get(hunt_targets[c.uuid],{})
		if not other.is_empty() and float(other.health)>0.0 and eligible_encounter(c,other) and combat.can_target(c,other,live):
			var target: Vector2 = other.pos
			if pack_targets.has(c.uuid):
				target += Vector2(0.0,float(pack_targets[c.uuid].flank)*sin(clock*0.9))
			return {"pos":target,"action":"pursuit"}
	if guard_targets.has(c.uuid):
		var young: Dictionary = live.get(guard_targets[c.uuid],{})
		if not young.is_empty():
			return {"pos":young.pos,"action":"guard"}
	if environment_enabled and Balance.proxy_stock(c.spec).is_empty() and not StageDiet.milk_dependent(c) and (scavenger(c.spec) or c.spec.id=="orca") and runtime_region_spec(c.spec) and float(c.satiety)<85.0:
		var best: Dictionary = {}
		var distance := 115.0*115.0
		for item in _detritus:
			var d: float = c.pos.distance_squared_to(item.pos)
			if float(item.amount)>0.0 and d<distance and meal_access(c,item):
				best=item
				distance=d
		if not best.is_empty():
			return {"pos":best.pos,"action":"scavenge"}
	if territory_enabled:
		var goal:Dictionary=territory.goal(c)
		if not goal.is_empty():
			return goal
	return social.group_goal(c,live)

var balance_step_us:=0
var combat_step_us:=0
var social_step_us:=0
var territory_step_us:=0

func tick(sim, dt: float) -> void:
	if adaptation_experiment.size()>0 and (not AdaptationExperiment.enabled() or sim.life.mode!="natural" or not environment_enabled):
		adaptation_experiment.clear()
	balance_step_us=0
	combat_step_us=0
	social_step_us=0
	territory_step_us=0
	if sim.life.mode=="view":
		hunt_targets.clear()
		pack_targets.clear()
		guard_targets.clear()
		social.group_targets.clear()
		combat.clear_goals()
		return
	accumulator+=dt
	while accumulator>=STEP:
		accumulator-=STEP
		step(sim,STEP)
		if sim.lifecycle_fault:
			return

func step(sim, dt: float = STEP) -> void:
	if adaptation_experiment.size()>0 and (not AdaptationExperiment.enabled() or sim.life.mode!="natural" or not environment_enabled):
		adaptation_experiment.clear()
	sync_region(sim)
	region_events.begin()
	if sim.life.mode=="view":
		return
	clock+=dt
	combat.encounter_clock=clock
	var live: Dictionary = {}
	var positions: Array[Vector2] = []
	for c in sim.creatures:
		live[c.uuid]=c
		positions.append(c.pos)
	grid.rebuild(positions)
	for uid in hunt_cooldown.keys():
		if not live.has(uid) or float(hunt_cooldown[uid])<=clock:
			hunt_cooldown.erase(uid)
	hunt_targets.clear()
	pack_targets.clear()
	combat.clear_goals()
	var combat_started:=Time.get_ticks_usec()
	if predation_enabled and combat.intensity>0:
		plan_hunts(sim,live)
		combat.plan(live,self,sim)
		plan_guards(sim,live)
		combat.resolve(sim,live,self)
		resolve_hunts(sim,live)
		if sim.lifecycle_fault:
			return
	else:
		guard_targets.clear()
	if not resolve_shared_captures(sim,live):
		return
	combat_step_us+=Time.get_ticks_usec()-combat_started
	if territory_enabled:
		var territory_started:=Time.get_ticks_usec()
		territory.intensity=sim.life.competition
		territory.step(sim,live,social,dt)
		territory_step_us+=Time.get_ticks_usec()-territory_started
	if environment_enabled:
		for item in _detritus:
			# Hold only explicitly tagged donor carcasses for the finite
			# escrow window. Once expired they rejoin ordinary recycling.
			if item.has("sharedMeal"):
				if meal_reserved(item):
					continue
				if sim.life.mode!="natural" or not meal_active(item):
					Graph.erase(graph_kernel,"detritus",item,"sharedMeal")
				elif item.sharedMeal.get("phase")=="donor":
					continue
			var p: Vector2 = item.pos
			p.y = minf(690.0,p.y+dt*16.0)
			if habitat.active():
				p.x=clampf(p.x+sim.current.x*dt,12.0,1268.0)
			Graph.put(graph_kernel,"detritus",item,"pos",p)
		if sim.scale_lod_enabled:
			region_events.rebuild_detritus(_detritus)
		for c in live.values():
			if not Balance.proxy_stock(c.spec).is_empty() or StageDiet.milk_dependent(c) or (not scavenger(c.spec) and c.spec.id!="orca") or not runtime_region_spec(c.spec) or float(c.satiety)>=85.0:
				continue
			# Broad-phase candidates are sorted by original dense order.
			# Exact distance and amount checks remain on canonical rows.
			var candidates:Array=region_events.candidates(_detritus,c.pos) if sim.scale_lod_enabled else range(_detritus.size())
			for index in candidates:
				var item:Dictionary=_detritus[index]
				if sim.scale_lod_enabled:
					region_events.last_stats.scavengeChecks+=1
				if float(item.amount)>0.0 and c.pos.distance_to(item.pos)<32.0 and meal_access(c,item):
					if sim.scale_lod_enabled and not region_events.claim("scavenge",str(c.uuid)):
						sim.lifecycle_fault=true
						push_error("duplicate regional scavenging deadline")
						return
					var amount := minf(float(item.amount),dt*1.5)
					var remaining:float=float(item.amount)-amount
					Graph.put(graph_kernel,"detritus",item,"amount",remaining)
					if not is_equal_approx(float(item.amount),remaining):
						sim.lifecycle_fault=true
						push_error("scavenging resource debit rejected")
						return
					if sim.scale_lod_enabled:
						region_events.last_stats.scavengeCommits+=1
						region_events.last_stats.scavengedMass+=amount
					scavenged+=amount
					balance.ledger.add("detritusScavenged",amount)
					if sim.life.mode=="natural":
						balance.feed(c,amount,false,self)
					else:
						Vitals.adjust(c,Vitals.SATIETY,amount*4.0,sim.vitals_kernel)
						balance.queue_waste(c,amount*0.25,false,self)
						balance.material.add("externalOutput",amount*0.75)
					break
		Graph.replace(graph_kernel,"detritus",_detritus,_detritus.filter(func(d: Dictionary) -> bool: return float(d.amount)>0.0))
	social_accumulator+=dt
	if social_accumulator>=2.0:
		social_accumulator-=2.0
		var social_started:=Time.get_ticks_usec()
		update_social(sim,live)
		social.plan_groups(live,self,sim.life.mode=="natural")
		social.record_shared_schooling(sim,live,self)
		social_step_us+=Time.get_ticks_usec()-social_started
	water_accumulator+=dt
	if water_accumulator>=10.0:
		water_accumulator-=10.0
		if environment_enabled:
			habitat.step(sim,self,10.0)
			habitat.vent_step(sim,self,10.0)
			habitat.bed.step(sim,self,habitat,10.0)
			if sim.micro_runtime.enabled and sim.life.mode=="natural" and habitat.active():
				sim.micro_runtime.transport_receipt["bed"]=habitat.bed.advect_sediment(sim.current,10.0)
			if sim.scale_lod_enabled:
				# Snapshot due indices once. Each canonical resident is visited
				# at most once, in reference order, before water settlement.
				var due:Array[int]=region_events.due_excretion(sim.creatures,clock)
				if not region_events.prepare_excretion(sim.creatures,due):
					sim.lifecycle_fault=true
					push_error("invalid regional excretion deadline")
					return
				for start in range(0,due.size(),RegionEvents.SOFT_BATCH):
					for i in range(start,mini(start+RegionEvents.SOFT_BATCH,due.size())):
						var resident:Dictionary=sim.creatures[due[i]]
						var uid:String=resident.uuid
						if not region_events.claim("excretion",uid):
							sim.lifecycle_fault=true
							push_error("duplicate regional excretion deadline")
							return
						var receipt:float=balance.release_waste(resident,self)
						if (graph_kernel!=null and graph_kernel.has_method("graph_faulted") and graph_kernel.graph_faulted()) or not region_events.complete_excretion(uid,due[i],receipt):
							sim.lifecycle_fault=true
							push_error("regional excretion receipt mismatch")
							return
				if not region_events.deadline_complete():
					sim.lifecycle_fault=true
					push_error("regional excretion deadline incomplete")
					return
			else:
				for c in sim.creatures:
					balance.release_waste(c,self)
			update_water(sim)
			if sim.life.mode=="natural":
				var balance_started:=Time.get_ticks_usec()
				balance.step(sim,self)
				balance_step_us+=Time.get_ticks_usec()-balance_started
				parasite_step(sim)
	if sim.scale_lod_enabled and not region_events.finish():
		sim.lifecycle_fault=true
		push_error("regional ecology deadline did not finalize")

func plan_guards(sim, live: Dictionary) -> void:
	guard_targets.clear()
	if not predation_enabled:
		return
	for uid in hunt_targets:
		var young: Dictionary = live.get(hunt_targets[uid],{})
		var threat:Dictionary=live.get(uid,{})
		if young.is_empty() or young.stage!="juvenile" or float(young.health)<=0.0 or threat.is_empty() or float(threat.health)<=0.0 or not eligible_encounter(threat,young):
			continue
		for parent_id in young.parents:
			var parent: Dictionary = live.get(parent_id,{})
			if Social.care_allowed(parent,young,"guard") and parent.pos.distance_to(young.pos)<Social.care_radius(parent,"guard") and float(parent.energy)>30.0 and runtime_region_pair(parent.spec,young.spec):
				if guard_targets.has(parent_id):
					continue
				if sim.cognition.enabled() and sim.micro_runtime.enabled:
					if not sim.cognition.guard_ready(parent) or not sim.micro_runtime.frame_current(sim) or not sim.micro_runtime.can_detect(sim,parent,threat):
						continue
				guard_targets[parent_id]=young.uuid
				social.observe(parent,young,"family",clock)
				# Nearby caregiving lowers juvenile stress without granting invulnerability.
				Vitals.adjust(young,Vitals.STRESS,-float(Social.organization(parent.spec).get("careStressRelief",0.4)),sim.vitals_kernel)

# Recheck the canonical guard target immediately before movement. A stale
# or unsafe guard assignment cannot override current respiratory/escape needs.
func active_guard(sim,parent:Dictionary,live:Dictionary) -> Dictionary:
	if not sim.cognition.enabled() or not sim.micro_runtime.enabled or not predation_enabled or sim.habitat_refuges.has(parent.uuid) or not sim.cognition.guard_ready(parent):
		return {}
	var young:Dictionary=live.get(guard_targets.get(parent.uuid,""),{})
	if young.is_empty() or not Social.care_allowed(parent,young,"guard") or not runtime_region_pair(parent.spec,young.spec) or parent.pos.distance_to(young.pos)>=Social.care_radius(parent,"guard"):
		return {}
	for attacker_id in hunt_targets:
		if hunt_targets[attacker_id]!=young.uuid:
			continue
		var threat:Dictionary=live.get(attacker_id,{})
		if not threat.is_empty() and float(threat.health)>0.0 and not combat.recovering(threat,clock) and eligible_encounter(threat,young):
			return {"pos":young.pos,"action":"guard"}
	return {}

func hunt_threshold(sim) -> float:
	return minf(95.0,sim.life.hunger_threshold()+(10.0 if combat.intensity==3 else 0.0))

func plan_hunts(sim, live: Dictionary) -> void:
	var Rendezvous=preload("res://core/shared_rendezvous.gd")
	var orcas: Array[Dictionary] = []
	for c in sim.creatures:
		var intended:String=Rendezvous.target(c,"pursuit",clock,live,sim.life.mode=="natural" and predation_enabled and environment_enabled)
		if (sim.life.mode=="natural" and not Balance.proxy_stock(c.spec).is_empty()) or diet_for(c.spec).is_empty() or float(c.satiety)>=hunt_threshold(sim) or float(c.energy)<20.0 or hunt_cooldown.has(c.uuid) or c.action in ["escape","surface","retreat","challenge","combat_retreat","combat_rest","defend","intervene"] or combat.recovering(c,clock) or (not str(c.partner_uuid).is_empty() and float(c.satiety)>=55.0) or not StageDiet.can_hunt(c) or not Behavior.visible(c.pos,100.0):
			continue
		var prey: Dictionary={}
		var best:=32400.0
		var diet: Array=diet_for(c.spec)
		for j in grid.nearby(c.pos,180.0):
			var other: Dictionary=sim.creatures[j]
			if not diet.has(other.spec.id) or float(other.health)<=0.0 or not combat.can_target(c,other,live) or not eligible_encounter(c,other):
				continue
			var confidence:float=sim.micro_runtime.visual_confidence(sim,c,other)
			if confidence<0.0:
				continue
			var d: float=c.pos.distance_squared_to(other.pos)
			if sim.micro_runtime.enabled and sim.cognition.enabled():
				d=sim.cognition.hunt_cost(c,other,d,sim.cognition.clock_for(sim))*sim.cognition.confidence_cost(confidence)
			# Preference applies only after ordinary diet, habitat,
			# contact perception and native combat admission passed.
			if other.uuid==intended:
				d*=Rendezvous.prefer(c,"pursuit",other.uuid)
			if d<best:
				best=d
				prey=other
		if not prey.is_empty():
			hunt_targets[c.uuid]=prey.uuid
		if FoodWeb.cooperative(c.spec):
			orcas.append(c)
	# Nearby orcas converge on one prey with alternating flank goals.
	var assigned: Dictionary = {}
	for leader in orcas:
		if assigned.has(leader.uuid) or not hunt_targets.has(leader.uuid):
			continue
		var target: Dictionary = live[hunt_targets[leader.uuid]]
		if sim.cognition.supports_team(sim,leader) and not sim.cognition.hunt_ready(leader):
			continue
		var team: Array[Dictionary] = [leader]
		for ally in orcas:
			if ally.uuid==leader.uuid or assigned.has(ally.uuid) or ally.spec.id!=leader.spec.id or not diet_for(ally.spec).has(target.spec.id):
				continue
			if ally.pos.distance_to(leader.pos)<210.0 and ally.pos.distance_to(target.pos)<220.0 and eligible_encounter(ally,target) and sim.micro_runtime.can_detect(sim,ally,target):
				if sim.cognition.supports_team(sim,leader):
					if not sim.cognition.Profiles.compatible_population_team(leader,ally):
						continue
					if not combat.can_target(ally,target,live) or not sim.micro_runtime.can_detect(sim,ally,leader):
						continue
					var now:float=sim.cognition.clock_for(sim)
					var invitation_cost:float=sim.cognition.hunt_cost(ally,target,ally.pos.distance_squared_to(target.pos),now)
					var own_target:Dictionary=live.get(hunt_targets.get(ally.uuid,""),{})
					var own_cost:float=INF
					if not own_target.is_empty():
						own_cost=sim.cognition.hunt_cost(ally,own_target,ally.pos.distance_squared_to(own_target.pos),now)
					if not sim.cognition.accepts_invitation(ally,social.relationship(leader,ally),invitation_cost,own_cost):
						continue
				team.append(ally)
		if team.size()<2:
			continue
		if sim.cognition.supports_team(sim,leader) and team.size()>2:
			var allies:Array=team.slice(1)
			allies.sort_custom(func(a:Dictionary,b:Dictionary)->bool:
				var ea:Dictionary=social.relationship(leader,a)
				var eb:Dictionary=social.relationship(leader,b)
				var sa:float=sim.cognition.partner_score(ea,float(a.energy))
				var sb:float=sim.cognition.partner_score(eb,float(b.energy))
				return sa>sb or (sa==sb and str(a.uuid)<str(b.uuid)))
			team.resize(1)
			for ally in allies.slice(0,3):
				team.append(ally)
		var advanced:bool=sim.cognition.supports_team(sim,leader)
		var roles:Dictionary={}
		if advanced:
			roles=sim.cognition.learned_roles(team,target,clock,sim.cognition.clock_for(sim))
			if roles.size()!=team.size():
				continue
		for i in range(team.size()):
			var member: Dictionary = team[i]
			assigned[member.uuid]=true
			hunt_targets[member.uuid]=target.uuid
			pack_targets[member.uuid]={"leader":leader.uuid,"flank":0.0 if i==0 else (22.0 if i%2==1 else -22.0)}
			if advanced:
				pack_targets[member.uuid]["role"]=roles[str(member.uuid)]
			elif i>0:
				social.observe(leader,member,"cooperate",clock)

# Deterministic scarcity modifier, not an extinction immunity rule.
static func scarcity_factor(count:int) -> float:
	return clampf(float(count)/5.0,0.2,1.0)
# A smaller prey at a compatible physical refuge has reduced exposure;
# large predators do not receive an equivalent shelter bonus.
func refuge_factor(predator:Dictionary,prey:Dictionary) -> float:
	if Balance.biomass(prey)>=Balance.biomass(predator)*0.5:
		return 1.0
	for site in territory.sites:
		if str(site.kind) in ["cave","weed","anemone"] and territory.matches(prey,site) and prey.pos.distance_to(site.pos)<=float(site.radius):
			return 0.5
	# Juveniles using established shelter-associated shapes benefit from
	# actual living cover without claiming a universal reef nursery effect.
	if prey.stage=="juvenile" and territory.PREFERRED.has(prey.spec.shape):
		return 1.0-0.35*maxf(territory.biogenic_cover(prey.pos),habitat.bed.cover(prey.pos))
	return 1.0
# Schooling confusion/dilution proxy: nearby similar-size conspecifics
# reduce individual capture damage, not a universal immunity or a true rate.
static func school_defense_factor(predator:Dictionary,prey:Dictionary,live:Dictionary) -> float:
	if not bool(prey.spec.school) or filter_feeder(predator.spec) or Balance.biomass(prey)>=Balance.biomass(predator)*0.5:
		return 1.0
	var companions:=0
	for other in live.values():
		if other.uuid==prey.uuid or other.spec.id!=prey.spec.id or float(other.health)<=0.0 or other.pos.distance_to(prey.pos)>65.0:
			continue
		var ratio:=Balance.biomass(other)/maxf(0.001,Balance.biomass(prey))
		if ratio>=0.5 and ratio<=2.0:
			companions+=1
	return maxf(0.65,1.0-float(companions)*0.07)

# Only a committed signed target frame can install sharedCapture. The
# remote participant is never added to the native local entity table.
# The remote strike has already paid its own owner-local energy. Only
# actual locally planned, reachable orcas can join its single resolution.
func shared_hunt_members(sim,prey:Dictionary,live:Dictionary,authorized:Array=[]) -> Array[Dictionary]:
	var members:Array[Dictionary]=[]
	for uid in hunt_targets:
		if not authorized.is_empty() and not authorized.has(uid):
			continue
		if hunt_targets[uid]!=prey.uuid or not live.has(uid) or hunt_cooldown.has(uid):
			continue
		var c:Dictionary=live[uid]
		if c.spec.id!="orca" or c.stage!="adult" or c.protected or c.get("favorite",false) or not str(c.get("companion_name","")).is_empty() or c.get("brooding",false) or not str(c.get("partner_uuid","")).is_empty() or c.get("environment_risk",false) or c.get("air_risk",false) or float(c.health)<75.0 or float(c.energy)<50.0 or float(c.satiety)>=hunt_threshold(sim) or combat.recovering(c,clock) or float(c.get("combat_strike_until",0.0))>clock or not StageDiet.can_hunt(c):
			continue
		if c.action not in ["cruise","idle","pursuit"] or not eligible_encounter(c,prey) or not eats(c,prey):
			continue
		var reach:float=22.0+minf(35.0,float(c.spec.scale)*12.0)
		if c.pos.distance_to(prey.pos)>reach or not sim.micro_runtime.allow_contact(c,prey,reach):
			continue
		if sim.cognition.supports_team(sim,c) and not sim.cognition.hunt_ready(c):
			continue
		members.append(c)
	members.sort_custom(func(a:Dictionary,b:Dictionary)->bool:
		var x:float=combat.power(a)
		var y:float=combat.power(b)
		return x>y or (x==y and str(a.uuid)<str(b.uuid)))
	if members.size()>3:
		members.resize(3)
	return members

func shared_capture_pending(sim,c:Dictionary) -> bool:
	var hint:Variant=c.get("sharedCapture")
	if not hint is Dictionary or hint.get("version")!=1:
		return false
	var expiry:Variant=hint.get("expiresAt")
	return OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")=="1" and sim.life.mode=="natural" and sim.life.natural_death and predation_enabled and lethal_predation and environment_enabled and combat.intensity>0 and balance.boundary_mode(self)=="open" and c.spec.id==hint.get("species") and c.spec.shape=="seal" and (expiry is int or expiry is float) and is_finite(float(expiry)) and float(expiry)>Time.get_unix_time_from_system() and float(expiry)<=Time.get_unix_time_from_system()+20.000001 and hint.has("recipientScope") and hint.has("donorScope") and hint.has("donor") and hint.has("mealExpiresAt")

func cancel_shared_aggregate(sim,c:Dictionary,hint:Variant) -> void:
	if not hint is Dictionary or not hint.has("aggregate"):
		return
	sim.life.emit(sim,"creature.eco.shared_cancelled",c,"",{
		"sharedRequest":hint.request,"sharedActor":hint.actor,"sharedTarget":c.uuid,
		"sharedAggregate":hint.aggregate,"sharedRemoteParticipants":hint.remoteParticipants.duplicate(true),
		"sharedOutcome":"not_executed","sharedCancelReason":"native_admission_rejected"})

func resolve_shared_captures(sim,live:Dictionary) -> bool:
	var dead:Array[String]=[]
	for c in sim.creatures:
		if not c.has("sharedCapture"):
			continue
		var cooperative:bool=shared_capture_pending(sim,c)
		var hint:Variant=c.get("sharedCapture")
		c.erase("sharedCapture")
		if not hint is Dictionary or hint.get("version")!=1:
			cancel_shared_aggregate(sim,c,hint)
			continue
		var expires:Variant=hint.get("expiresAt")
		var power:Variant=hint.get("power")
		var request:Variant=hint.get("request")
		var side:Variant=hint.get("side")
		var source:Variant=hint.get("source")
		var remote:Variant=hint.get("actor")
		var contact_y:Variant=hint.get("contactY")
		if OS.get_environment("NEONOCEAN_SHARED_V2_FRAME")!="1" or not predation_enabled or not lethal_predation or combat.intensity<=0 or not environment_enabled or sim.life.mode!="natural" or not sim.life.natural_death or balance.boundary_mode(self)!="open":
			cancel_shared_aggregate(sim,c,hint)
			continue
		if not (expires is int or expires is float) or not is_finite(float(expires)) or float(expires)<=Time.get_unix_time_from_system() or float(expires)>Time.get_unix_time_from_system()+20.000001 or not (power is int or power is float) or not is_finite(float(power)) or float(power)<8.0 or float(power)>16.0 or not (contact_y is int or contact_y is float) or not is_finite(float(contact_y)):
			cancel_shared_aggregate(sim,c,hint)
			continue
		if not preload("res://core/shared_rendezvous.gd").valid_request(request) or not preload("res://core/shared_rendezvous.gd").valid_request(source) or not remote is String or remote.length()!=36 or remote==c.uuid or not side in ["left","right"]:
			cancel_shared_aggregate(sim,c,hint)
			continue
		if c.spec.id!=hint.get("species") or c.spec.shape!="seal" or not FoodWeb.DIET.get("orca",[]).has(c.spec.id) or not FoodWeb.region_allows(biome_id,"orca") or not FoodWeb.region_allows(biome_id,c.spec.id) or c.stage!="adult" or c.protected or c.get("favorite",false) or not str(c.get("companion_name","")).is_empty() or c.get("brooding",false) or not str(c.get("partner_uuid","")).is_empty() or c.get("environment_risk",false) or c.get("air_risk",false) or not Balance.proxy_stock(c.spec).is_empty() or not c.pos.is_finite() or float(c.health)<=0.0 or combat.recovering(c,clock):
			cancel_shared_aggregate(sim,c,hint)
			continue
		if (side=="left" and c.pos.x>65.0) or (side=="right" and c.pos.x<1215.0) or absf(c.pos.y-float(contact_y))>65.0:
			cancel_shared_aggregate(sim,c,hint)
			continue
		# Local native death graph is mandatory; do not emulate it in Python.
		if not balance.native_lifecycle_available(sim,"death_graph_commit"):
			cancel_shared_aggregate(sim,c,hint)
			continue
		var count:int=0
		for other in live.values():
			if other.spec.id==c.spec.id:
				count+=1
		var members:Array[Dictionary]=[]
		var certified:Variant=hint.get("cooperative")
		var authorized:Array=[]
		var aggregate:Variant=hint.get("aggregate")
		var remote_rows:Array=[{"subject":remote,"power":float(power)}]
		if aggregate!=null:
			if OS.get_environment("NEONOCEAN_SHARED_COOPERATIVE_ACTIONS")!="1" or not hint.get("remoteParticipants") is Array:
				cancel_shared_aggregate(sim,c,hint)
				continue
			remote_rows=[]
			var reachable:bool=true
			for participant in hint.remoteParticipants:
				if not participant is Dictionary or participant.get("side")!=side or absf(c.pos.y-float(participant.get("contactY",99999.0)))>65.0:
					reachable=false
					break
				remote_rows.append({"subject":participant.subject,"power":float(participant.power)})
			if not reachable or remote_rows.is_empty() or remote_rows.size()>15:
				cancel_shared_aggregate(sim,c,hint)
				continue
		if certified!=null:
			if not certified is Dictionary or not certified.get("localMembers") is Array:
				cancel_shared_aggregate(sim,c,hint)
				continue
			authorized=certified.localMembers
			if (authorized.is_empty() and aggregate==null) or authorized.size()>3 or not preload("res://core/shared_rendezvous.gd").valid_request(certified.get("certificate")) or not preload("res://core/shared_rendezvous.gd").valid_request(certified.get("planDigest")):
				cancel_shared_aggregate(sim,c,hint)
				continue
		if cooperative and sim.graph_kernel!=null and sim.graph_kernel.has_method("scale_atomic_predation") and sim.graph_kernel.graph_active():
			if aggregate==null or not authorized.is_empty():
				members=shared_hunt_members(sim,c,live,authorized)
		# A certified pursuit may not degrade into an uncertified solo strike.
		# All named local hunters must actually be in reach and ready now.
		if certified!=null and members.size()!=authorized.size():
			cancel_shared_aggregate(sim,c,hint)
			continue
		var guards:Array[Dictionary]=combat.shared_guard_members(c,live,self,sim)
		var remote_guards:Array=[]
		var counter_target:String=""
		if hint.has("defenseParticipants"):
			# A certified defensive roster must not be silently replaced by
			# arbitrary local guards or an unpaid remote participant.
			guards=[]
			var valid_guards:bool=true
			var intercept:bool=false
			for defender in hint.defenseParticipants:
				if defender.get("side")!=side or absf(c.pos.y-float(defender.get("contactY",99999.0)))>65.0:
					valid_guards=false
					break
				remote_guards.append({"subject":defender.subject,"power":float(defender.power)})
				intercept=intercept or defender.role=="intercept"
			if not valid_guards or remote_guards.is_empty():
				cancel_shared_aggregate(sim,c,hint)
				continue
			if intercept:
				for member in members:
					if member.uuid==hint.defenseThreat:
						counter_target=str(member.uuid)
		# One atomic native vitality transaction, not a series of fallback writes.
		if sim.graph_kernel==null or not sim.graph_kernel.has_method("shared_capture_strike") or sim.vitals_kernel!=sim.graph_kernel:
			cancel_shared_aggregate(sim,c,hint)
			continue
		var hunter_rows:Array=[]
		var guard_rows:Array=[]
		for member in members:
			hunter_rows.append({"subject":member.uuid,"power":combat.power(member),"energy":float(member.energy)})
		for guard in guards:
			guard_rows.append({"subject":guard.uuid,"power":clampf(combat.power(guard)*0.18,0.08,0.30),"energy":float(guard.energy)})
		var strike:Dictionary=sim.graph_kernel.shared_capture_strike(str(c.uuid),float(c.health),float(c.stress),
			remote_rows,hunter_rows,guard_rows,scarcity_factor(count),remote_guards,counter_target)
		if strike.is_empty():
			cancel_shared_aggregate(sim,c,hint)
			continue
		# Mirror committed native values. Health history is a read projection.
		c.health=float(strike.after)
		c.stress=float(strike.stress)
		var damage:float=float(strike.before)-float(strike.after)
		var history:Dictionary=Health.ledger(c)
		history.damage.predation=minf(Health.MAX_TOTAL,float(history.damage.get("predation",0.0))+damage)
		history.burden.predation=minf(100.0,float(history.burden.get("predation",0.0))+damage)
		history.last="predation"
		var evidence:Dictionary={"sharedRequest":request,"sharedActor":remote,"sharedTarget":c.uuid,"sharedOutcome":"killed" if float(c.health)<=0.0 else "injured"}
		evidence["sharedStrike"]={"version":1,"before":strike.before,"after":strike.after,"unguarded":strike.unguarded,
			"applied":strike.applied,"contributions":strike.contributions,"defenses":strike.defenses}
		if aggregate!=null:
			evidence["sharedAggregate"]=aggregate
			evidence["sharedRemoteParticipants"]=hint.remoteParticipants.duplicate(true)
		if certified!=null:
			evidence["sharedCertifiedCapture"]=certified.duplicate(true)
			if hint.has("remoteParticipant"):
				evidence["sharedRemoteParticipant"]=hint.remoteParticipant.duplicate(true)
		if not members.is_empty():
			var participants:Array[String]=[]
			for member in members:
				member.energy=float(strike.energy[member.uuid])
				hunt_cooldown[member.uuid]=clock+combat.attack_interval()
				member.combat_strike_until=clock+combat.attack_interval()
				participants.append(str(member.uuid))
			evidence["sharedCooperation"]={"members":participants,"teamSize":participants.size()+remote_rows.size(),"unguardedDamage":strike.unguarded}
			cooperative_captures+=1
		if not guards.is_empty() or not remote_guards.is_empty():
			var paid:Array[String]=combat.publish_shared_guards(guards,strike.energy,clock)
			for defender in remote_guards:
				paid.append(str(defender.subject))
			evidence["sharedDefense"]={"members":paid,"unguardedDamage":strike.unguarded,"appliedDamage":strike.applied}
		if not remote_guards.is_empty():
			evidence["sharedDefenseParticipants"]=hint.defenseParticipants.duplicate(true)
			evidence["sharedDefenseThreat"]=hint.defenseThreat
		if strike.has("counter"):
			var counter:Dictionary=strike.counter
			var attacker:Dictionary=live[counter.subject]
			attacker.health=float(counter.after)
			var counter_damage:float=float(counter.before)-float(counter.after)
			var attacker_history:Dictionary=Health.ledger(attacker)
			attacker_history.damage.combat=minf(Health.MAX_TOTAL,float(attacker_history.damage.get("combat",0.0))+counter_damage)
			attacker_history.burden.combat=minf(100.0,float(attacker_history.burden.get("combat",0.0))+counter_damage)
			attacker_history.last="combat"
			combat.retreat(attacker,c,clock)
			hunt_targets.erase(attacker.uuid)
			pack_targets.erase(attacker.uuid)
			evidence["sharedCounter"]=counter.duplicate(true)
		if float(c.health)<=0.0:
			# The native death creates the only transferable material. Bind
			# its retained carcass to the original predator and owner scopes.
			if aggregate!=null:
				var meals:Array=[]
				for participant in hint.remoteParticipants:
					meals.append({"version":2,"request":participant.actionId,"planRequest":request,"shareId":participant.shareId,
						"actionDigest":participant.actionDigest,"actor":participant.subject,"victim":c.uuid,
						"recipient":participant.owner,"recipientScope":participant.scope,"donor":hint.donor,
						"donorScope":hint.donorScope,"expiresAt":hint.mealExpiresAt,"phase":"donor"})
				evidence["sharedMeals"]=meals
			elif hint.has("recipientScope") and hint.has("donorScope") and hint.has("donor") and hint.has("mealExpiresAt"):
				evidence["sharedMeal"]={"version":1,"request":request,"actor":remote,"victim":c.uuid,"recipient":source,"recipientScope":hint.recipientScope,"donor":hint.donor,"donorScope":hint.donorScope,"expiresAt":hint.mealExpiresAt,"phase":"donor"}
			var local_mass:float=Balance.structural_mass(c)*0.65*float(members.size())/float(members.size()+1)
			if evidence.has("sharedRemoteParticipant") or aggregate!=null:
				if int(strike.localNutritionUnits)<0:
					sim.lifecycle_fault=true
					return false
				local_mass=float(strike.localNutritionUnits)/1000000.0
				evidence["sharedLocalUnits"]=int(strike.localNutritionUnits)
			if not sim.life.record_death(sim,c,"predation",local_mass,members,evidence):
				sim.lifecycle_fault=true
				return false
			dead.append(c.uuid)
			live.erase(c.uuid)
		else:
			c.combat_recover_until=clock+10.0
			c.combat_retreat_pos=Vector2(minf(1260.0,c.pos.x+220.0) if side=="left" else maxf(20.0,c.pos.x-220.0),c.pos.y)
			sim.life.emit(sim,"creature.eco.shared_injury",c,"Ouch!",evidence)
		captures+=1
	if not dead.is_empty():
		for uid in dead:
			sim.cognition.forget_resident(uid)
			sim.micro_runtime.objects.release(uid,sim.decision_tick)
		sim.creatures=sim.creatures.filter(func(c:Dictionary)->bool:return not dead.has(c.uuid))
	return not sim.lifecycle_fault

func resolve_hunts(sim, live: Dictionary) -> void:
	var dead: Array[String] = []
	var abundance:Dictionary={}
	for individual in live.values():
		abundance[individual.spec.id]=int(abundance.get(individual.spec.id,0))+1
	for uid in hunt_targets.keys():
		if not live.has(uid) or not hunt_targets.has(uid) or hunt_cooldown.has(uid):
			continue
		var predator: Dictionary = live[uid]
		var prey: Dictionary = live.get(hunt_targets[uid],{})
		# Reserve this one signed encounter for the target-owned shared
		# resolver; the local orca cannot independently strike it first.
		if not prey.is_empty() and predator.spec.id=="orca" and shared_capture_pending(sim,prey):
			continue
		if prey.is_empty() or float(prey.health)<=0.0 or float(predator.health)<=0.0 or not eats(predator,prey) or combat.recovering(predator,clock) or not combat.can_target(predator,prey,live) or not eligible_encounter(predator,prey):
			continue
		if pack_targets.get(uid,{}).has("role") and sim.cognition.supports_team(sim,predator) and not sim.cognition.hunt_ready(predator):
			continue
		var reach := 22.0+minf(35.0,float(predator.spec.scale)*12.0)
		if predator.pos.distance_to(prey.pos)>reach or not sim.micro_runtime.allow_contact(predator,prey,reach):
			continue
		# At most one capture per prey per ecology step, including cooperative hunts.
		var grazing:bool=FoodWeb.edge_kind(predator.spec,prey.spec)=="grazing"
		var lethal: bool = sim.life.mode=="natural" and lethal_predation and sim.life.natural_death and not prey.protected and not grazing
		var harvest_stock:String=Balance.proxy_stock(prey.spec)
		if not harvest_stock.is_empty() and sim.life.mode=="natural" and float(balance.stocks.get(harvest_stock,0.0))<=0.001:
			continue
		var damage := 4.0 if grazing else (45.0 if filter_feeder(predator.spec) else 26.0+float(predator.genome.boldness)*12.0)
		var members: Array[Dictionary] = [predator]
		if pack_targets.has(uid):
			for ally_id in pack_targets:
				if ally_id!=uid and live.has(ally_id) and float(live[ally_id].health)>0.0 and pack_targets[ally_id].leader==pack_targets[uid].leader and live[ally_id].spec.id==predator.spec.id and eats(live[ally_id],prey) and not hunt_cooldown.has(ally_id) and not combat.recovering(live[ally_id],clock) and hunt_targets.get(ally_id)==prey.uuid and eligible_encounter(live[ally_id],prey) and live[ally_id].pos.distance_to(prey.pos)<reach+30.0 and sim.micro_runtime.allow_contact(live[ally_id],prey,reach+30.0):
					if pack_targets[ally_id].has("role") and sim.cognition.supports_team(sim,predator) and not sim.cognition.hunt_ready(live[ally_id]):
						continue
					members.append(live[ally_id])
		if combat.is_large_encounter(predator,prey):
			if combat.requires_pack(predator,prey) and members.size()<2:
				continue
			damage=combat.attack_damage(predator,prey,members.size())
		if members.size()>1:
			damage*=1.4
			cooperative_captures+=1
		if sim.life.mode=="natural" and lethal and harvest_stock.is_empty():
			damage*=scarcity_factor(int(abundance.get(prey.spec.id,1)))*refuge_factor(predator,prey)*school_defense_factor(predator,prey,live)
		var floor_health := 0.0 if lethal else minf(45.0,float(prey.health))
		Health.injury(prey,"predation",damage,floor_health,sim.vitals_kernel)
		Vitals.adjust(prey,Vitals.STRESS,15.0,sim.vitals_kernel)
		var captured_mass:=0.0
		var atomic_capture:bool=lethal and float(prey.health)<=0.0 and sim.graph_kernel!=null and sim.graph_kernel.has_method("scale_atomic_predation") and sim.graph_kernel.graph_active()
		if atomic_capture:
			# Preserve legacy arithmetic order for the shadow body receipt.
			for member in members:
				captured_mass+=Balance.structural_mass(prey)*0.65/float(members.size())
			if not sim.life.record_death(sim,prey,"predation",captured_mass,members):
				break
		for member in members:
			hunt_cooldown[member.uuid]=clock+(combat.attack_interval() if combat.is_large_encounter(predator,prey) else 5.0)
			if sim.life.mode!="natural":
				Vitals.adjust(member,Vitals.SATIETY,9.0,sim.vitals_kernel)
				balance.queue_waste(member,0.2,true,self)
			elif lethal and float(prey.health)<=0.0:
				if not atomic_capture:
					captured_mass+=balance.capture(member,prey,1.0/float(members.size()),self)
			elif grazing and FoodWeb.producer(prey.spec):
				# Harvest background producer stock, not free biomass or a killed plant.
				balance.feed(member,balance.take(harvest_stock,minf(0.6,Balance.biomass(prey)*0.1)/float(members.size()),false),false,self)
			Vitals.adjust(member,Vitals.ENERGY,-4.0,sim.vitals_kernel)
			social.observe(member,prey,"predator",clock)
		captures+=1
		if combat.is_large_encounter(predator,prey):
			combat.record_strike(sim,predator,prey,members.size(),clock)

		sim.life.emit(sim,"creature.eco.injury",prey,"Ouch!")
		if lethal and float(prey.health)<=0.0:
			if atomic_capture or sim.life.record_death(sim,prey,"predation",captured_mass):
				dead.append(prey.uuid)
				abundance[prey.spec.id]=maxi(0,int(abundance.get(prey.spec.id,1))-1)
				live.erase(prey.uuid)
			else:
				break
		# Experience is emitted only after the existing capture/health path
		# has completed. It never initiates resource or relationship writes.
		if not sim.lifecycle_fault:
			var extra:Dictionary={"target":prey.uuid,"cooperative":members.size()>1,"predatorSpecies":predator.spec.id,"preySpecies":prey.spec.id,"edgeKind":FoodWeb.edge_kind(predator.spec,prey.spec)}
			# Correlate only a completed local encounter, not a target
			# selection or an externally requested damage amount.
			var Rendezvous=preload("res://core/shared_rendezvous.gd")
			var participants:Dictionary={str(prey.uuid):prey}
			var shared_enabled:bool=sim.life.mode=="natural" and predation_enabled and environment_enabled
			var killed:bool=lethal and float(prey.health)<=0.0
			var terminal:bool=not lethal or killed
			var encounter:Dictionary=Rendezvous.complete(predator,"pursuit",str(prey.uuid),clock,participants,shared_enabled,terminal)
			if not encounter.is_empty():
				encounter["sharedOutcome"]="killed" if killed else "injured"
				extra.merge(encounter)
			# Each actual contributing pack member may own a different signed
			# arrival. Attribute its participation without applying another
			# injury or food credit, or increasing the capture counter.
			for member in members:
				if member.uuid==predator.uuid:
					continue
				var evidence:Dictionary=Rendezvous.complete(member,"pursuit",str(prey.uuid),clock,participants,shared_enabled,terminal)
				if not evidence.is_empty():
					evidence.merge({"target":prey.uuid,"sharedOutcome":"killed" if killed else "injured"})
					sim.life.emit(sim,"creature.eco.shared_capture",member,"Team!",evidence)
			var accepted_roles:Dictionary={}
			if sim.cognition.supports_team(sim,predator) and members.size()>1:
				extra["cognitionRoles"]=sim.cognition.committed_roles(members,pack_targets,str(prey.uuid),sim.cognition.clock_for(sim),accepted_roles)
			sim.life.emit(sim,"creature.eco.capture",predator,"Team!" if members.size()>1 else "Chomp!",extra)
			if float(prey.health)>0.0:
				sim.cognition.record(prey,"danger",prey.pos,sim.cognition.clock_for(sim),sim.decision_tick)
			# Only completed food-crediting captures with at least two actual
			# matching role receipts can reinforce a cooperative technique.
			# Practice all participants before any local social observation.
			var techniques:Dictionary={}
			var food_credited:bool=sim.life.mode!="natural" or (lethal and float(prey.health)<=0.0) or (grazing and FoodWeb.producer(prey.spec))
			if food_credited and accepted_roles.size()>=2:
				for member in members:
					if accepted_roles.has(member.uuid):
						var technique:String=sim.cognition.practice_technique(member,prey,str(accepted_roles[member.uuid]),sim.cognition.clock_for(sim),sim.decision_tick)
						if not technique.is_empty():
							techniques[member.uuid]=technique
			for member in members:
				if food_credited:
					if sim.cognition.record(member,"food",member.pos,sim.cognition.clock_for(sim),sim.decision_tick):
						sim.cognition.observe_committed(sim,member,live,str(techniques.get(member.uuid,"")))
				if members.size()>1:
					sim.cognition.record(member,"team",member.pos,sim.cognition.clock_for(sim),sim.decision_tick)
					if sim.cognition.supports_team(sim,predator) and member.uuid!=predator.uuid:
						social.observe_committed_cooperation(predator,member,clock)
		# Others cannot attack this same target until next step.
		for other_id in hunt_targets.keys():
			if hunt_targets[other_id]==prey.uuid:
				hunt_targets.erase(other_id)
	if not dead.is_empty():
		# Consume capture role evidence before removing target references.
		for uid in dead:
			sim.cognition.forget_resident(uid)
			sim.micro_runtime.objects.release(str(uid),sim.decision_tick)
		sim.creatures=sim.creatures.filter(func(c: Dictionary) -> bool: return not dead.has(c.uuid))

func update_social(sim, live: Dictionary) -> void:
	# Rebuild a current grid: predation may have removed entities.
	var positions: Array[Vector2] = []
	var mutual_served:Dictionary={}
	var cleaning_served:Dictionary={}
	var competed:Dictionary={}
	for c in sim.creatures:
		positions.append(c.pos)
	grid.rebuild(positions)
	var n:int=sim.creatures.size()
	for index in range(n):
		var i:int=(index+int(clock*0.5))%n
		var a: Dictionary = sim.creatures[i]
		for j in grid.nearby(a.pos,110.0):
			if j<=i:
				continue
			var b: Dictionary = sim.creatures[j]
			var d: float = a.pos.distance_to(b.pos)
			if d>110.0:
				continue
			if a.parents.has(b.uuid) or b.parents.has(a.uuid) or not sim.life.unrelated(a,b):
				social.observe(a,b,"family",clock)
			elif a.partner_uuid==b.uuid:
				social.observe(a,b,"partner",clock)
			elif a.spec.id==b.spec.id and bool(a.spec.school):
				var weight:float=1.0
				if environment_enabled and AdaptationExperiment.social_enabled() and a.spec.id in AdaptationExperiment.PILOT_IDS:
					var canonical:bool=sim.bundled_region_specs.get(a.spec.id,{})==a.spec and a.spec==b.spec
					weight=minf(adaptation_experiment.schooling_weight(a,canonical,mixing_policy,sim.life.mode),adaptation_experiment.schooling_weight(b,canonical,mixing_policy,sim.life.mode))
				social.observe(a,b,"school",clock,"",false,weight)
			if not runtime_region_pair(a.spec,b.spec):
				continue
			var relation:=FoodWeb.interaction_specs(a.spec,b.spec)
			var clown:bool=relation=="mutualism" and (sim.life.mode!="natural" or d<65.0)
			var cleaner:bool=relation=="cleaning" and d<65.0
			if sim.life.mode=="natural" and cleaner:
				var cleaner_individual:Dictionary=a if a.spec.id=="shrimp" else b
				var host_individual:Dictionary=b if a.spec.id=="shrimp" else a
				cleaner=cleaner_individual.spec.id=="shrimp" and cleaner_individual.stage!="juvenile" and float(cleaner_individual.satiety)<85.0 and float(cleaner_individual.energy)>=20.0 and balance.disease_enabled and environment_enabled and float(host_individual.get("parasite_load",0.0))+float(host_individual.get("parasite_juvenile",0.0))>0.001 and not host_individual.action in ["escape","defend","combat_retreat"]
			if relation=="competition" and territory_enabled and sim.life.competition>0 and d<65.0 and float(a.satiety)<60.0 and float(b.satiety)<60.0 and not competed.has(a.uuid) and not competed.has(b.uuid) and (sim.life.mode!="natural" or balance.resource_conflict(a.spec,b.spec)):
				competed[a.uuid]=true
				competed[b.uuid]=true
				var before:Dictionary=social.relations.get(Social.key(a.uuid,b.uuid),{})
				var announce:bool=before.get("kind","")!="rival"
				social.observe(a,b,"rival",clock)
				if announce:
					sim.life.emit(sim,"creature.eco.competition",a,"Rival",{"partner":b.uuid,"edgeKind":"competition","sourceSpecies":a.spec.id,"targetSpecies":b.spec.id})
				for c in [a,b]:
					Vitals.adjust(c,Vitals.STRESS,0.25,sim.vitals_kernel)
			var served:Dictionary=cleaning_served if cleaner else mutual_served
			if symbiosis_enabled and (clown or cleaner) and float(a.health)>0.0 and float(b.health)>0.0 and not served.has(a.uuid) and not served.has(b.uuid):
				served[a.uuid]=true
				served[b.uuid]=true
				var k: String = Social.key(a.uuid,b.uuid)
				var before: Dictionary = social.relations.get(k,{})
				var announce: bool = before.get("kind","")!="symbiosis"
				social.observe(a,b,"symbiosis",clock)
				for c in [a,b]:
					Vitals.adjust(c,Vitals.STRESS,-2.0,sim.vitals_kernel)
					if sim.life.mode=="pet":
						if not c.get("environment_risk",false):
							Health.heal(c,0.25,sim.vitals_kernel)
				if cleaner:
					var shrimp: Dictionary = a if a.spec.id=="shrimp" else b
					var host: Dictionary=b if a.spec.id=="shrimp" else a
					if sim.life.mode=="natural":
						var removed:=clean_parasites(host)
						if removed>0.0:
							# Load is not a mass unit: use actual benthos resource for nutrition.
							balance.feed(shrimp,balance.take("benthos",minf(0.04,removed*0.5),false),false,self)
					else:
						Vitals.adjust(shrimp,Vitals.SATIETY,1.5,sim.vitals_kernel)
				if announce:
					symbioses+=1
					sim.life.emit(sim,"creature.eco.symbiosis",a,"Friends",{"partner":b.uuid,"edgeKind":relation,"sourceSpecies":a.spec.id,"targetSpecies":b.spec.id})
	var social_kernel=null
	if sim.native_motion.active() and OS.get_environment("NEONOCEAN_NATIVE_LIFE")!="0" and sim.native_motion.kernel.has_method("social_decay_batch"):
		social_kernel=sim.native_motion.kernel
	social.decay(clock,live,social_kernel)

func update_water(sim) -> void:
	var plants := 0
	var animals := 0
	var oxygen_demand:=0.0
	for c in sim.creatures:
		if FoodWeb.producer(c.spec) or (sim.life.mode!="natural" and not FoodWeb.DIET.has(c.spec.id) and not c.spec.has("trophic") and PRODUCERS.has(c.spec.shape)):
			plants+=1
		else:
			animals+=1
			if sim.life.mode=="natural" and Balance.proxy_stock(c.spec).is_empty():
				oxygen_demand+=clampf(Balance.metabolism(c)*sqrt(Balance.biomass(c))*0.5,0.005,0.12)*float(c.spec.get("physiology",{}).get("oxygenDemandFactor",1.0))
	var decomposed := 0.0
	for item in _detritus:
		if meal_reserved(item) or (sim.life.mode=="natural" and meal_active(item) and item.sharedMeal.get("phase")=="donor"):
			continue
		var amount := minf(float(item.amount),0.4*habitat.scene_factor("recyclingFactor"))
		Graph.put(graph_kernel,"detritus",item,"amount",float(item.amount)-(amount))
		decomposed+=amount
		balance.mineralize(self,amount,float(item.pos.y))
	balance.ledger.add("detritusMineralized",decomposed)
	Graph.replace(graph_kernel,"detritus",_detritus,_detritus.filter(func(d: Dictionary) -> bool: return float(d.amount)>0.0))
	var legacy_plant_uptake:=0.0 if sim.life.mode=="natural" else float(plants)*0.08*clampf(light,0.0,1.0)
	balance.withdraw_minerals(self,legacy_plant_uptake/Balance.MaterialLedger.SCALE,true)
	var legacy_plant_oxygen:=0.0 if sim.life.mode=="natural" else float(plants)*0.12*clampf(light,0.0,1.0)
	# Surface-water gas exchange follows the oxygen deficit instead of
	# supplying a constant amount regardless of concentration. Closed/deep
	# habitats get no atmospheric input; low-oxygen events and demand remain.
	var gas_exchange:=0.0
	if sim.life.mode=="natural" and balance.boundary_mode(self)!="closed" and habitat.has_surface():
		gas_exchange=clampf(100.0-oxygen,0.0,100.0)*0.05*(1.0-habitat.sea_ice*0.8)*(1.3 if habitat.event=="storm" else 1.0)
	balance.oxygen_adjust(self,gas_exchange,"gasExchange")
	balance.oxygen_adjust(self,clampf(aeration,0.0,1.0)*2.0,"aeration")
	balance.oxygen_adjust(self,legacy_plant_oxygen,"photosynthesis")
	# The oxygen index is a separate bounded budget; actual organic
	# mineralization remains in the mass ledger.
	balance.oxygen_adjust(self,-(oxygen_demand if sim.life.mode=="natural" else float(animals)*0.025),"respiration")
	balance.oxygen_adjust(self,-decomposed*0.08,"decomposition")
	if sim.life.mode=="natural":
		# Open-water exchange exports actual mineral mass; closed worlds do not
		# receive this sink. Nutrient concentration is a state, not accumulated damage.
		if balance.boundary_mode(self)!="closed" and habitat.has_surface() and nutrients>35.0:
			balance.withdraw_minerals(self,(nutrients-35.0)*0.03/Balance.MaterialLedger.SCALE,true,100.0)
		var equilibrium:=clampf(100.0-maxf(0.0,nutrients-35.0)*0.65-minf(60.0,waste_total()*0.4),0.0,100.0)
		quality=lerpf(quality,equilibrium,0.04)
	else:
		quality=clampf(quality+0.8-waste_total()*0.035-nutrients*0.012,0.0,100.0)
	var stressor := maxf(0.0,40.0-oxygen)*0.05+maxf(0.0,45.0-quality)*0.04+maxf(0.0,absf(temperature-24.0)-4.0)*0.12+maxf(0.0,absf(salinity-35.0)-5.0)*0.1
	sim.habitat_refuges.clear()
	var adaptation_on:bool=AdaptationExperiment.enabled() and sim.life.mode=="natural" and environment_enabled
	if adaptation_on:
		adaptation_experiment.begin()
	elif adaptation_experiment.size()>0:
		adaptation_experiment.clear()
	for c in sim.creatures:
		var local_temp:float=habitat.temperature_at(c.pos.y,temperature)
		var local_oxygen:float=habitat.oxygen_at(c.pos.y,oxygen)
		Balance.acclimation_step(c,local_temp,local_oxygen,quality,mixing_policy,10.0,sim.vitals_kernel)
		var components:=Balance.stress_components(c,local_temp,habitat.salinity_at(c.pos.y,salinity),local_oxygen,quality,mixing_policy)
		if habitat.active():
			var transit:bool=c.action in ["surface","nursery"] or (habitat.has_surface() and Behavior.BREATHERS.has(c.spec.shape) and float(c.pos.y)<habitat.activity_band(c.spec).x)
			var assessment:Dictionary=habitat.survival_assessment(c.spec,Balance.thermal_bounds(c,mixing_policy),float(c.pos.y),temperature,salinity,oxygen,light,quality,transit)
			components=assessment.components
			sim.update_habitat_refuge(c,assessment)
		if sim.life.mode!="natural" and not habitat.active() and mixing_policy=="strict":
			components={"cold":maxf(0.0,20.0-temperature)*0.12,"heat":maxf(0.0,temperature-28.0)*0.12,"salinity":maxf(0.0,absf(salinity-35.0)-5.0)*0.1,"hypoxia":maxf(0.0,40.0-oxygen)*0.05,"water_quality":maxf(0.0,45.0-quality)*0.04}
		if c.spec.get("physiology",{}).has("minimumOxygen"):
			components["hypoxia"]=maxf(0.0,habitat.water_oxygen_min(c.spec)-local_oxygen)*0.05
		if sim.life.mode=="natural" and habitat.active() and c.spec.id in ["coral","cold_water_coral","giant_clam"]:
			components["acidification"]=maxf(0.0,7.8-habitat.ph_proxy(habitat.column.concentration_at(habitat.depth(c.pos.y),nutrients),quality))*0.2
		var hypoxia_factor:float=1.0
		var salinity_factor:float=1.0
		if adaptation_on and AdaptationExperiment.physiology_enabled():
			hypoxia_factor=adaptation_experiment.hypoxia_injury_factor(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,mixing_policy,sim.life.mode,local_oxygen,habitat.water_oxygen_min(c.spec),quality,components,sim.vitals_kernel)
			if c.spec.id in AdaptationExperiment.PILOT_IDS:
				var limits:Dictionary=habitat.habitat_profile(c.spec,Balance.thermal_bounds(c,"strict"))
				salinity_factor=adaptation_experiment.salinity_injury_factor(c,sim.bundled_region_specs.get(c.spec.id,{})==c.spec,mixing_policy,sim.life.mode,habitat.salinity_at(c.pos.y,salinity),limits.salinityPSU,local_oxygen,habitat.water_oxygen_min(c.spec),quality,components,sim.vitals_kernel)
		var impact:=0.0
		for value in components.values():
			impact+=float(value)
		c.environment_risk=impact>0.0
		if impact>0.0:
			Vitals.adjust(c,Vitals.STRESS,impact,sim.vitals_kernel)
			var floor_health := 0.0 if sim.life.mode=="natural" and sim.life.natural_death and not c.protected else minf(1.0,float(c.health))
			for reason in components:
				var injury_factor:float=hypoxia_factor if reason=="hypoxia" else salinity_factor if reason=="salinity" else 1.0
				Health.injury(c,reason,float(components[reason])*0.3*injury_factor,floor_health,sim.vitals_kernel)
		if adaptation_on:
			var sid:String=str(c.spec.id)
			if sid in AdaptationExperiment.PILOT_IDS:
				var thermal:Array=Balance.thermal_bounds(c,"strict")
				var habitat_data:Dictionary=habitat.habitat_profile(c.spec,thermal)
				var local_salt:float=habitat.salinity_at(c.pos.y,salinity)
				var region:int=AdaptationExperiment.Regions.cell(c.pos)
				var now:float=sim.cognition.clock_for(sim)
				var danger:float=sim.cognition.strength(str(c.uuid),"danger",region,now) if sim.cognition.enabled() else 0.0
				var food:float=sim.cognition.strength(str(c.uuid),"food",region,now) if sim.cognition.enabled() else 0.0
				adaptation_experiment.observe(c,sim.bundled_region_specs.get(sid,{})==c.spec,mixing_policy,sim.life.mode,local_temp,local_salt,local_oxygen,quality,thermal,habitat_data.salinityPSU,habitat.water_oxygen_min(c.spec),danger,food,10.0,sim.vitals_kernel,AdaptationExperiment.stock_supply(Balance.individual_stock_options(c),balance.stocks))
				adaptation_experiment.mark_hypoxia_effect(str(c.uuid),hypoxia_factor<1.0 or salinity_factor<1.0)
	if adaptation_on:
		adaptation_experiment.finish()

# Bounded virtual ectoparasite pressure. Existing disease flag is the opt-in.
# No external animal, new rendered individual, or species-specific diagnosis.
func parasite_step(sim) -> void:
	if sim.life.mode!="natural" or not environment_enabled or not balance.disease_enabled:
		return
	# Virtual waterborne ectoparasite guild, 10-second ecology cadence.
	var hatch:float=balance.parasite_eggs*0.04
	balance.parasite_eggs=maxf(0.0,balance.parasite_eggs-hatch-balance.parasite_eggs*0.01)
	balance.parasite_larvae=minf(10.0,balance.parasite_larvae*0.94+hatch)
	if balance.migration_enabled:
		balance.parasite_larvae=minf(10.0,balance.parasite_larvae+0.001)
	var hosts:Array[Dictionary]=[]
	for c in sim.creatures:
		if FoodWeb.PARASITE_HOSTS.has(c.spec.id) and runtime_region_spec(c.spec) and float(c.health)>0.0:
			hosts.append(c)
	var supply:float=balance.parasite_larvae/maxf(1.0,float(hosts.size()))
	for c in hosts:
		var mature:=clampf(float(c.get("parasite_load",0.0)),0.0,1.0)
		var juvenile:=clampf(float(c.get("parasite_juvenile",0.0)),0.0,1.0-mature)
		var maturation:=juvenile*0.06
		juvenile=maxf(0.0,juvenile-maturation-juvenile*0.025)
		mature=clampf(mature*0.99+maturation,0.0,1.0)
		var exposure:=clampf(0.08+maxf(0.0,60.0-quality)*0.002,0.0,0.2)
		var attached:=minf(balance.parasite_larvae,minf(maxf(0.0,1.0-mature-juvenile),supply*exposure))
		balance.parasite_larvae=maxf(0.0,balance.parasite_larvae-attached)
		balance.parasite_attached+=attached
		c.parasite_juvenile=juvenile+attached
		c.parasite_load=mature
		balance.parasite_eggs=minf(10.0,balance.parasite_eggs+mature*0.015)
		var burden:=mature+float(c.parasite_juvenile)*0.5
		if burden>0.15:
			Vitals.adjust(c,Vitals.STRESS,burden*0.12,sim.vitals_kernel)
			Vitals.adjust(c,Vitals.ENERGY,-burden*0.08,sim.vitals_kernel)
			Health.injury(c,"disease",burden*0.05,0.0 if sim.life.natural_death and not c.protected else 25.0,sim.vitals_kernel)

func clean_parasites(host:Dictionary) -> float:
	if not balance.disease_enabled or not environment_enabled or not symbiosis_enabled or not FoodWeb.PARASITE_HOSTS.has(host.spec.id) or not runtime_region_spec(host.spec):
		return 0.0
	var old:=clampf(float(host.get("parasite_load",0.0)),0.0,1.0)
	var removed:=minf(0.08,old)
	host.parasite_load=old-removed
	var juvenile:=float(host.get("parasite_juvenile",0.0))
	var early:=minf(0.08-removed,juvenile)
	host.parasite_juvenile=juvenile-early
	balance.parasite_cleaned+=removed+early
	return removed+early
