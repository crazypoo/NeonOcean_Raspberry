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
# Regression for the 30 Hz physical Pi failure. Exercise a fractional
# rate change and JSON restart before the boundary, then continue normally.
func fractional_clock_case() -> void:
	var sim=Sim.new()
	check(sim.setup(43,false),"fractional clock setup")
	sim.world_ready=true
	var spec:Dictionary=sim.population_definitions()["blue_whale"]
	var whale:Dictionary=sim._spawn_individual(spec,Vector2(640,200),1.0)
	if whale.is_empty():
		check(false,"fractional clock resident")
		return
	sim.life.breeding_enabled=false
	sim.life.time_scale=1
	var opening_age:float=float(whale.age_seconds)
	var opening_companion:float=float(whale.get("companion_seconds",0.0))
	for i in range(15):
		sim.life.tick(sim,1.0/30.0)
	check(sim.life.clock==0.0 and absf(sim.life.accumulator-0.5)<1.0e-12,"half second retained")
	check(absf(sim.life.age_credit-0.5)<1.0e-12,"opening rate credit")
	sim.life.time_scale=365
	for i in range(14):
		sim.life.tick(sim,1.0/30.0)
	check(sim.life.clock==0.0 and sim.life.accumulator<1.0,"29 ticks not prematurely settled")
	var raw:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,Scenes.new()),"",true,true))
	var resumed=Sim.new()
	var diagnostic:Dictionary={}
	if not resumed.setup(43,false) or not Snapshot.restore(resumed,raw,diagnostic):
		check(false,"29 tick restart "+str(diagnostic.get("reason","")))
		return
	resumed.life.tick(resumed,1.0/30.0)
	check(resumed.life.clock==1.0 and resumed.life.accumulator==0.0 and resumed.life.age_credit==0.0 and resumed.life.reproduction_credit==0.0,"30th tick settles once after restore")
	check(absf(float(resumed.creatures[0].age_seconds)-opening_age-183.0)<0.001,"fractional rate change preserves age credit")
	check(absf(float(resumed.creatures[0].companion_seconds)-opening_companion-1.0)<0.000001,"one companion second")
	var boundary:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(resumed,Scenes.new()),"",true,true))
	var next=Sim.new()
	if not next.setup(43,false) or not Snapshot.restore(next,boundary,diagnostic):
		check(false,"settled clock restart "+str(diagnostic.get("reason","")))
		return
	for i in range(90):
		next.life.tick(next,1.0/30.0)
	check(next.life.clock==4.0 and next.life.accumulator==0.0,"120 ticks equal four life steps")
	check(absf(float(next.creatures[0].age_seconds)-opening_age-1278.0)<0.001,"restart preserves accumulated age")
	check(absf(float(next.creatures[0].companion_seconds)-opening_companion-4.0)<0.000001,"four companion seconds")

func clock_case(rate:int) -> void:
	var sim=Sim.new()
	sim.setup(42,false)
	sim.world_ready=true
	var spec:Dictionary=sim.population_definitions()["blue_whale"]
	var whale:Dictionary=sim._spawn_individual(spec,Vector2(640,200),1.0)
	whale.companion_name="Blue"
	whale.favorite=true
	sim.life.update_lineage_field(str(whale.uuid),"companion_name","Blue")
	sim.life.update_lineage_field(str(whale.uuid),"favorite",true)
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
		check(Diet.can_hunt(c)==(not Diet.JUVENILE_PREY[sid].is_empty()) and Balance.individual_stock_options(c)==Diet.JUVENILE_STOCKS[sid],"juvenile stock "+sid)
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
	check(not sim.ecology.eats(other,{"spec":defs["seal"],"uuid":"b"}),"juvenile orca large prey denied")
	var sperm:Dictionary={"spec":defs["sperm_whale"],"sex":"male","genome":{"size":1.0},"age_seconds":20.0*Life.YEAR_SECONDS}
	var at_maturity:=Life.size_factor(sperm)
	sperm.age_seconds=50.0*Life.YEAR_SECONDS
	check(at_maturity<Life.size_factor(sperm) and is_equal_approx(Life.size_factor(sperm),1.0),"physical growth after sexual maturity")
