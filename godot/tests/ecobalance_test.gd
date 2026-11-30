extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func historical_extinction_case() -> void:
	var sim=Sim.new()
	sim.setup(42,false)
	sim.life.set_mode("natural")
	var b=sim.ecology.balance
	b.set_flags(4)
	var animal:Dictionary=sim._spawn_individual(sim.bundled_region_specs["emperor_penguin"],Vector2(600,320),1.0)
	check(not animal.is_empty(),"regional resident fixture")
	if animal.is_empty():
		return
	b.step(sim,sim.ecology)
	check(not b.extinct.has("emperor_penguin"),"living regional resident not extinct")
	sim.life.record_death(sim,animal,"health")
	sim.creatures.erase(animal)
	b.step(sim,sim.ecology)
	check(b.extinct.has("emperor_penguin"),"historical regional extinction recorded")
	b.set_flags(5)
	b.clock=120.0
	b.step(sim,sim.ecology)
	check(b.extinct.has("emperor_penguin") and not b.population(sim).has("emperor_penguin"),"open boundary does not secretly reseed extinct species")
	var restored:Dictionary=sim._spawn_individual(sim.bundled_region_specs["emperor_penguin"],Vector2(600,320),1.0)
	check(not restored.is_empty(),"explicit founder recovery")
	b.step(sim,sim.ecology)
	check(not b.extinct.has("emperor_penguin"),"explicit recovery clears extinction")
	var risk:Dictionary=b.population_resilience(sim)
	check(risk.emperor_penguin.living==1 and risk.emperor_penguin.localRisk=="limited" and not risk.emperor_penguin.knownPairable,"single resident local recovery risk")

func resource_capacity_case() -> void:
	var sim=Sim.new()
	sim.setup(43,false)
	var c:Dictionary=sim._spawn_individual(sim.bundled_region_specs["neon_fish"],Vector2(600,320),1.0)
	sim.life.set_mode("natural")
	var b=sim.ecology.balance
	var options:Array=b.individual_stock_options(c)
	check(not options.is_empty(),"capacity fixture has food options")
	if options.is_empty():
		return
	for key in options:
		b.take(key,float(b.stocks[key]))
	check(b.resource_birth_room(sim,c,4)==0,"no resource capacity with empty stock")
	for key in options:
		b.grow(key,250.0)
	check(b.resource_birth_room(sim,c,4)==4,"stock recovery restores capacity")
	sim.ecology.oxygen=10.0
	check(b.resource_birth_room(sim,c,4)==0,"hypoxia blocks new reservation")
	sim.life.set_mode("pet")
	check(b.resource_birth_room(sim,c,4)==4,"pet capacity remains simplified")

func _initialize() -> void:
	historical_extinction_case()
	resource_capacity_case()
	var sim=Sim.new()
	sim.setup(42)
	var scene=Scenes.new()
	scene.start(sim)
	sim.life.set_mode("natural")
	var b=sim.ecology.balance
	b.migration_enabled=false
	for c in sim.creatures:
		check(b.PROFILES.has(c.spec.shape),"species profile")
	# Accelerated stock subsystem test (not a full motion soak).
	for i in range(360):
		sim.ecology.update_water(sim)
		b.step(sim,sim.ecology)
		for second in range(10):
			sim.life.step(sim)
		for k in b.stocks:
			check(float(b.stocks[k])>=0.0 and float(b.stocks[k])<=1000.0,"stock bounded")
	check(b.production>0.0 and b.consumed>0.0,"production and uptake")
	check(b.stocks.size()==6,"six resource stocks")
	check(b.stock_imported==0.0,"closed policy forbids resource imports")
	# High but stationary dissolved nutrients must not drive water quality to
	# zero merely by repeated sampling; a closed system has no export sink.
	var water=Sim.new()
	water.setup(9)
	water.life.set_mode("natural")
	water.ecology.balance.migration_enabled=false
	var injected:float=60.0/water.ecology.Balance.MaterialLedger.SCALE
	water.ecology.balance.material.add("externalInput",injected)
	water.ecology.balance.mineralize(water.ecology,injected)
	var before:float=water.ecology.nutrients
	for i in range(100):
		water.ecology.update_water(water)
	check(water.ecology.quality>65.0,"bounded concentration stress")
	check(is_equal_approx(water.ecology.nutrients,before),"closed water no mineral export")
	water.ecology.balance.migration_enabled=true
	water.ecology.update_water(water)
	check(water.ecology.nutrients<before,"open water mineral export")
	var budget:Dictionary=water.ecology.balance.material.summary(water.creatures,water.ecology.nutrients,water.ecology.balance.stock_total(),water.ecology.waste_total())
	check(absf(float(budget.residual))<0.005,"water exchange conserved")
	# Same population and aeration: an open surface can replenish dissolved
	# oxygen; a closed system with aeration disabled still depletes it.
	var open=Sim.new()
	open.setup(42)
	open.life.set_mode("natural")
	open.ecology.balance.migration_enabled=true
	var closed=Sim.new()
	closed.setup(42)
	closed.life.set_mode("natural")
	closed.ecology.balance.migration_enabled=false
	closed.ecology.aeration=0.0
	for i in range(360):
		open.ecology.update_water(open)
		closed.ecology.update_water(closed)
	check(open.ecology.oxygen>55.0,"open surface resists startup hypoxia")
	check(closed.ecology.oxygen<40.0,"closed unaerated world can deplete oxygen")
	var whale: Dictionary={}
	for individual in sim.creatures:
		if individual.spec.shape=="whale":
			whale=individual
			break
	check(not whale.is_empty(),"whale survives one hour")
	if not whale.is_empty():
		whale.age_seconds=float(sim.life.profile(whale)[2])*1.2
		sim.life.step(sim)
		check(sim.life.lineage[whale.uuid].death_at!=null,"natural old-age death retained")
	var animal: Dictionary=sim.creatures[0]
	b.queue_waste(animal,1.0)
	animal.next_excretion=1.0
	sim.ecology.clock=120.0
	b.release_waste(animal,sim.ecology)
	check(b.excretions>0 and b.fecal_mass>0 and sim.ecology.detritus.any(func(item:Dictionary)->bool: return item.get("kind")=="feces"),"fecal resource release")
	var before_excretion: int=b.excretions
	b.release_waste(animal,sim.ecology)
	check(b.excretions==before_excretion,"excretion interval prevents duplicate emission")
	var legacy: Dictionary=animal.duplicate(true)
	legacy.stage="adult"
	legacy.age_seconds=100000.0
	sim.life.migrate_legacy_age(legacy)
	check(float(legacy.age_seconds)<sim.life.profile(legacy)[2]*0.85 and legacy.uuid==animal.uuid,"legacy age migration retains identity and remaining lifespan")
	b.set_flags(5)
	b.take("forage",float(b.stocks.forage))
	b.clock=50.0
	b.step(sim,sim.ecology)
	check(b.stock_imported>0.0 and float(b.stocks.forage)>0.0,"open policy permits explicitly accounted stock immigration")
	var snapshot:=Snapshot.capture(sim,scene)
	var restored=Sim.new()
	restored.setup(12)
	check(Snapshot.restore(restored,snapshot),"restore extended snapshot")
	check(restored.ecology.balance.stocks==b.stocks,"stock round trip")
	snapshot.erase("balance")
	check(Snapshot.restore(restored,snapshot),"old snapshot supported")
	print("eco balance tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
