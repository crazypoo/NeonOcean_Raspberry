extends SceneTree
## 24 simulated hours per rate, not 24 wall-clock hours. This intentionally
## isolates life-clock integration; full ecology soak is a separate gate.
const Sim=preload("res://core/ocean_simulation.gd")
const Life=preload("res://core/life_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Diet=preload("res://core/life_stage_diet.gd")
const Balance=preload("res://core/ecobalance.gd")
var failures:=0
func check(ok:bool,message:String) -> void:
	if not ok:
		failures+=1
		push_error(message)
func clock_case(rate:int) -> void:
	var sim=Sim.new()
	sim.setup(42,false)
	sim.world_ready=true
	var spec:Dictionary=sim.population_definitions()["blue_whale"]
	var whale:Dictionary=sim._spawn_individual(spec,Vector2(640,200),1.0)
	whale.companion_name="Blue"
	whale.favorite=true
	sim.life.lineage[whale.uuid].companion_name="Blue"
	sim.life.lineage[whale.uuid].favorite=true
	sim.life.time_scale=rate
	sim.life.breeding_enabled=false
	var uid:String=whale.uuid
	var age:float=whale.age_seconds
	var scenes=Scenes.new()
	# Deliberately avoid legacy scene population injection in this unit fixture.
	for day_half in range(2):
		for second in range(43200):
			sim.life.tick(sim,1.0)
		check(sim.creatures.size()==1,"clock companion retained")
		if sim.creatures.is_empty():
			return
		var raw:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes)))
		var restored=Sim.new()
		restored.setup(43,false)
		if not Snapshot.restore(restored,raw):
			check(false,"clock restart snapshot restore")
			return
		sim=restored
		whale=sim.creatures[0]
		check(whale.uuid==uid and whale.companion_name=="Blue" and whale.favorite,"companion identity across restart")
		check(Snapshot.compensate(sim,-86400.0,true)==0 and Snapshot.compensate(sim,86400.0,false)==0,"rollback and managed offline time")
	check(absf(float(whale.age_seconds)-age-float(rate)*86400.0)<0.001,"24h age rate "+str(rate))
	check(is_equal_approx(sim.life.clock,86400.0) and is_equal_approx(float(whale.companion_seconds),86400.0),"unscaled companion and life clock")
	check(whale.health>0.0 and sim.life.deaths==0,"pet companion survival")
	sim.life.set_mode("view")
	var before:float=whale.age_seconds
	sim.life.tick(sim,3600.0)
	check(whale.age_seconds==before,"view freezes age")
	sim.life.set_mode("natural")
	whale.protected=true
	whale.age_seconds=float(Life.profile(whale)[2])*2.0
	sim.life.tick(sim,1.0)
	check(sim.creatures.size()==1,"protected elder")
	whale.protected=false
	sim.life.tick(sim,1.0)
	check(sim.creatures.is_empty() and sim.life.lineage[uid].death_cause=="age","unprotected natural aging")
func diet_case() -> void:
	var sim=Sim.new()
	sim.setup(11,false)
	var defs:Dictionary=sim.population_definitions()
	for sid in Diet.JUVENILE_PREY:
		var c:Dictionary={"spec":defs[sid],"stage":"juvenile","uuid":"a"}
		check(Diet.can_hunt(c) and Balance.individual_stock_options(c)==Diet.JUVENILE_STOCKS[sid],"juvenile stock "+sid)
		for target in sim.ecology.FoodWeb.prey_ids(c.spec):
			var prey:Dictionary={"spec":defs[target],"uuid":"b"}
			check(sim.ecology.eats(c,prey)==Diet.JUVENILE_PREY[sid].has(target),"stage graph "+sid+"/"+target)
		c.growth_phase="subadult"
		check(Balance.individual_stock_options(c)==Diet.SUBADULT_STOCKS[sid],"subadult stock "+sid)
		for target in sim.ecology.FoodWeb.prey_ids(c.spec):
			var prey:Dictionary={"spec":defs[target],"uuid":"b"}
			check(sim.ecology.eats(c,prey)==(Diet.JUVENILE_PREY[sid].has(target) or Diet.SUBADULT_EXTRA_PREY.get(sid,[]).has(target)),"subadult graph "+sid+"/"+target)
		c.stage="adult"
		check(Balance.individual_stock_options(c)==Balance.stock_options(c.spec),"adult stock "+sid)
	var other:Dictionary={"spec":defs["orca"],"stage":"juvenile","uuid":"a"}
	check(not Diet.can_hunt(other) and not sim.ecology.eats(other,{"spec":defs["seal"],"uuid":"b"}),"unverified juvenile hunt denied")
	var sperm:Dictionary={"spec":defs["sperm_whale"],"sex":"male","genome":{"size":1.0},"age_seconds":20.0*Life.YEAR_SECONDS}
	var at_maturity:=Life.size_factor(sperm)
	sperm.age_seconds=50.0*Life.YEAR_SECONDS
	check(at_maturity<Life.size_factor(sperm) and is_equal_approx(Life.size_factor(sperm),1.0),"physical growth after sexual maturity")
func _initialize() -> void:
	diet_case()
	for rate in [1,30,365]:
		clock_case(rate)
	print("life clock and stage diet soak: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