func audit_diet_case() -> void:
	var sim=Sim.new()
	sim.setup(17,false)
	var defs:Dictionary=sim.population_definitions()
	var raw:Variant=JSON.parse_string(FileAccess.get_file_as_string("res://data/life_model_audit_v1.json"))
	if not raw is Dictionary or not raw.get("entries") is Dictionary:
		check(false,"stage diet audit resource")
		return
	var entries:Dictionary=raw.entries
	check(entries.size()==120 and Balance.FoodWeb.DIET.size()==120,"all builtin audit entries")
	for sid in Balance.FoodWeb.DIET:
		if not defs.has(sid) or not entries.has(sid):
			check(false,"missing builtin definition or audit "+sid)
			continue
		var row:Dictionary=entries[sid]
		var modeled:bool=Diet.JUVENILE_STOCKS.has(sid)
		check(modeled==Diet.JUVENILE_PREY.has(sid) and modeled==Diet.SUBADULT_STOCKS.has(sid),"stage map parity "+sid)
		check(modeled and row.stageDietEvidence in ["source_context","functional_proxy"],"audit evidence "+sid)
		var c:Dictionary={"spec":defs[sid],"stage":"juvenile","uuid":"a"}
		var adult:Array=Balance.FoodWeb.prey_ids(c.spec)
		if modeled:
			check(row.juvenileStocks==Diet.JUVENILE_STOCKS[sid] and row.juvenilePrey==Diet.JUVENILE_PREY[sid],"juvenile audit parity "+sid)
			check(row.subadultStocks==Diet.SUBADULT_STOCKS[sid] and row.subadultExtraPrey==Diet.SUBADULT_EXTRA_PREY.get(sid,[]),"subadult audit parity "+sid)
			for target in row.juvenilePrey+row.subadultExtraPrey:
				check(adult.has(target),"no new adult edge "+sid+"/"+target)
		for phase in ["juvenile","subadult","adult","elder"]:
			c.stage="juvenile" if phase in ["juvenile","subadult"] else phase
			c.growth_phase=phase
			check(Diet.phase(c)==phase,"legacy stage mapping "+sid+"/"+phase)
			for stock in Balance.individual_stock_options(c):
				check(Balance.STOCK_KEYS.has(stock),"valid stock "+sid+"/"+phase)
			if phase in ["juvenile","subadult"]:
				var has_prey:bool=not Diet.JUVENILE_PREY.get(sid,[]).is_empty() or (phase=="subadult" and not Diet.SUBADULT_EXTRA_PREY.get(sid,[]).is_empty())
				check(Diet.can_hunt(c)==has_prey and Diet.label(c)=="stage_proxy","immature policy "+sid+"/"+phase)
				if not modeled:
					check(Balance.individual_stock_options(c)==Balance.stock_options(c.spec),"fallback stocks "+sid)
					for target in adult:
						check(not Diet.allows(c,{"spec":defs[target]}),"fallback hunt denied "+sid+"/"+target)
			else:
				check(Balance.individual_stock_options(c)==Balance.stock_options(c.spec) and Diet.label(c)=="standard","adult/elder compatibility "+sid)
	var custom:Dictionary={"spec":{"id":"custom_stage_test"},"stage":"juvenile"}
	check(not Diet.can_hunt(custom) and Diet.stocks(custom,["zoo"])==["zoo"] and Diet.label(custom)=="adult_proxy","custom conservative fallback")
	custom.spec.trophic={"role":"predation","prey":["neon_fish"],"stocks":["zoo"]}
	check(Diet.can_hunt(custom) and Diet.allows(custom,{"spec":defs["neon_fish"]}),"signed custom immature authored fallback")
	check(not Diet.allows(custom,{"spec":defs["green_sea_turtle"]}),"signed custom cannot expand authored prey")
	custom.growth_phase="subadult"
	check(Diet.can_hunt(custom) and Diet.allows(custom,{"spec":defs["neon_fish"]}),"signed custom subadult authored fallback")
	var tiger:Dictionary={"spec":defs["tiger_shark"],"stage":"juvenile","uuid":"a"}
	var turtle:Dictionary={"spec":defs["green_sea_turtle"],"uuid":"b"}
	check(not sim.ecology.eats(tiger,turtle),"juvenile tiger cannot hunt turtle")
	tiger.growth_phase="subadult"
	check(not sim.ecology.eats(tiger,turtle),"subadult tiger cannot hunt turtle")
	tiger.stage="adult"
	check(sim.ecology.eats(tiger,turtle),"adult tiger retains existing turtle edge")
