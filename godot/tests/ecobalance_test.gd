extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func _initialize() -> void:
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