func milk_case() -> void:
	var sim=Sim.new()
	sim.setup(33,false)
	var defs:Dictionary=sim.population_definitions()
	for sid in Diet.MILK_DAYS:
		var c:Dictionary={"spec":defs[sid],"stage":"juvenile","growth_phase":"juvenile","uuid":"calf","parents":["mom"],"age_seconds":0.0}
		check(Diet.milk_dependent(c) and not Diet.can_hunt(c) and Balance.individual_stock_options(c).is_empty(),"milk only "+sid)
		for target in Balance.FoodWeb.prey_ids(c.spec):
			check(not Diet.allows(c,{"spec":defs[target]}),"milk prey denied "+sid)
		c.age_seconds=float(Diet.MILK_DAYS[sid])*86400.0
		check(not Diet.milk_dependent(c) and not Balance.individual_stock_options(c).is_empty(),"solid food cutoff "+sid)
		var end_days:float=float(Diet.NURSING_END_DAYS[sid])
		if end_days>float(Diet.MILK_DAYS[sid]):
			check(is_equal_approx(Diet.nursing_fraction(c),0.75),"mixed start "+sid)
			c.age_seconds=(float(Diet.MILK_DAYS[sid])+end_days)*43200.0
			check(is_equal_approx(Diet.nursing_fraction(c),0.375),"mixed taper "+sid)
		c.age_seconds=end_days*86400.0
		check(Diet.nursing_fraction(c)==0.0,"independent cutoff "+sid)
		c.age_seconds=0.0
		c.parents=[]
		check(not Diet.milk_dependent(c),"founder compatibility "+sid)
	var mom:Dictionary={"spec":defs["blue_whale"],"uuid":"mom","sex":"female","stage":"adult","health":100.0,"satiety":80.0,"pos":Vector2.ZERO,"digest":5.0,"digest_mass":2.0}
	var calf:Dictionary={"spec":defs["blue_whale"],"uuid":"calf","stage":"juvenile","parents":["mom"],"age_seconds":0.0,"satiety":50.0,"pos":Vector2(20,0),"genome":{"size":1.0},"digest":0.0,"digest_mass":0.0}
	var balance=sim.ecology.balance
	check(Diet.mother(calf,{"mom":mom})==mom,"mother lineage")
	check(Diet.mother(calf,{}).is_empty(),"orphan cannot obtain mother")
	check(balance.nurse(mom,calf)>0.0 and is_equal_approx(mom.digest_mass+calf.digest_mass,2.0),"conserved maternal reserve")
	calf.age_seconds=float(Diet.MILK_DAYS["blue_whale"])*86400.0
	check(Diet.mother(calf,{"mom":mom})==mom and not Diet.milk_dependent(calf),"mixed mother still present")
	check(balance.nurse(mom,calf)>0.0 and is_equal_approx(mom.digest_mass+calf.digest_mass,2.0),"mixed transfer conserved")
	calf.pos=Vector2(1000,0)
	check(balance.nurse(mom,calf)==0.0,"distant mother cannot transfer")
	calf.pos=Vector2.ZERO
	mom.health=0.0
	check(balance.nurse(mom,calf)==0.0 and Diet.mother(calf,{"mom":mom}).is_empty(),"dead mother cannot transfer")
func _initialize() -> void:
	fractional_clock_case()
	diet_case()
	milk_case()
	audit_diet_case()
	for rate in [1,30,365]:
		clock_case(rate)
	print("life clock and stage diet soak: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
