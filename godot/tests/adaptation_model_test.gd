extends SceneTree
const Model=preload("res://core/adaptation_model.gd")
const Balance=preload("res://core/ecobalance.gd")
const Sim=preload("res://core/ocean_simulation.gd")
const Experiment=preload("res://core/adaptation_experiment.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failed:bool=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)

func shadow_case() -> void:
	var previous:String=OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","1")
	var owner=Experiment.new()
	var c:Dictionary={"uuid":"pilot","spec":{"id":"clownfish","shape":"fish"},"stage":"adult","health":90.0,"satiety":60.0,"energy":80.0,"genome":{"speed":1.0}}
	var original:Dictionary=c.duplicate(true)
	for i in range(8640):
		owner.begin()
		owner.observe(c,true,"free","natural",26,41,80,90,[22,31],[30,40],40,0.8,0.6,10)
		owner.finish()
	var row:Dictionary=owner.summary("pilot")
	check(is_equal_approx(float(row.saltCandidate),0.5) and row.oxygenCandidate==0.0,"salinity shadow formation")
	check(row.avoidanceCandidate>0.0 and row.foragingCandidate>0.0 and row.pressureLoad>0.0 and row.nutritionLoad>0.0,"read-only behavior and pressure inputs")
	check(c==original and not row.effectApplied and row.persistent,"shadow never mutates resident")
	row.saltCandidate=0.0
	check(owner.summary("pilot").saltCandidate>0.0,"detached projection")
	for i in range(8640):
		owner.begin()
		owner.observe(c,true,"free","natural",26,35,37.5,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	row=owner.summary("pilot")
	check(is_zero_approx(float(row.saltCandidate)) and is_equal_approx(float(row.oxygenCandidate),0.5),"reversible salt and mild oxygen shadow")
	owner.begin()
	owner.observe(c,true,"free","natural",26,48,20,30,[22,31],[30,40],40,0,0,10)
	owner.finish()
	check(owner.summary("pilot").oxygenCandidate<row.oxygenCandidate,"extreme combined stress decays candidate")
	owner.begin()
	owner.observe(c,false,"free","natural",26,41,80,90,[22,31],[30,40],40,0,0,10)
	owner.finish()
	check(owner.size()==0,"noncanonical or absent identity removed at boundary")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","0")
	owner.begin()
	owner.observe(c,true,"free","natural",26,41,80,90,[22,31],[30,40],40,0,0,10)
	owner.finish()
	check(owner.size()==0,"explicit shadow opt-out")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",previous)

func snapshot_case() -> void:
	var old:String=OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")
	var old_motion:String=OS.get_environment("NEONOCEAN_ADAPTATION_MOTION")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_MOTION","0")
	var sim=Sim.new()
	check(sim.setup(42,false),"real experiment world setup")
	var scenes=Scenes.new()
	scenes.start(sim)
	sim.world_ready=true
	sim.life.set_mode("natural")
	var spec:Dictionary=sim.bundled_region_specs["clownfish"]
	var c:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0)
	if c.is_empty():
		check(false,"real pilot registration")
		return
	check(sim.region_index.sync(sim.creatures),"pilot region membership")
	var diagnostic:Dictionary={}
	var baseline:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
	baseline.erase("adaptation")
	var baseline_candidate=Snapshot.prepare(sim,baseline,false,diagnostic)
	check(baseline_candidate!=null,"ordinary snapshot baseline: "+str(diagnostic.get("reason","ok")))
	if baseline_candidate==null:
		OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
		OS.set_environment("NEONOCEAN_ADAPTATION_MOTION",old_motion)
		return
	sim.ecology.sync_region(sim)
	sim.ecology.update_water(sim)
	var owner=sim.ecology.adaptation_experiment
	check(owner.size()==1,"actual water update created owner")
	var opening:Dictionary=owner.wire_snapshot(sim.creatures,sim.bundled_region_specs)
	var data:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
	check(Experiment.wire_equal(data.get("adaptation"),opening) and not opening.rows.is_empty(),"actual snapshot carries exact scores")
	if not opening.rows.has(c.uuid) or not data.get("adaptation") is Dictionary:
		OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
		OS.set_environment("NEONOCEAN_ADAPTATION_MOTION",old_motion)
		return
	var corrupted:Dictionary=data.adaptation.duplicate(true)
	corrupted.rows[c.uuid]["pressureLoad"]=Experiment.Cog.encode_f64(0.9876543210123456)
	check(not Experiment.wire_equal(corrupted,opening),"changed binary64 payload rejected")
	var restored=Sim.new()
	check(restored.setup(42,false),"restore setup")
	check(Snapshot.restore(restored,data,diagnostic),"actual candidate restores adaptation: "+str(diagnostic.get("reason","ok")))
	check(restored.ecology.adaptation_experiment.wire_snapshot(restored.creatures,restored.bundled_region_specs)==opening,"exact binary64 restore")
	var bad:Dictionary=data.duplicate(true)
	bad.adaptation.rows["orphan"]=bad.adaptation.rows[c.uuid].duplicate(true)
	check(not Snapshot.restore(restored,bad,diagnostic) and diagnostic.get("reason")=="adaptation_owner_or_schema","orphan owner rejected at adaptation fence: "+str(diagnostic.get("reason","ok")))
	check(restored.ecology.adaptation_experiment.wire_snapshot(restored.creatures,restored.bundled_region_specs)==opening,"invalid candidate never overwrites active owner")
	var legacy:Dictionary=data.duplicate(true)
	legacy.erase("adaptation")
	check(Snapshot.restore(restored,legacy) and restored.ecology.adaptation_experiment.size()==0,"legacy save starts empty")
	var example:Dictionary={"uuid":"motion","spec":{"id":"clownfish","shape":"fish"},"stage":"adult","health":90.0,"satiety":85.0,"energy":80.0,"stress":20.0,"action":"cruise"}
	var model=Experiment.new()
	for i in range(60):
		model.begin()
		model.observe(example,true,"free","natural",32,42,80,90,[22,31],[30,40],40,0,0,10)
		model.finish()
	check(model.cruise_factor(example)==1.0,"explicit motion opt-out")
	OS.set_environment("NEONOCEAN_ADAPTATION_MOTION","1")
	check(model.cruise_factor(example)<1.0 and model.cruise_factor(example)>=0.92,"bounded discretionary throttle")
	example.action="escape"
	check(model.cruise_factor(example)==1.0,"escape priority")
	example.action="cruise"
	example.environment_risk=true
	check(model.cruise_factor(example)==1.0,"environment risk priority")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","0")
	check(Snapshot.restore(restored,data) and restored.ecology.adaptation_experiment.size()==0,"disabled restore cannot activate")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
	OS.set_environment("NEONOCEAN_ADAPTATION_MOTION",old_motion)

func formation_cost_case() -> void:
	var old:String=OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")
	var old_cost:String=OS.get_environment("NEONOCEAN_ADAPTATION_COST")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_COST","1")
	var c:Dictionary={"uuid":"paid","spec":{"id":"clownfish","shape":"fish"},"stage":"adult","health":90.0,"satiety":80.0,"energy":80.0,"genome":{"speed":1.0},"digest_mass":3.0,"structural_mass":2.0}
	var owner=Experiment.new()
	for i in range(8640):
		owner.begin()
		owner.observe(c,true,"free","natural",26,41,80,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	check(is_equal_approx(float(owner.summary("paid").saltCandidate),0.5),"paid candidate forms")
	check(is_equal_approx(float(c.energy),79.0) and is_equal_approx(float(c.satiety),79.5),"formation debits exactly once")
	check(c.health==90.0 and c.digest_mass==3.0 and c.structural_mass==2.0 and c.genome=={"speed":1.0},"no hidden material or genome mutation")
	var paid:Dictionary=c.duplicate(true)
	for i in range(8640):
		owner.begin()
		owner.observe(c,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	check(c==paid and is_zero_approx(float(owner.summary("paid").saltCandidate)),"decay cannot charge again")
	c.energy=50.0
	owner.begin()
	owner.observe(c,true,"free","natural",26,41,80,90,[22,31],[30,40],40,0,0,10)
	owner.finish()
	check(owner.summary("paid").saltCandidate==0.0 and c.energy==50.0,"cannot charge through survival floor")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
	OS.set_environment("NEONOCEAN_ADAPTATION_COST",old_cost)

func hypoxia_effect_case() -> void:
	var old:String=OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")
	var old_cost:String=OS.get_environment("NEONOCEAN_ADAPTATION_COST")
	var old_physiology:String=OS.get_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_COST","0")
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY","0")
	var c:Dictionary={"uuid":"oxygen","spec":{"id":"clownfish","shape":"fish"},"stage":"adult","health":90.0,"satiety":80.0,"energy":80.0,"genome":{"speed":1.0}}
	var owner=Experiment.new()
	for i in range(8640):
		owner.begin()
		owner.observe(c,true,"free","natural",26,35,37.5,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	var components:Dictionary={"hypoxia":0.125,"heat":0.0,"cold":0.0,"salinity":0.0,"water_quality":0.0}
	var before:Dictionary=c.duplicate(true)
	check(owner.hypoxia_injury_factor(c,true,"free","natural",37.5,40,90,components)==1.0 and c==before,"disabled physiology has no cost or relief")
	OS.set_environment("NEONOCEAN_ADAPTATION_COST","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY","1")
	var factor:float=owner.hypoxia_injury_factor(c,true,"free","natural",37.5,40,90,components)
	check(is_equal_approx(factor,0.95) and is_equal_approx(float(c.energy),79.9995) and is_equal_approx(float(c.satiety),79.99975),"paid bounded mild hypoxia injury relief")
	check(c.health==90.0 and c.genome==before.genome and components.hypoxia==0.125,"factor never mutates health, genome or canonical stress")
	var paid:Dictionary=c.duplicate(true)
	check(owner.hypoxia_injury_factor(c,true,"strict","natural",37.5,40,90,components)==1.0,"strict physiology fence")
	check(owner.hypoxia_injury_factor(c,true,"free","pet",37.5,40,90,components)==1.0,"pet physiology fence")
	check(owner.hypoxia_injury_factor(c,false,"free","natural",37.5,40,90,components)==1.0,"custom physiology fence")
	check(owner.hypoxia_injury_factor(c,true,"free","natural",30,40,90,components)==1.0,"acute hypoxia unaffected")
	var compound:Dictionary=components.duplicate(true)
	compound.salinity=0.1
	check(owner.hypoxia_injury_factor(c,true,"free","natural",37.5,40,90,compound)==1.0 and c==paid,"compound stress no charge or relief")
	c.energy=50.0
	check(owner.hypoxia_injury_factor(c,true,"free","natural",37.5,40,90,components)==1.0 and c.energy==50.0,"maintenance survival floor")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
	OS.set_environment("NEONOCEAN_ADAPTATION_COST",old_cost)
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY",old_physiology)

func directional_salinity_case() -> void:
	var old:String=OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")
	var old_cost:String=OS.get_environment("NEONOCEAN_ADAPTATION_COST")
	var old_physiology:String=OS.get_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_COST","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY","1")
	var spec:Dictionary={"id":"clownfish","shape":"fish"}
	var c:Dictionary={"uuid":"salt","spec":spec,"stage":"adult","health":90.0,"satiety":80.0,"energy":80.0}
	var owner=Experiment.new()
	var components:Dictionary={"salinity":0.1,"hypoxia":0.0}
	for i in range(4320):
		owner.begin()
		owner.observe(c,true,"free","natural",26,41,80,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	check(is_equal_approx(float(owner.summary("salt").saltCandidate),0.5) and owner.summary("salt").saltDirection==1.0,"high salt direction formation")
	var before:Dictionary=c.duplicate(true)
	check(owner.salinity_injury_factor(c,true,"free","natural",29,[30,40],80,40,90,components)==1.0 and c==before,"high salt cannot relieve low salt")
	check(is_equal_approx(owner.salinity_injury_factor(c,true,"free","natural",41,[30,40],80,40,90,components),0.95),"paid high salt relief")
	for i in range(4321):
		owner.begin()
		owner.observe(c,true,"free","natural",26,29,80,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	check(float(owner.summary("salt").saltCandidate)<0.001,"opposite salt first removes old score")
	for i in range(4321):
		owner.begin()
		owner.observe(c,true,"free","natural",26,29,80,90,[22,31],[30,40],40,0,0,10)
		owner.finish()
	check(is_equal_approx(float(owner.summary("salt").saltCandidate),0.5) and owner.summary("salt").saltDirection==-1.0,"low salt direction formation")
	check(is_equal_approx(owner.salinity_injury_factor(c,true,"free","natural",29,[30,40],80,40,90,components),0.95),"paid low salt relief")
	var wire:Dictionary=owner.wire_snapshot([c],{"clownfish":spec})
	var restored=Experiment.new()
	check(restored.restore(JSON.parse_string(JSON.stringify(wire)),[c],{"clownfish":spec}),"directional V2 restore")
	check(Experiment.wire_equal(wire,restored.wire_snapshot([c],{"clownfish":spec})),"exact directional payload")
	var legacy:Dictionary=wire.duplicate(true)
	legacy.version=1
	legacy.rows.salt.erase("saltDirection")
	check(restored.restore(legacy,[c],{"clownfish":spec}),"legacy V1 migration")
	check(restored.summary("salt").saltCandidate==0.0 and restored.summary("salt").saltDirection==0.0,"ambiguous legacy salt cleared")
	for key in Experiment.SCORE_KEYS:
		if key!="saltCandidate":
			check(restored.summary("salt")[key]==owner.summary("salt")[key],"legacy preserves "+key)
	var invalid:Dictionary=wire.duplicate(true)
	invalid.rows.salt.saltDirection=Experiment.Cog.encode_f64(0.0)
	check(not restored.restore(invalid,[c],{"clownfish":spec}),"direction mismatch rejected")
	check(Experiment.stock_supply(["zoo","krill"],{"zoo":35.0,"krill":0.0,"forage":999.0})==0.5,"only permitted food supply")
	check(Experiment.stock_supply([],{"forage":999.0})==-1.0 and Experiment.stock_supply(["zoo"],{})==-1.0,"unknown diet cannot invent food")
	owner.begin()
	owner.observe(c,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0,0,10,null,0.0)
	owner.finish()
	check(float(owner.summary("salt").nutritionLoad)>0.0,"actual shortage raises nutrition load even while satiated")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
	OS.set_environment("NEONOCEAN_ADAPTATION_COST",old_cost)
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY",old_physiology)

func stock_feeding_case() -> void:
	var old:String=OS.get_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")
	var old_cost:String=OS.get_environment("NEONOCEAN_ADAPTATION_COST")
	var old_feed:String=OS.get_environment("NEONOCEAN_ADAPTATION_FEEDING")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_COST","1")
	OS.set_environment("NEONOCEAN_ADAPTATION_FEEDING","1")
	var sim=Sim.new()
	check(sim.setup(42,false),"feeding world setup")
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	sim.ecology.sync_region(sim)
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["seahorse"],Vector2(500,300),1.0)
	check(not c.is_empty(),"feeding pilot registered")
	if c.is_empty():
		OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
		OS.set_environment("NEONOCEAN_ADAPTATION_COST",old_cost)
		OS.set_environment("NEONOCEAN_ADAPTATION_FEEDING",old_feed)
		return
	var balance=sim.ecology.balance
	var owner=sim.ecology.adaptation_experiment
	var options:Array=Balance.individual_stock_options(c)
	check(options.has("zoo") and options.has("krill") and options.size()==2,"actual seahorse authorized stocks")
	if options.size()!=2 or not options.has("zoo") or not options.has("krill"):
		OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
		OS.set_environment("NEONOCEAN_ADAPTATION_COST",old_cost)
		OS.set_environment("NEONOCEAN_ADAPTATION_FEEDING",old_feed)
		return
	# Establish a real conserved shortage using the canonical stock writer.
	balance.take("krill",float(balance.stocks.krill),true)
	balance.grow("zoo",100.0,true)
	for i in range(1080):
		owner.begin()
		owner.observe(c,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0,0,10,sim.vitals_kernel,0.0)
		owner.finish()
	var opening:Dictionary=balance.stocks.duplicate(true)
	var plan:Dictionary=owner.food_plan(c,true,"free","natural",options,opening,1.0)
	check(not plan.is_empty(),"food pressure produces bounded allocation")
	if not plan.is_empty():
		check(is_equal_approx(float(plan.shares.zoo)+float(plan.shares.krill),1.0) and float(plan.shares.zoo)>0.5 and float(plan.shares.krill)>0.0,"unchanged total demand and legal preference")
		check(owner.food_plan(c,false,"free","natural",options,opening,1.0).is_empty(),"noncanonical feeding fence")
		check(owner.food_plan(c,true,"strict","natural",options,opening,1.0).is_empty(),"strict feeding fence")
		check(owner.food_plan(c,true,"free","pet",options,opening,1.0).is_empty(),"pet feeding fence")
		var baseline:Dictionary=c.duplicate(true)
		var unauthorized:Dictionary=balance.feed_from_stocks(sim,sim.ecology,c,["forage"],1.0)
		check(unauthorized.is_empty() and balance.stocks==opening,"unauthorized diet cannot debit inventory")
		var juvenile:Dictionary=c.duplicate(true)
		juvenile.stage="juvenile"
		check(Balance.individual_stock_options(juvenile)==["zoo"],"juvenile seahorse cannot use adult krill diet")
		check(balance.feed_from_stocks(sim,sim.ecology,juvenile,options,1.0).is_empty() and balance.stocks==opening,"stale adult diet rejected before any debit")
		check(balance.feed_from_stocks(sim,sim.ecology,c,["zoo","zoo"],1.0).is_empty() and balance.stocks==opening,"duplicate diet rejected before any debit")
		var before_gate:Dictionary=balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		check(before_gate.passed,"six pool opening "+str(before_gate.residual))
		var receipt:Dictionary=balance.feed_from_stocks(sim,sim.ecology,c,options,1.0)
		check(receipt.adapted and receipt.taken>0.0 and receipt.taken<=1.0 and receipt.energyCost>0.0,"actual stock transaction uses proposal and charges cost")
		var removed:float=float(opening.zoo)-float(balance.stocks.zoo)
		var reserved:float=float(c.digest_mass)-float(baseline.digest_mass)+float(c.gut_waste)-float(baseline.gut_waste)
		check(is_equal_approx(removed,float(receipt.taken)) and is_equal_approx(removed,reserved),"stock transfer equals digest and waste reserves")
		check(balance.stocks.krill==0.0 and balance.stocks.forage==opening.forage and c.genome==baseline.genome,"no unauthorized stock or genetic modification")
		check(is_equal_approx(float(c.energy),float(baseline.energy)-float(receipt.energyCost)),"actual vital writer settles feeding cost")
		var gate:Dictionary=balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		check(gate.passed,"six pool after adaptive feeding "+str(gate.residual))
		print("ADAPTATION_FEEDING "+JSON.stringify({"taken":receipt.taken,"energyCost":receipt.energyCost,"residual":gate.residual,"passed":gate.passed}))
	OS.set_environment("NEONOCEAN_ADAPTATION_FEEDING","0")
	check(owner.food_plan(c,true,"free","natural",options,balance.stocks,1.0).is_empty(),"explicit feeding opt-out")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT",old)
	OS.set_environment("NEONOCEAN_ADAPTATION_COST",old_cost)
	OS.set_environment("NEONOCEAN_ADAPTATION_FEEDING",old_feed)

func allocation_case() -> void:
	var saved:Dictionary={}
	for key in ["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST","NEONOCEAN_ADAPTATION_ALLOCATION","NEONOCEAN_ADAPTATION_SOCIAL","NEONOCEAN_ADAPTATION_FEEDING"]:
		saved[key]=OS.get_environment(key)
		OS.set_environment(key,"1" if key!="NEONOCEAN_ADAPTATION_FEEDING" else "0")
	var sim=Sim.new()
	check(sim.setup(42,false),"allocation world setup")
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	sim.ecology.sync_region(sim)
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["seahorse"],Vector2(500,300),1.0)
	check(not c.is_empty(),"allocation pilot registered")
	if not c.is_empty():
		var balance=sim.ecology.balance
		var owner=sim.ecology.adaptation_experiment
		Balance.Vitals.set_value(c,Balance.Vitals.ENERGY,65.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.SATIETY,75.0,sim.vitals_kernel)
		c.action="cruise"
		for i in range(1080):
			owner.begin()
			owner.observe(c,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0.0,0.0,10,sim.vitals_kernel,0.0)
			owner.finish()
		var bonus:float=owner.assimilation_bonus(c,true,"free","natural")
		check(bonus>0.0 and bonus<=0.05,"bounded assimilation bonus")
		var credit:float=owner.reserve_credit(c,true,"free","natural",0.2)
		check(credit>0.0 and credit<=0.02 and owner.reserve_credit(c,true,"free","natural",-0.2)==0.0,"positive receipt only allocation")
		check(owner.reserve_credit(c,true,"strict","natural",0.2)==0.0 and owner.assimilation_bonus(c,false,"free","natural")==0.0,"allocation policy fences")
		var opening:Dictionary=c.duplicate(true)
		var options:Array=Balance.individual_stock_options(c)
		check(not options.is_empty(),"allocation stage diet")
		if not options.is_empty():
			var receipt:Dictionary=balance.feed_from_stocks(sim,sim.ecology,c,options,1.0)
			var mass:float=float(receipt.get("taken",0.0))
			var digest_gain:float=float(c.digest_mass)-float(opening.digest_mass)
			var waste_gain:float=float(c.gut_waste)-float(opening.gut_waste)
			var efficiency:float=float(c.spec.get("metabolism",{}).get("assimilation",0.75))
			check(mass>0.0 and digest_gain>mass*efficiency and is_equal_approx(digest_gain+waste_gain,mass),"actual extra retention funded by ingested mass")
			check(is_equal_approx(float(opening.energy)-float(c.energy),(digest_gain-mass*efficiency)*0.2),"actual retention cost")
			var gate:Dictionary=balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
			check(gate.passed,"allocation six pool "+str(gate.residual))
			print("ADAPTATION_ALLOCATION "+JSON.stringify({"taken":mass,"extraRetention":digest_gain-mass*efficiency,"residual":gate.residual,"passed":gate.passed}))
		for i in range(360):
			owner.begin()
			owner.observe(c,true,"free","natural",32,35,80,90,[22,31],[30,40],40,0.8,0.0,10,sim.vitals_kernel)
			owner.finish()
		var penalty:float=owner.discretionary_penalty(c,true,"free","natural","explore",0.8)
		check(penalty>0.0 and penalty<=0.12,"bounded exploration risk penalty")
		check(owner.discretionary_penalty(c,true,"free","natural","peer_play",0.8)>0.0 and owner.discretionary_penalty(c,true,"free","natural","parent_guide",0.8)==0.0,"discretionary only social scope")
		check(owner.discretionary_penalty(c,true,"free","natural","explore",0.0)<penalty,"destination danger matters")
		OS.set_environment("NEONOCEAN_ADAPTATION_SOCIAL","0")
		OS.set_environment("NEONOCEAN_ADAPTATION_ALLOCATION","0")
		check(owner.discretionary_penalty(c,true,"free","natural","explore",0.8)==0.0 and owner.assimilation_bonus(c,true,"free","natural")==0.0,"explicit allocation and social opt-out")
	for key in saved:
		OS.set_environment(key,saved[key])

func recovery_profile_case() -> void:
	var mild:Dictionary=Experiment.pressure_profile(Model.assess(26,41,80,90,[22,31],[30,40],40))
	var compound:Dictionary=Experiment.pressure_profile(Model.assess(26,41,37.5,90,[22,31],[30,40],40))
	var severe:Dictionary=Experiment.pressure_profile(Model.assess(26,44,80,90,[22,31],[30,40],40))
	var clear:Dictionary=Experiment.pressure_profile(Model.assess(26,35,80,90,[22,31],[30,40],40))
	check(not mild.acute and compound.acute and compound.compound and severe.acute,"acute and compound classification")
	check(float(compound.target)>float(mild.target),"compound stress accumulation")
	check(Experiment.pressure_step(0.0,compound,false,10.0)>Experiment.pressure_step(0.0,mild,false,10.0),"acute accumulation faster")
	check(Experiment.pressure_step(0.5,clear,false,10.0)==0.5 and Experiment.pressure_step(0.5,clear,true,10.0)<0.5,"recovery requires viable window")
	var value:float=0.5
	for i in range(2160):
		value=Experiment.pressure_step(value,clear,true,10.0)
	check(is_zero_approx(value),"six-hour recovery window")

# Controlled water-phase A/B, not a full-motion or full-lifecycle soak.
# Identical initial seeds, one live pilot in each world, no synthetic
# health or stock mutations during exposure. The warm-up score is seeded
# through the actual owner and is explicitly not a live survival claim.
func water_trial(active:bool) -> Dictionary:
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY","1" if active else "0")
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"water trial setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	sim.ecology.sync_region(sim)
	sim.ecology.balance.set_flags(4)
	var eco=sim.ecology
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,300),1.0)
	if c.is_empty():
		check(false,"water trial pilot")
		return {}
	check(sim.region_index.sync(sim.creatures),"water trial region index")
	Balance.Vitals.set_value(c,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
	Balance.Vitals.set_value(c,Balance.Vitals.SATIETY,85.0,sim.vitals_kernel)
	Balance.Vitals.set_value(c,Balance.Vitals.ENERGY,85.0,sim.vitals_kernel)
	var thermal:Array=Balance.thermal_bounds(c,"strict")
	var limits:Dictionary=eco.habitat.habitat_profile(c.spec,thermal)
	var salt:Array=limits.salinityPSU
	var temp:float=(float(thermal[0])+float(thermal[1]))*0.5
	eco.temperature=temp
	eco.salinity=float(salt[1])+1.0
	eco.aeration=0.7
	var owner=eco.adaptation_experiment
	for i in range(4321):
		owner.begin()
		owner.observe(c,true,"free","natural",temp,eco.salinity,90.0,95.0,thermal,salt,eco.habitat.water_oxygen_min(c.spec),0.0,0.0,10.0,sim.vitals_kernel,1.0)
		owner.finish()
	var opening:Dictionary=c.duplicate(true)
	var peak:float=0.0
	var applied:int=0
	for i in range(360):
		eco.update_water(sim)
		var row:Dictionary=owner.summary(str(c.uuid))
		if row.is_empty():
			check(false,"water trial lost adaptation owner")
			return {}
		peak=maxf(peak,float(row.pressureLoad))
		applied+=int(bool(row.effectApplied))
		check(bool(c.environment_risk) and float(c.health)>65.0 and not sim.lifecycle_fault,"canonical risk and viable water exposure")
	var exposure_damage:float=float(c.health_history.damage.get("salinity",0.0))
	var energy_cost:float=float(opening.energy)-float(c.energy)
	var score:float=float(owner.summary(str(c.uuid)).saltCandidate)
	check(exposure_damage>0.0 and peak>0.0 and applied==(360 if active else 0),"actual water injury and effect receipts")
	# Acute salt shock must use unchanged canonical injury even when an old
	# directional score exists. Compare the actual recorded cause increment.
	eco.salinity=float(salt[1])+3.0
	var before:float=float(c.health_history.damage.get("salinity",0.0))
	eco.update_water(sim)
	var acute:float=float(c.health_history.damage.get("salinity",0.0))-before
	check(not bool(owner.summary(str(c.uuid)).effectApplied) and acute>0.0,"acute salt shock unbuffered")
	eco.salinity=(float(salt[0])+float(salt[1]))*0.5
	var peak_recovery:float=float(owner.summary(str(c.uuid)).pressureLoad)
	for i in range(2160):
		eco.update_water(sim)
	check(not bool(c.environment_risk) and float(owner.summary(str(c.uuid)).pressureLoad)<peak_recovery and float(owner.summary(str(c.uuid)).saltCandidate)<score,"actual recovery after water normalization")
	check(float(c.health_history.damage.get("salinity",0.0))>=exposure_damage and c.genome==opening.genome,"health cause and genome retained")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent(),"water phase six pool and graph "+str(gate.residual))
	return {"damage":exposure_damage,"energyCost":energy_cost,"applied":applied,"acute":acute,"recoveryLoad":owner.summary(str(c.uuid)).pressureLoad,"residual":gate.residual,"passed":gate.passed}

func water_ab_case() -> void:
	var saved:Dictionary={}
	for key in ["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST","NEONOCEAN_ADAPTATION_PHYSIOLOGY"]:
		saved[key]=OS.get_environment(key)
		OS.set_environment(key,"1")
	var baseline:Dictionary=water_trial(false)
	var advanced:Dictionary=water_trial(true)
	if not baseline.is_empty() and not advanced.is_empty():
		check(float(advanced.damage)<float(baseline.damage) and float(advanced.damage)>=float(baseline.damage)*0.9-0.000001,"bounded actual injury reduction")
		check(float(advanced.energyCost)>float(baseline.energyCost),"actual maintenance debit")
		check(is_equal_approx(float(advanced.acute),float(baseline.acute)),"acute shock equal across modes")
		print("ADAPTATION_WATER_AB "+JSON.stringify({"baseline":baseline,"advanced":advanced,"exposureSeconds":3600,"recoverySeconds":21600,"controlledWaterOnly":true,"fullMotionCertified":false}))
	for key in saved:
		OS.set_environment(key,saved[key])

func nutrition_recovery_case() -> void:
	var severe:float=Experiment.nutrition_step(0.0,0.9,10.0,false,10.0)
	var mild:float=Experiment.nutrition_step(0.0,0.5,60.0,false,10.0)
	check(severe>mild and mild>0.0,"acute hunger accrues more rapidly")
	check(Experiment.nutrition_step(0.5,0.0,80.0,false,10.0)==0.5,"unknown food or unsafe environment cannot clear nutritional pressure")
	var recovered:float=0.5
	for i in range(2160):
		recovered=Experiment.nutrition_step(recovered,0.0,80.0,true,10.0)
	check(is_zero_approx(recovered),"viable nutrition recovery")

# Matched real tick fixture, no altered speed/genome/position after registration.
# A synthetic prior pressure state is seeded via the normal adaptation owner.
# Full motion runs at 30 Hz; biological and ecological clocks are not accelerated.
func motion_trial(active:bool,rhythm_light:float=-1.0) -> Dictionary:
	OS.set_environment("NEONOCEAN_ADAPTATION_MOTION","1" if active else "0")
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"motion setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.predation_enabled=false
	eco.territory_enabled=false
	eco.temperature=26.0
	if rhythm_light>=0.0:
		eco.light=rhythm_light
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,300),1.0)
	if c.is_empty():
		check(false,"motion pilot")
		return {}
	var owner=eco.adaptation_experiment
	for i in range(1 if rhythm_light>=0.0 else 360):
		owner.begin()
		owner.observe(c,true,"free","natural",26.0 if rhythm_light>=0.0 else 32.0,35.0 if rhythm_light>=0.0 else 44.0,80,90,[22,31],[30,40],40,0.0,0.0,10,sim.vitals_kernel,1.0)
		owner.finish()
	var opening:Dictionary=c.duplicate(true)
	var factor:float=owner.cruise_factor(c,eco.clock,eco.habitat.light_at(c.pos.y,eco.light))
	check(factor<1.0 if active else factor==1.0,"initial discretionary factor")
	var distance:float=0.0
	var ticks:int=0
	var cruise_ticks:int=0
	for i in range(120):
		var previous:Vector2=c.pos
		var previous_tick:int=sim.decision_tick
		sim.tick()
		if sim.lifecycle_fault or sim.decision_tick!=previous_tick+1:
			check(false,"actual motion tick rejected")
			break
		ticks+=1
		distance+=previous.distance_to(Vector2(c.pos))
		cruise_ticks+=int(c.action=="cruise")
	check(ticks==120 and cruise_ticks>0 and distance>0.0,"actual committed cruise motion")
	check(c.genome==opening.genome and sim.creatures.size()==1,"motion keeps resident identity and genome")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent(),"motion resource and graph gate")
	return {"distance":distance,"ticks":ticks,"cruiseTicks":cruise_ticks,"factor":factor,"energyDelta":float(c.energy)-float(opening.energy),"residual":gate.residual,"passed":gate.passed}

# Isolated one-second canonical life settlement from matched inputs; not
# an invented positive nutrition value or a direct call to the credit model.
func reserve_trial(active:bool) -> Dictionary:
	OS.set_environment("NEONOCEAN_ADAPTATION_ALLOCATION","1" if active else "0")
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"reserve setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["seahorse"],Vector2(500,300),1.0)
	if c.is_empty():
		check(false,"reserve pilot")
		return {}
	Balance.Vitals.set_value(c,Balance.Vitals.ENERGY,65.0,sim.vitals_kernel)
	Balance.Vitals.set_value(c,Balance.Vitals.SATIETY,75.0,sim.vitals_kernel)
	c.action="cruise"
	var owner=eco.adaptation_experiment
	for i in range(1080):
		owner.begin()
		owner.observe(c,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0.0,0.0,10,sim.vitals_kernel,0.0)
		owner.finish()
	# Use the canonical external feeding transaction, no arbitrary mass edits.
	eco.balance.feed(c,1.0,true,eco)
	var opening:Dictionary=c.duplicate(true)
	var expected_net:float=minf(0.25,float(c.digest))-Balance.metabolism(c)
	var expected_credit:float=owner.reserve_credit(c,true,"free","natural",expected_net)
	check(expected_net>0.0 and (expected_credit>0.0 if active else expected_credit==0.0),"real digest funding")
	sim.life.step(sim,1.0,0.0)
	var energy_delta:float=float(c.energy)-float(opening.energy)
	var satiety_delta:float=float(c.satiety)-float(opening.satiety)
	check(is_equal_approx(energy_delta,-0.04+expected_credit) and is_equal_approx(satiety_delta,expected_net-expected_credit),"canonical life reserve debit and credit")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and not sim.lifecycle_fault and c.genome==opening.genome,"reserve mass conservation")
	return {"energyDelta":energy_delta,"satietyDelta":satiety_delta,"credit":expected_credit,"netNutrition":expected_net,"residual":gate.residual,"passed":gate.passed}

func runtime_ab_case() -> void:
	var saved:Dictionary={}
	for key in ["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST","NEONOCEAN_ADAPTATION_PHYSIOLOGY","NEONOCEAN_ADAPTATION_MOTION","NEONOCEAN_ADAPTATION_ALLOCATION","NEONOCEAN_ADAPTATION_SOCIAL","NEONOCEAN_ADAPTATION_FEEDING"]:
		saved[key]=OS.get_environment(key)
		OS.set_environment(key,"1" if key in ["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST"] else "0")
	var baseline:Dictionary=motion_trial(false)
	var advanced:Dictionary=motion_trial(true)
	if not baseline.is_empty() and not advanced.is_empty():
		check(float(advanced.distance)<float(baseline.distance),"real adaptive cruise reduces travelled distance")
		check(is_equal_approx(float(baseline.energyDelta)-float(advanced.energyDelta),0.02*(1.0-float(advanced.factor))*4.0),"actual committed cruise regulation cost")
		print("ADAPTATION_MOTION_AB "+JSON.stringify({"baseline":baseline,"advanced":advanced,"seconds":4,"fullMotionCertified":false}))
	# Same seed, healthy pressure-free residents, only dim-light rhythm
	# differs. Existing four-second normal-clock motion and material gates.
	var rhythm_base:Dictionary=motion_trial(false,0.1)
	var rhythm_active:Dictionary=motion_trial(true,0.1)
	if not rhythm_base.is_empty() and not rhythm_active.is_empty():
		check(float(rhythm_active.distance)<float(rhythm_base.distance) and float(rhythm_active.factor)>=0.96 and float(rhythm_active.energyDelta)<float(rhythm_base.energyDelta),"actual paid dim-light activity rhythm")
		print("ADAPTATION_RHYTHM_AB "+JSON.stringify({"baseline":rhythm_base,"advanced":rhythm_active,"seconds":4,"gameApproximation":true}))
	OS.set_environment("NEONOCEAN_ADAPTATION_MOTION","0")
	var reserve_base:Dictionary=reserve_trial(false)
	var reserve_active:Dictionary=reserve_trial(true)
	if not reserve_base.is_empty() and not reserve_active.is_empty():
		check(float(reserve_active.energyDelta)>float(reserve_base.energyDelta) and is_equal_approx(float(reserve_active.energyDelta)+float(reserve_active.satietyDelta),float(reserve_base.energyDelta)+float(reserve_base.satietyDelta)),"no extra combined vital-index yield")
		print("ADAPTATION_RESERVE_AB "+JSON.stringify({"baseline":reserve_base,"advanced":reserve_active,"lifeSteps":1,"physicalEnergyCertified":false}))
	for key in saved:
		OS.set_environment(key,saved[key])

func behavior_fences_case() -> void:
	var saved:Dictionary={}
	for key in ["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST","NEONOCEAN_ADAPTATION_MOTION","NEONOCEAN_ADAPTATION_SOCIAL"]:
		saved[key]=OS.get_environment(key)
		OS.set_environment(key,"1")
	var sim=Sim.new()
	check(sim.setup(731,false),"behavior fence world")
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	sim.ecology.sync_region(sim)
	sim.ecology.balance.set_flags(4)
	sim.ecology.predation_enabled=false
	sim.ecology.territory_enabled=false
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,300),1.0)
	if not c.is_empty():
		var owner=sim.ecology.adaptation_experiment
		for i in range(360):
			owner.begin()
			owner.observe(c,true,"free","natural",32,44,80,90,[22,31],[30,40],40,0.9,0.0,10,sim.vitals_kernel,1.0)
			owner.finish()
		check(owner.veto_destination(c,true,"free","natural","explore",0.9),"learned avoidance rejects high risk exploration")
		check(not owner.veto_destination(c,true,"free","natural","explore",0.1) and not owner.veto_destination(c,true,"free","natural","parent_guide",0.9) and not owner.veto_destination(c,false,"free","natural","explore",0.9),"danger veto scope")
		check(not owner.veto_destination(c,true,"strict","natural","explore",0.9) and not owner.veto_destination(c,true,"free","pet","explore",0.9),"danger veto mode policy")
		var opening:float=float(c.energy)
		check(owner.settle_cruise(c,0.92,c.pos,c.pos,1.0/30.0,sim.vitals_kernel)==0.0 and float(c.energy)==opening,"stalled motion no cost")
		c.action="escape"
		check(owner.settle_cruise(c,0.92,c.pos,c.pos+Vector2(1,0),1.0/30.0,sim.vitals_kernel)==0.0 and float(c.energy)==opening,"escape motion no adaptation cost")
		c.action="cruise"
		# Real tick verifies a refuge overrides the throttle even though
		# the compatibility action label remains cruise.
		for i in range(360):
			owner.begin()
			owner.observe(c,true,"free","natural",32,44,80,90,[22,31],[30,40],40,0.0,0.0,10,sim.vitals_kernel,1.0)
			owner.finish()
		check(owner.cruise_factor(c)<1.0,"prior pressure before refuge")
		sim.habitat_refuges[c.uuid]=400.0
		var before_tick:int=sim.decision_tick
		sim.tick()
		check(sim.decision_tick==before_tick+1 and not sim.lifecycle_fault and float(c.energy)==opening,"actual refuge tick no adaptation cost")
		var stats:Dictionary=sim.cognition.stats()
		check(int(stats.decisions)<=int(stats.decisionLimit) and int(stats.plannerNodes)<=int(stats.plannerNodeLimit) and int(stats.socialChecks)<=int(stats.socialCheckLimit),"existing decision budgets")
		sim.life.set_mode("view")
		sim.tick()
		check(owner.size()==0,"view transition clears prior state")
		OS.set_environment("NEONOCEAN_ADAPTATION_SOCIAL","0")
		check(not owner.veto_destination(c,true,"free","natural","explore",0.9),"disabled avoidance")
	else:
		check(false,"behavior fence pilot")
	for key in saved:
		OS.set_environment(key,saved[key])

# Default activation is tested with the actual variables absent, not set to 1.
func default_activation_case() -> void:
	for key in Experiment.FEATURE_FLAGS:
		OS.unset_environment(key)
	check(Experiment.enabled() and Experiment.cost_enabled() and Experiment.physiology_enabled() and Experiment.motion_enabled() and Experiment.feeding_enabled() and Experiment.allocation_enabled() and Experiment.social_enabled(),"all seven adaptation features default on")
	OS.set_environment("NEONOCEAN_ADAPTATION_COST","0")
	check(Experiment.enabled() and not Experiment.cost_enabled() and not Experiment.physiology_enabled() and not Experiment.feeding_enabled() and not Experiment.allocation_enabled() and Experiment.motion_enabled() and Experiment.social_enabled(),"explicit cost opt-out preserves dependency fences")
	OS.unset_environment("NEONOCEAN_ADAPTATION_COST")
	OS.set_environment("NEONOCEAN_ADAPTATION_EXPERIMENT","0")
	check(not Experiment.enabled() and not Experiment.cost_enabled() and not Experiment.physiology_enabled() and not Experiment.motion_enabled() and not Experiment.feeding_enabled() and not Experiment.allocation_enabled() and not Experiment.social_enabled(),"explicit global opt-out")
	OS.unset_environment("NEONOCEAN_ADAPTATION_EXPERIMENT")

# Combined unconfigured default-on world: actual motion, life and ecology
# clocks at ordinary cadence. Ten-minute controlled run, not a full-day soak.
# No direct resident mass, health or prior adaptation score seeding.
func default_runtime_case() -> void:
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"default runtime setup")
		return
	var scenes=Scenes.new()
	scenes.start(sim)
	sim.micro_runtime.configure(scenes)
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.predation_enabled=false
	eco.territory_enabled=false
	eco.temperature=26.0
	eco.salinity=35.0
	var opening:Dictionary={}
	var species:Array=["clownfish","neon_fish","seahorse"]
	for i in range(species.size()):
		var spec:Dictionary=sim.bundled_region_specs[species[i]]
		var resident:Dictionary=sim._register_individual(spec,Vector2(350+i*200,(float(spec.min_y)+float(spec.max_y))*0.5),1.0)
		if resident.is_empty():
			check(false,"default runtime pilot registration")
			return
		opening[resident.uuid]=resident.genome.duplicate(true)
	var completed:int=0
	var peak_owners:int=0
	var peak_residual:float=0.0
	var started:int=Time.get_ticks_usec()
	for i in range(18000):
		var before:int=sim.decision_tick
		sim.tick()
		if sim.lifecycle_fault or sim.decision_tick!=before+1:
			check(false,"default runtime actual committed tick "+str(i))
			break
		completed+=1
		peak_owners=maxi(peak_owners,eco.adaptation_experiment.size())
		if i%300==299:
			var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			peak_residual=maxf(peak_residual,absf(float(gate.residual)))
			check(gate.passed and sim.graph_consistent(),"default runtime resource gate "+str(i))
			var stats:Dictionary=sim.cognition.stats()
			check(int(stats.decisions)<=int(stats.decisionLimit) and int(stats.plannerNodes)<=int(stats.plannerNodeLimit) and int(stats.socialChecks)<=int(stats.socialCheckLimit),"default runtime cognition budgets")
			for resident in sim.creatures:
				check(opening.has(resident.uuid) and opening[resident.uuid]==resident.genome,"default runtime genome/identity")
	check(completed==18000 and peak_owners==3 and sim.creatures.size()==3 and absf(float(sim.life.clock)-600.0)<0.001 and absf(float(eco.clock)-600.0)<0.21,"default runtime ten-minute committed clocks and owner formation")
	var cadence:Dictionary=eco.adaptation_experiment.runtime_stats()
	var elapsed_us:int=Time.get_ticks_usec()-started
	check(int(cadence.passes) in [59,60] and int(cadence.observations)==int(cadence.passes)*3 and int(cadence.peakRows)==3 and int(cadence.peakRows)<=int(cadence.rowLimit),"actual ten-second adaptation cadence and bounded resident work")
	print("ADAPTATION_CADENCE "+JSON.stringify({"stats":cadence,"ticks":completed,"simulatedSeconds":600,"elapsedUsec":elapsed_us,"meanFullTickUsec":float(elapsed_us)/maxi(1,completed),"hardwareCertified":false}))
	var wire:Dictionary=eco.adaptation_experiment.wire_snapshot(sim.creatures,sim.bundled_region_specs)
	var restored=Experiment.new()
	var restored_ok:bool=restored.restore(JSON.parse_string(JSON.stringify(wire)),sim.creatures,sim.bundled_region_specs) and Experiment.wire_equal(wire,restored.wire_snapshot(sim.creatures,sim.bundled_region_specs))
	check(restored_ok,"default runtime exact optional state restore")
	print("ADAPTATION_DEFAULT_RUNTIME "+JSON.stringify({"ticks":completed,"seconds":600,"lifeClock":sim.life.clock,"ecologyClock":eco.clock,"peakOwners":peak_owners,"peakResidual":peak_residual,"exactRestore":restored_ok,"allFlagsDefaultOn":true,"releaseCertified":false}))

# Controlled oxygen supply using the real oxygen ledger, not raw index writes.
# One hour equivalent water-phase exposure; formation is seeded through the
# owner to isolate the actual injury feedback from unrelated life events.
func oxygen_trial(active:bool) -> Dictionary:
	OS.set_environment("NEONOCEAN_ADAPTATION_PHYSIOLOGY","1" if active else "0")
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"oxygen trial setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	sim.ecology.sync_region(sim)
	var eco=sim.ecology
	eco.balance.set_flags(4)
	eco.aeration=0.0
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,300),1.0)
	if c.is_empty():
		check(false,"oxygen trial pilot")
		return {}
	var thermal:Array=Balance.thermal_bounds(c,"strict")
	var salt:Array=eco.habitat.habitat_profile(c.spec,thermal).salinityPSU
	eco.temperature=(float(thermal[0])+float(thermal[1]))*0.5
	eco.salinity=(float(salt[0])+float(salt[1]))*0.5
	var minimum:float=eco.habitat.water_oxygen_min(c.spec)
	var target:float=minimum-2.5
	check(target>=25.0,"oxygen pilot mild interval")
	var owner=eco.adaptation_experiment
	for i in range(4321):
		owner.begin()
		owner.observe(c,true,"free","natural",eco.temperature,eco.salinity,target,95.0,thermal,salt,minimum,0.0,0.0,10,sim.vitals_kernel,1.0)
		owner.finish()
	var applied:int=0
	var opening_energy:float=float(c.energy)
	for i in range(360):
		var delta:float=target-float(eco.oxygen)
		eco.balance.oxygen_adjust(eco,delta,"aeration" if delta>=0.0 else "respiration")
		eco.update_water(sim)
		var row:Dictionary=owner.summary(str(c.uuid))
		if row.is_empty():
			check(false,"oxygen owner missing")
			return {}
		applied+=int(bool(row.effectApplied))
		check(bool(c.environment_risk) and float(c.health)>65.0 and not sim.lifecycle_fault,"actual mild hypoxia and viable state")
	var damage:float=float(c.health_history.damage.get("hypoxia",0.0))
	var cost:float=opening_energy-float(c.energy)
	check(damage>0.0 and applied==(360 if active else 0),"actual hypoxia effect count")
	eco.balance.oxygen_adjust(eco,minimum-10.0-float(eco.oxygen),"respiration")
	var before:float=float(c.health_history.damage.get("hypoxia",0.0))
	eco.update_water(sim)
	var acute:float=float(c.health_history.damage.get("hypoxia",0.0))-before
	check(acute>0.0 and not bool(owner.summary(str(c.uuid)).effectApplied),"severe hypoxia no relief")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent(),"oxygen trial resource and graph gate")
	return {"damage":damage,"energyCost":cost,"applied":applied,"acute":acute,"residual":gate.residual}

func oxygen_ab_case() -> void:
	var saved:Dictionary={}
	for key in Experiment.FEATURE_FLAGS:
		saved[key]=OS.get_environment(key)
		OS.set_environment(key,"1" if key in ["NEONOCEAN_ADAPTATION_EXPERIMENT","NEONOCEAN_ADAPTATION_COST"] else "0")
	var baseline:Dictionary=oxygen_trial(false)
	var advanced:Dictionary=oxygen_trial(true)
	if not baseline.is_empty() and not advanced.is_empty():
		check(float(advanced.damage)<float(baseline.damage) and float(advanced.damage)>=0.9*float(baseline.damage)-0.000001,"actual bounded hypoxia attenuation")
		check(float(advanced.energyCost)>float(baseline.energyCost) and is_equal_approx(float(advanced.acute),float(baseline.acute)),"paid effect, unchanged acute shock")
		print("ADAPTATION_OXYGEN_AB "+JSON.stringify({"baseline":baseline,"advanced":advanced,"seconds":3600,"controlledWaterOnly":true}))
	for key in saved:
		OS.set_environment(key,saved[key])

# Real extreme exposure, no direct fatal-health assignment. The only
# fixture intervention is an initial low but viable health value.
func extreme_death_case() -> void:
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"extreme death setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.predation_enabled=false
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,300),1.0)
	if c.is_empty():
		check(false,"extreme death pilot")
		return
	var uid:String=str(c.uuid)
	check(sim.region_index.sync(sim.creatures),"extreme death region index")
	var thermal:Array=Balance.thermal_bounds(c,"strict")
	var salt:Array=eco.habitat.habitat_profile(c.spec,thermal).salinityPSU
	eco.temperature=(float(thermal[0])+float(thermal[1]))*0.5
	eco.salinity=float(salt[1])+1.0
	var owner=eco.adaptation_experiment
	for i in range(4321):
		owner.begin()
		owner.observe(c,true,"free","natural",eco.temperature,eco.salinity,90.0,95.0,thermal,salt,eco.habitat.water_oxygen_min(c.spec),0.0,0.0,10,sim.vitals_kernel,1.0)
		owner.finish()
	check(float(owner.summary(uid).saltCandidate)>0.0,"prior acclimation exists")
	# Severe shock exceeds the feedback bound. Health is reduced through
	# the actual ecological injury writer before the life transaction.
	Balance.Vitals.set_value(c,Balance.Vitals.HEALTH,0.1,sim.vitals_kernel)
	eco.salinity=float(salt[1])+10.0
	eco.update_water(sim)
	check(float(c.health)==0.0 and float(c.health_history.damage.get("salinity",0.0))>0.0,"actual fatal salt injury")
	sim.life.step(sim,1.0,0.0)
	check(not sim.lifecycle_fault and sim.creatures.is_empty() and sim.life.deaths==1,"actual extreme death commits")
	check(sim.life.lineage[uid].get("death_cause","")=="salinity","fatal source in memorial")
	check(owner.size()==0 and owner.wire_snapshot(sim.creatures,sim.bundled_region_specs).rows.is_empty(),"no surviving adaptation owner")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent(),"extreme death conservation "+str(gate.residual))
	print("ADAPTATION_EXTREME_DEATH "+JSON.stringify({"deaths":sim.life.deaths,"cause":sim.life.lineage[uid].get("death_cause",""),"owners":owner.size(),"residual":gate.residual,"fault":sim.lifecycle_fault,"passed":gate.passed}))

# Actual social graph settlement on identical two-fish fixtures. No
# changes to peer-play capabilities, family relationships or invitations.
func school_trial(active:bool) -> Dictionary:
	OS.set_environment("NEONOCEAN_ADAPTATION_SOCIAL","1" if active else "0")
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"school setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var a:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0)
	var b:Dictionary=sim._register_individual(spec,Vector2(550,300),1.0)
	if a.is_empty() or b.is_empty():
		check(false,"school registration")
		return {}
	var owner=eco.adaptation_experiment
	for i in range(360):
		owner.begin()
		for c in [a,b]:
			owner.observe(c,true,"free","natural",32,44,80,90,[22,31],[30,40],40,0.0,0.0,10,sim.vitals_kernel,1.0)
		owner.finish()
	var live:Dictionary={}
	live[a.uuid]=a
	live[b.uuid]=b
	eco.clock=2.0
	eco.update_social(sim,live)
	var edge:Dictionary=eco.social.relationship(a,b)
	check(edge.get("kind")=="school" and int(edge.get("interactions",0))==1,"real school interaction committed")
	check(sim.graph_consistent(),"school native graph consistent")
	var expected:float=1.6 if active else 2.0
	check(is_equal_approx(float(edge.get("affinity",0.0)),expected-0.1),"bounded school affinity response")
	return {"affinity":edge.get("affinity"),"familiarity":edge.get("familiarity"),"interactions":edge.get("interactions"),"kind":edge.get("kind")}

func school_ab_case() -> void:
	var prior:String=OS.get_environment("NEONOCEAN_ADAPTATION_SOCIAL")
	var baseline:Dictionary=school_trial(false)
	var advanced:Dictionary=school_trial(true)
	if not baseline.is_empty() and not advanced.is_empty():
		check(float(advanced.affinity)<float(baseline.affinity) and float(advanced.familiarity)<float(baseline.familiarity),"actual bounded social plasticity")
		print("ADAPTATION_SCHOOL_AB "+JSON.stringify({"baseline":baseline,"advanced":advanced,"actualGraphSettlement":true,"peerPlayCertified":false}))
	OS.set_environment("NEONOCEAN_ADAPTATION_SOCIAL",prior)

# Keep the established ten-minute fixture separate. Exercise real water,
# life and motion clocks with a mild environmental pulse and recovery.
# No accelerated clocks, no pre-seeded adaptation, no synthetic mass.
func pressure_runtime_case() -> void:
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"pressure runtime setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.predation_enabled=false
	eco.territory_enabled=false
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,450),1.0)
	if c.is_empty():
		check(false,"pressure runtime pilot")
		return
	var thermal:Array=Balance.thermal_bounds(c,"strict")
	var salt:Array=eco.habitat.habitat_profile(c.spec,thermal).salinityPSU
	eco.temperature=(float(thermal[0])+float(thermal[1]))*0.5
	eco.salinity=float(salt[1])+1.0
	var uid:String=str(c.uuid)
	var opening:Dictionary=c.genome.duplicate(true)
	var peak:float=0.0
	var final_load:float=0.0
	var completed:int=0
	var residual:float=0.0
	for i in range(54000):
		if i==18000:
			eco.salinity=(float(salt[0])+float(salt[1]))*0.5
		var previous:int=sim.decision_tick
		sim.tick()
		if sim.lifecycle_fault or sim.decision_tick!=previous+1 or sim.creatures.size()!=1:
			check(false,"pressure runtime committed tick "+str(i))
			break
		completed+=1
		if i%300==299:
			var row:Dictionary=eco.adaptation_experiment.summary(uid)
			if not row.is_empty():
				final_load=float(row.pressureLoad)
				if i<18000:
					peak=maxf(peak,final_load)
			var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			residual=maxf(residual,absf(float(gate.residual)))
			check(gate.passed and sim.graph_consistent(),"pressure runtime resource gate")
	check(completed==54000 and peak>0.0 and final_load<peak and c.genome==opening,"actual pressure and recovery progression")
	print("ADAPTATION_PRESSURE_RUNTIME "+JSON.stringify({"ticks":completed,"exposureSeconds":600,"recoverySeconds":1200,"peak":peak,"final":final_load,"peakResidual":residual,"fullDayCertified":false}))

# Real read-only cognition integration and mode transitions. Use only the
# canonical cognition recorder, resident registration and water owner.
func cognition_mode_boundary_case() -> void:
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"cognition boundary setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.temperature=26.0
	eco.salinity=35.0
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,450),1.0)
	if c.is_empty():
		check(false,"cognition boundary resident")
		return
	var uid:String=str(c.uuid)
	var now:float=Experiment.Cog.clock_for(sim)
	var region:int=Experiment.Regions.cell(c.pos)
	check(sim.cognition.record(c,"danger",c.pos,now,sim.decision_tick),"canonical danger record")
	check(sim.cognition.record(c,"food",c.pos,now,sim.decision_tick),"canonical food record")
	var before:Dictionary=sim.cognition.snapshot(sim.creatures)
	var danger:float=sim.cognition.strength(uid,"danger",region,now)
	var food:float=sim.cognition.strength(uid,"food",region,now)
	check(danger>0.0 and food>0.0,"actual read-only experience available")
	eco.update_water(sim)
	var owner=eco.adaptation_experiment
	var row:Dictionary=owner.summary(uid)
	check(not row.is_empty(),"water owner reads existing experience")
	if not row.is_empty():
		check(is_equal_approx(float(row.localDanger),danger) and is_equal_approx(float(row.localFood),food) and float(row.avoidanceCandidate)>0.0,"actual cognition inputs consumed")
		check(row.evidence=="game_approximation" and int(row.version)==Experiment.VERSION,"model disclosure and version")
	check(sim.cognition.snapshot(sim.creatures)==before,"adaptation cannot mutate cognition memory")
	# Direct water-phase callers must honor the environment gate just as
	# normal clock-driven ticks do. Re-enable without carrying stale scores.
	eco.environment_enabled=false
	eco.update_water(sim)
	check(owner.size()==0,"disabled environment clears existing owner")
	eco.update_water(sim)
	check(owner.size()==0,"disabled direct water cannot form owner")
	eco.environment_enabled=true
	eco.update_water(sim)
	check(owner.size()==1,"natural environment re-enabled")
	sim.life.set_mode("pet")
	eco.update_water(sim)
	check(owner.size()==0,"pet water cannot retain natural adaptation")
	sim.life.set_mode("natural")
	eco.update_water(sim)
	check(owner.size()==1,"natural owner reforms from current inputs")
	sim.life.set_mode("view")
	eco.tick(sim,1.0/30.0)
	check(owner.size()==0,"view tick clears owner")
	check(sim.cognition.snapshot(sim.creatures)==before,"mode changes and water reads preserve cognition memory")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and not sim.lifecycle_fault,"cognition and mode boundary conservation")
	print("ADAPTATION_COGNITION_BOUNDARY "+JSON.stringify({"readOnly":sim.cognition.snapshot(sim.creatures)==before,"danger":danger,"food":food,"ownersInView":owner.size(),"residual":gate.residual,"passed":gate.passed}))

# Real goal gateway with a controlled already-retained exploration plan.
# The dangerous destination is recorded by the existing cognition writer;
# only the initial plan is seeded to make the route cancellation deterministic.
func retained_danger_case() -> void:
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"retained danger setup")
		return
	var scenes=Scenes.new()
	scenes.start(sim)
	sim.micro_runtime.configure(scenes)
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,450),1.0)
	if c.is_empty():
		check(false,"retained danger pilot")
		return
	var uid:String=str(c.uuid)
	var dest:Vector2=c.pos+Vector2(36.0,0.0)
	for i in range(8):
		check(sim.cognition.record(c,"danger",dest,float(i*30),i*900),"retained danger recorded")
	var owner=eco.adaptation_experiment
	for i in range(360):
		owner.begin()
		owner.observe(c,true,"free","natural",26,35,90,95,[22,31],[30,40],40,0.9,0.0,10,sim.vitals_kernel,1.0)
		owner.finish()
	sim.elapsed=210.0
	eco.clock=210.0
	sim.decision_tick=6300
	sim.live[uid]=c
	sim.micro_runtime.begin_tick(sim)
	sim.cognition.begin_tick(sim)
	check(sim.micro_runtime.frame_current(sim),"retained danger real perception frame")
	var before:Dictionary=sim.cognition.snapshot(sim.creatures)
	var plan:Dictionary={"position":dest,"kind":"explore","until":215.0,"score":0.5,"components":{}}
	sim.cognition._plans[uid]=plan.duplicate(true)
	check(sim.cognition.strength(uid,"danger",Experiment.Regions.cell(dest),210.0)>=0.5,"retained destination high danger")
	var rejected:Dictionary=sim.cognition.goal(sim,c,0,6300)
	check(rejected.is_empty() and not sim.cognition._plans.has(uid),"actual goal gateway cancels retained high-risk exploration")
	check(int(sim.cognition.stats().interruptedPlans)>0,"actual interruption receipt")
	check(sim.cognition.snapshot(sim.creatures)==before,"danger rejection leaves experience unchanged")
	# Explicit opt-out must not invoke the adaptation cancellation path.
	OS.set_environment("NEONOCEAN_ADAPTATION_SOCIAL","0")
	sim.cognition._plans[uid]=plan.duplicate(true)
	var baseline:Dictionary=sim.cognition.goal(sim,c,0,6300)
	check(not baseline.is_empty() and bool(baseline.get("retained",false)),"same retained route available with adaptation opt-out")
	OS.unset_environment("NEONOCEAN_ADAPTATION_SOCIAL")
	print("ADAPTATION_RETAINED_DANGER "+JSON.stringify({"rejected":rejected.is_empty(),"baselineRetained":baseline.get("retained",false),"memoryUnchanged":sim.cognition.snapshot(sim.creatures)==before}))

# Verify the migrated thermal calculation through the actual registered
# resident and native vital gateway, not a standalone dictionary only.
# Thermal offset remains the original resident-owned field.
func thermal_owner_audit_case() -> void:
	var sim=Sim.new()
	if not sim.setup(731,false):
		check(false,"thermal audit setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["clownfish"],Vector2(500,450),1.0)
	if c.is_empty():
		check(false,"thermal audit resident")
		return
	var opening:Dictionary=c.duplicate(true)
	var strict:Array=Balance.thermal_bounds(c,"strict")
	var initial_phenotype:Dictionary=sim.life.phenotype_snapshot(sim,c)
	var temp:float=float(strict[1])+1.0
	for i in range(8640):
		Balance.acclimation_step(c,temp,90.0,95.0,"free",10.0,sim.vitals_kernel)
	var shift:float=float(c.thermal_acclimation)
	var expected:float=Model.limit(float(strict[0]),float(strict[1]),Model.capacity(str(c.stage),str(c.spec.shape)))
	check(shift>0.0 and is_equal_approx(shift,expected),"actual owner bounded thermal formation")
	var exposed:Dictionary=sim.life.phenotype_snapshot(sim,c)
	check(is_equal_approx(float(exposed.expressionModifiers.thermalOffsetC),shift) and exposed.genotype==initial_phenotype.genotype,"actual environment-induced reversible phenotype projection")
	check(exposed.expressed.color==initial_phenotype.expressed.color and exposed.expressionModifiers.growthRatio==initial_phenotype.expressionModifiers.growthRatio,"thermal expression never invents hue or growth change")
	check(is_equal_approx(float(opening.energy)-float(c.energy),2.0*shift) and is_equal_approx(float(opening.satiety)-float(c.satiety),shift) and is_equal_approx(float(opening.health)-float(c.health),0.1*shift),"actual thermal vital and health costs")
	check(Balance.thermal_bounds(c,"strict")==strict and c.genome==opening.genome,"canonical thermal policy and genome unchanged")
	var energy:float=float(c.energy)
	for i in range(8640):
		Balance.acclimation_step(c,(float(strict[0])+float(strict[1]))*0.5,90.0,95.0,"free",10.0,sim.vitals_kernel)
	check(is_zero_approx(float(c.thermal_acclimation)) and float(c.energy)==energy,"recovery does not duplicate formation cost")
	var recovered_phenotype:Dictionary=sim.life.phenotype_snapshot(sim,c)
	check(recovered_phenotype.expressionModifiers==initial_phenotype.expressionModifiers and recovered_phenotype.genotype==initial_phenotype.genotype,"actual expression reverses without inherited state modification")
	# Controlled stage/rest projections against the existing renderer and
	# motion functions; no alteration to registered genetic ownership.
	var juvenile:Dictionary=c.duplicate(true)
	juvenile.age_seconds=0.0
	juvenile.stage="juvenile"
	juvenile.resting=false
	var adult:Dictionary=c.duplicate(true)
	adult.age_seconds=float(sim.life.profile(adult)[1])
	adult.stage="adult"
	adult.resting=false
	var j:Dictionary=sim.life.phenotype_snapshot(sim,juvenile)
	var a:Dictionary=sim.life.phenotype_snapshot(sim,adult)
	check(float(j.expressionModifiers.growthRatio)<float(a.expressionModifiers.growthRatio) and is_equal_approx(float(a.expressionModifiers.growthRatio),1.0),"canonical age growth expression")
	check(is_equal_approx(float(j.expressionModifiers.stageRestMotionRatio),0.75) and is_equal_approx(float(a.expressionModifiers.stageRestMotionRatio),1.0),"canonical stage motion expression")
	adult.resting=true
	var resting:Dictionary=sim.life.phenotype_snapshot(sim,adult)
	check(is_equal_approx(float(resting.expressionModifiers.stageRestMotionRatio),0.25) and resting.genotype==j.genotype and a.genotype==j.genotype,"reversible rest expression and stable inherited values")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent(),"thermal migrated owner conservation")
	print("ADAPTATION_THERMAL_OWNER "+JSON.stringify({"shift":shift,"recovered":c.thermal_acclimation,"energyCost":float(opening.energy)-float(c.energy),"residual":gate.residual,"passed":gate.passed}))

# A documentation/interface contract with actual model diagnostics and
# bounded owner admission. Synthetic owner-cap fixture, not a 1000-fish
# simulation or performance certificate.
func foundation_contract_case() -> void:
	var contract:Dictionary=Experiment.scope_contract()
	check(contract.scope==Model.SCOPE and contract.evidence==Model.EVIDENCE and contract.mode=="natural","scientific scope contract")
	check(not contract.geneticEvolution and not contract.empiricallyCalibrated and not contract.independentReviewComplete,"no evolution, calibration or self-approved review claim")
	check(contract.oxygenUnit=="game_index" and contract.vitalsUnit=="game_index" and contract.salinityInputUnit=="PSU" and contract.salinityFeedbackUnit=="normalized_score","explicit units")
	check(contract.canonicalPilotIds==Experiment.PILOT_IDS and contract.feedbackPolicies==["free","fantasy"],"documented canonical pilot and feedback limits")
	contract.canonicalPilotIds.clear()
	check(Experiment.scope_contract().canonicalPilotIds.size()==3,"detached scope metadata")
	var exposure:Dictionary=Model.assess(26,35,80,90,[22,31],[30,40],40)
	check(exposure.evidence==Model.EVIDENCE and not exposure.salinityAcclimationEnabled and not exposure.oxygenAcclimationEnabled,"raw diagnostic cannot claim changed tolerance")
	var owner=Experiment.new()
	var row:Dictionary={"uuid":"bounded","spec":{"id":"clownfish","shape":"fish"},"stage":"adult","health":90.0,"satiety":80.0,"energy":80.0,"genome":{"speed":1.0}}
	owner.begin()
	for i in range(Experiment.MAX_ROWS+1):
		row.uuid="bounded_"+str(i)
		owner.observe(row,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0.0,0.0,10.0,null,1.0)
		# Duplicated identity must not occupy another row or update twice.
		owner.observe(row,true,"free","natural",26,35,80,90,[22,31],[30,40],40,0.0,0.0,10.0,null,1.0)
	owner.finish()
	var stats:Dictionary=owner.runtime_stats()
	check(owner.size()==Experiment.MAX_ROWS and int(stats.passes)==1 and int(stats.observations)==Experiment.MAX_ROWS and int(stats.peakRows)==Experiment.MAX_ROWS,"unique owner capacity enforced")
	check(owner.summary("bounded_"+str(Experiment.MAX_ROWS)).is_empty(),"overflow rejected")
	check(owner.summary("bounded_0").evidence==Model.EVIDENCE,"resident diagnostic consistent disclosure")
	owner.clear()
	check(owner.size()==0,"owner state can be cleared")
	print("ADAPTATION_FOUNDATION_CONTRACT "+JSON.stringify({"scope":Experiment.scope_contract(),"capacityStats":stats,"syntheticCapacityOnly":true}))

# Existing life RNG and actual birth transaction, with controlled terminal
# incubation rather than pretending to simulate the complete gestation.
func evolution_foundation_case() -> void:
	var sim=Sim.new()
	if not sim.setup(912,false):
		check(false,"evolution setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.predation_enabled=false
	eco.temperature=26.0
	eco.salinity=35.0
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var a:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0)
	var b:Dictionary=sim._register_individual(spec,Vector2(520,300),1.0)
	if a.is_empty() or b.is_empty():
		check(false,"evolution parents")
		return
	var genetics=sim.life.Genetics
	a.sex="female"
	b.sex="male"
	for c in [a,b]:
		sim.life.update_lineage_field(str(c.uuid),"sex",str(c.sex))
		Balance.Vitals.set_value(c,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.ENERGY,90.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		c.age_seconds=float(sim.life.profile(c)[1])*1.2
		c.cooldown_until=0.0
		c.action="cruise"
		eco.balance.feed(c,0.5,true,eco)
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"evolution opening graph")
	check(a.genome.is_read_only() and b.genome.is_read_only(),"registered lifetime genomes read-only")
	var opening_a:Dictionary=a.genome.duplicate(true)
	var opening_b:Dictionary=b.genome.duplicate(true)
	check(not opening_a.is_read_only() and not opening_b.is_read_only(),"detached inherited copies editable")
	eco.update_water(sim)
	var projection:Dictionary=sim.life.phenotype_snapshot(sim,a)
	check(not projection.is_empty() and genetics.equal_genome(projection.genotype,opening_a) and not projection.acquired.is_empty(),"actual detached phenotype and acquired state")
	projection.genotype.speed=9.0
	check(genetics.equal_genome(a.genome,opening_a),"projection cannot modify genome")
	var altered:Dictionary=a.duplicate(true)
	altered.genome.speed=1.3 if float(a.genome.speed)!=1.3 else 0.7
	check(sim.life.phenotype_snapshot(sim,altered).is_empty(),"phenotype rejects conflicting detached genome against registered authority")
	altered=a.duplicate(true)
	altered.uuid="unregistered"
	check(sim.life.phenotype_snapshot(sim,altered).is_empty(),"phenotype rejects unregistered projection")
	check(genetics.equal_genome(a.genome,opening_a) and sim.graph_consistent(),"rejected projection leaves graph and genome intact")
	# Same inherited inputs and RNG state give exact results without mutating
	# either parent; the controlled fixture restores the test RNG afterwards.
	var rng_open:int=sim.life.rng.state
	var old_rate:float=sim.life.mutation_rate
	sim.life.mutation_rate=0.0
	var first:Dictionary=sim.life.inherit(opening_a,opening_b,spec)
	sim.life.rng.state=rng_open
	var second:Dictionary=sim.life.inherit(opening_a,opening_b,spec)
	check(genetics.equal_genome(first,second) and not first.mutated,"exact inheritance replay")
	for key in genetics.KEYS:
		check(float(first[key])>=minf(float(opening_a[key]),float(opening_b[key])) and float(first[key])<=maxf(float(opening_a[key]),float(opening_b[key])),"nonmutated parent interval "+key)
	sim.life.rng.state=rng_open
	sim.life.mutation_rate=old_rate
	var invalid:Dictionary=first.duplicate(true)
	invalid.speed=9.0
	var old_id:int=sim.next_id
	var old_world_rng:int=sim.rng.state
	var rejected:Dictionary=sim._register_individual(spec,a.pos,1.0,[a.uuid,b.uuid],invalid,1)
	check(rejected.is_empty() and sim.next_id==old_id and sim.rng.state==old_world_rng and sim.life.births==0,"invalid birth rejected before ID and RNG")
	eco.balance.grow("zoo",300.0,true)
	sim.life.mutation_rate=0.0
	if not sim.life.start_brood(sim,a,b,1):
		check(false,"actual natural brood reservation")
		return
	check(sim.life.reserved_count()==1,"reserved one offspring")
	var brood:Dictionary=sim.life._broods[0]
	check(genetics.equal_genome(brood.genome_a,opening_a) and genetics.equal_genome(brood.genome_b,opening_b),"conception snapshots parent genomes")
	check(genetics.valid_parent_sources(brood,sim.life.lineage),"actual parent provenance")
	var tampered:Dictionary=brood.duplicate(true)
	tampered.genome_a.speed=1.3 if float(opening_a.speed)!=1.3 else 0.7
	check(not genetics.valid_parent_sources(tampered,sim.life.lineage),"tampered conception source rejected")
	# Force no viable donors through the canonical vital gateway. Actual
	# reserved birth must fail before touching the ID, RNG, ledger or graph.
	var a_health:float=float(a.health)
	var b_health:float=float(b.health)
	Balance.Vitals.set_value(a,Balance.Vitals.HEALTH,0.0,sim.vitals_kernel)
	Balance.Vitals.set_value(b,Balance.Vitals.HEALTH,0.0,sim.vitals_kernel)
	var material_before:Dictionary=eco.balance.state()
	var graph_before:Dictionary=sim.life.lineage.duplicate(true)
	var id_before:int=sim.next_id
	var world_rng_before:int=sim.rng.state
	var life_rng_before:int=sim.life.rng.state
	var refused:Dictionary=sim.spawn_child(spec,a.pos,[a.uuid,b.uuid],first,1,"Hatch!",brood)
	check(refused.is_empty() and sim.next_id==id_before and sim.rng.state==world_rng_before and sim.life.rng.state==life_rng_before and sim.life.reserved_count()==1 and sim.life.births==0,"unfunded reserved birth atomic RNG and reservation")
	check(eco.balance.state()==material_before and sim.life.lineage==graph_before and sim.graph_consistent() and not sim.lifecycle_fault,"unfunded reserved birth atomic resources and lineage")
	Balance.Vitals.set_value(a,Balance.Vitals.HEALTH,a_health,sim.vitals_kernel)
	Balance.Vitals.set_value(b,Balance.Vitals.HEALTH,b_health,sim.vitals_kernel)
	if brood.has("remaining_biological"):
		sim.life.update_brood_field(0,"remaining_biological",1.0)
	else:
		sim.life.update_brood_field(0,"due",sim.life.clock)
	sim.life.step(sim,1.0,1.0)
	check(sim.life.births==1 and sim.creatures.size()==3 and sim.life.reserved_count()==0 and not sim.lifecycle_fault,"actual funded terminal birth")
	if sim.creatures.size()!=3:
		return
	var child:Dictionary=sim.creatures[2]
	check(child.generation==1 and child.parents==[a.uuid,b.uuid] and child.uuid!=a.uuid and child.uuid!=b.uuid,"actual generation and parent identity")
	check(genetics.equal_genome(child.genome,sim.life.lineage[child.uuid].genome) and genetics.equal_genome(a.genome,opening_a) and genetics.equal_genome(b.genome,opening_b),"committed lineage genome and immutable parents")
	check(eco.adaptation_experiment.summary(str(child.uuid)).is_empty(),"no acquired parent state inherited")
	var report:Dictionary=sim.life.evolution_report(sim)
	check(report.inconsistentRows==0 and report.missingLivingRows==0 and report.cohorts["neon_fish:0"].retainedOffspringLinks==2 and report.cohorts["neon_fish:1"].birthsWithParents==1,"actual cohort birth accounting")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent(),"evolution funded birth resource gate")
	var scenes=Scenes.new()
	scenes.start(sim)
	var snapshot:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes),"",true,true))
	var diagnostic:Dictionary={}
	var restored=Snapshot.prepare(sim,snapshot,false,diagnostic)
	check(restored!=null,"evolution canonical snapshot "+str(diagnostic))
	if restored!=null:
		for resident in restored.creatures:
			check(resident.genome.is_read_only(),"restored genome lifetime read-only")
		var replay:Dictionary=restored.life.evolution_report(restored)
		check(replay==report,"derived cohort report restores without new saved fields: "+JSON.stringify({"opening":report,"restored":replay}) if replay!=report else "derived cohort report restores without new saved fields")
		# Reconstruct the same cohort with opposite insertion order; all
		# derived values, not just counts, must be identical.
		var reversed:Dictionary={}
		var keys:Array=sim.life.lineage.keys()
		keys.reverse()
		for uid in keys:
			reversed[uid]=sim.life.lineage[uid]
		check(genetics.cohort_report(sim.creatures,reversed)==report,"cohort insertion order independent")
	var mismatch:Dictionary=snapshot.duplicate(true)
	var conflicting:Dictionary=mismatch.world.creatures[0]
	conflicting.genome.speed=1.3 if float(conflicting.genome.speed)!=1.3 else 0.7
	genetics.capture_exact(conflicting,"genome")
	var mismatch_diagnostic:Dictionary={}
	check(Snapshot.prepare(sim,mismatch,false,mismatch_diagnostic)==null and mismatch_diagnostic.get("reason")=="resident_lineage_genome_mismatch","individually valid but inconsistent genome rejected before restore")
	check(sim.life.evolution_report(sim)==report and sim.graph_consistent(),"rejected genotype restore leaves live owner unchanged")
	print("ADAPTATION_EVOLUTION_BIRTH "+JSON.stringify({"births":sim.life.births,"generation":child.generation,"parentLinks":report.cohorts["neon_fish:0"].retainedOffspringLinks,"residual":gate.residual,"passed":gate.passed,"fullGestationCertified":false}))
	# Use the same registered-arrival entry used by ecological migration,
	# but no claim that the stochastic migration scheduler ran in this fixture.
	var arrival:Dictionary=sim._spawn_individual(spec,Vector2(580,300),1.0,[],{},0,true,true)
	check(not arrival.is_empty(),"arrival registration")
	if arrival.is_empty():
		return
	var arrived:Dictionary=sim.life.evolution_report(sim)
	check(arrived.cohorts["neon_fish:0"].origins.immigration==1 and arrived.cohorts["neon_fish:0"].origins.founder==2 and arrived.cohorts["neon_fish:1"].origins.birth==1,"explicit registered origin classification")
	var victim:String=str(a.uuid)
	# Reacquire the live resident from the canonical roster after the
	# checkpoint and birth transaction. Explicitly check fatal opening.
	var target:Dictionary={}
	for resident in sim.creatures:
		if resident.uuid==victim:
			target=resident
			break
	if target.is_empty():
		check(false,"death target still registered")
		return
	var bucket:int=genetics.trait_bucket("speed",float(target.genome.speed))
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	check(sim.region_index.sync(sim.creatures),"death region sync")
	Balance.Vitals.set_value(target,Balance.Vitals.HEALTH,0.1,sim.vitals_kernel)
	Balance.Health.injury(target,"salinity",1.0,0.0,sim.vitals_kernel)
	check(float(target.health)==0.0 and not bool(target.protected) and sim.life.natural_death,"actual fatal opening "+str({"health":target.health,"protected":target.protected,"mode":sim.life.mode,"naturalDeath":sim.life.natural_death}))
	sim.life.step(sim,1.0,0.0)
	var closed:Dictionary=sim.life.evolution_report(sim)
	check(sim.life.deaths==1 and not sim.lifecycle_fault and sim.life.lineage[victim].get("death_cause","")=="salinity","real natural death for trait outcome")
	check(closed.cohorts["neon_fish:0"].deaths==1 and closed.cohorts["neon_fish:0"].traitOutcomes.speed[bucket].deaths==1,"actual trait-stratified death")
	check(closed.cohorts["neon_fish:0"].retainedOffspringLinks==2 and not closed.causalSelectionMeasured,"actual retained reproductive links not causal fitness")
	var final_gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(final_gate.passed and sim.graph_consistent(),"birth arrival death conservation")
	var selection:Dictionary=sim.life.selection_report(sim)
	check(not selection.has("error") and selection.groups["neon_fish:0"].samples.deaths.count==1 and selection.groups["neon_fish:0"].samples.recordedParents.count==2,"actual selection outcome groups")
	print("ADAPTATION_EVOLUTION_OUTCOMES "+JSON.stringify({"deaths":sim.life.deaths,"arrivals":closed.cohorts["neon_fish:0"].origins.immigration,"traitDeathBin":bucket,"residual":final_gate.residual,"passed":final_gate.passed,"causalSelectionMeasured":false}))
	# Generation 2: unrelated immigrant and first-generation offspring.
	# Deliberate fixture maturation and terminal gestation, not full lifespan.
	var next_parents:Array=[]
	for resident in sim.creatures:
		if resident.uuid in [child.uuid,arrival.uuid]:
			next_parents.append(resident)
	if next_parents.size()!=2:
		check(false,"second generation parents")
		return
	var mother:Dictionary=next_parents[0]
	var father:Dictionary=next_parents[1]
	mother.sex="female"
	father.sex="male"
	sim.life.breeding_enabled=true
	for resident in next_parents:
		sim.life.update_lineage_field(str(resident.uuid),"sex",str(resident.sex))
		resident.age_seconds=float(sim.life.profile(resident)[1])*1.2
		resident.stage="adult"
		resident.cooldown_until=0.0
		resident.action="cruise"
		Balance.Vitals.set_value(resident,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.ENERGY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		eco.balance.feed(resident,1.0,true,eco)
	eco.balance.grow("zoo",300.0,true)
	check(sim.life.unrelated(mother,father),"second-generation unrelated parents")
	if not sim.life.start_brood(sim,mother,father,1):
		check(false,"second-generation natural reservation")
		return
	var second_brood:Dictionary=sim.life.broods[0]
	if second_brood.has("remaining_biological"):
		sim.life.update_brood_field(0,"remaining_biological",1.0)
	else:
		sim.life.update_brood_field(0,"due",sim.life.clock)
	sim.life.step(sim,1.0,1.0)
	var second_report:Dictionary=sim.life.evolution_report(sim)
	check(sim.life.births==2 and sim.life.reserved_count()==0 and second_report.cohorts.has("neon_fish:2"),"actual second-generation funded birth")
	var second_gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(second_gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"two-generation resource gate")
	print("ADAPTATION_EVOLUTION_GENERATIONS "+JSON.stringify({"births":sim.life.births,"generation2":second_report.cohorts.has("neon_fish:2"),"residual":second_gate.residual,"passed":second_gate.passed,"controlledMaturation":true}))

# Actual registered population fills the same species quota used by
# automatic courtship. Direct conception must not bypass it.
func evolution_capacity_case() -> void:
	var sim=Sim.new()
	if not sim.setup(932,false):
		check(false,"capacity evolution setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.balance.set_flags(4)
	eco.predation_enabled=false
	eco.temperature=26.0
	eco.salinity=35.0
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var founders:int=maxi(2,int(spec.get("count",2)))
	var quota:int=founders+maxi(2,ceili(float(founders)*0.25))
	var residents:Array=[]
	for i in range(quota):
		var c:Dictionary=sim._register_individual(spec,Vector2(500+i*5,300),1.0)
		if c.is_empty():
			check(false,"capacity register resident")
			return
		residents.append(c)
	var a:Dictionary=residents[0]
	var b:Dictionary=residents[1]
	a.sex="female"
	b.sex="male"
	for c in [a,b]:
		sim.life.update_lineage_field(str(c.uuid),"sex",str(c.sex))
		c.age_seconds=float(sim.life.profile(c)[1])*1.2
		c.stage="adult"
		c.cooldown_until=0.0
		c.action="cruise"
		Balance.Vitals.set_value(c,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.ENERGY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(c,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		eco.balance.feed(c,0.5,true,eco)
	eco.balance.grow("zoo",300.0,true)
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"capacity opening graph")
	check(sim.life.conception_condition(a) and sim.life.conception_condition(b) and sim.life.unrelated(a,b),"capacity eligible parents")
	check(sim.life.breeding_habitat(a,eco) and sim.life.breeding_habitat(b,eco),"capacity viable habitat")
	check(sim.life.species_quota_room(sim,a,quota)==0 and sim.life.species_quota_room(sim,a,quota-1)==1,"shared quota at and below limit")
	var before:Dictionary=eco.balance.state()
	var graph:Dictionary=sim.life.lineage.duplicate(true)
	var energy:float=float(a.energy)
	var rng_state:int=sim.life.rng.state
	check(not sim.life.start_brood(sim,a,b,1),"direct natural conception cannot bypass species quota")
	check(not sim.life.start_brood(sim,a,b,1,{"a":a.uuid,"b":b.uuid,"count":1}),"forged reservation cannot credit quota")
	check(sim.life.reserved_count()==0 and sim.life.rng.state==rng_state and a.energy==energy and eco.balance.state()==before and sim.life.lineage==graph,"quota rejection has no genetic vital graph or material side effects")
	var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"capacity rejection six-pool conservation")
	print("ADAPTATION_EVOLUTION_CAPACITY "+JSON.stringify({"population":sim.creatures.size(),"quota":quota,"reservations":sim.life.reserved_count(),"residual":gate.residual,"passed":gate.passed}))

# Drive the existing ten-second resource scheduler, not the direct
# immigration registration API. Follow the actual migrant into a funded
# descendant using the canonical conception and birth transactions.
# Existing parent identity must survive; a not-yet-created child's UUID is
# generated by independent Crypto entropy and is deliberately not replayed.
func hereditary_birth_outcome(sim,child:Dictionary) -> Dictionary:
	return {"parents":child.parents.duplicate(),"generation":child.generation,"genome":child.genome.duplicate(true),"sex":child.sex,"births":sim.life.births,"clock":sim.life.clock,"lifeRng":str(sim.life.rng.state),"worldRng":str(sim.rng.state)}

func evolution_migration_case(full_gestation:bool=false,resume_checkpoint:bool=false) -> void:
	var sim=Sim.new()
	if not sim.setup(941,false):
		check(false,"migration evolution setup")
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.predation_enabled=false
	eco.temperature=26.0
	eco.salinity=35.0
	eco.oxygen=90.0
	eco.quality=95.0
	var balance=eco.balance
	balance.set_flags(4)
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var founder:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0)
	if founder.is_empty():
		check(false,"migration founder registration")
		return
	var original:Dictionary=founder.genome.duplicate(true)
	var genetics=sim.life.Genetics
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"migration opening graph")
	for key in balance.individual_stock_options(founder):
		balance.grow(key,300.0,true)
	check(sim.regional_available(spec.id) and balance.supports_recruitment(spec,eco),"migration canonical habitat and stock preconditions")
	var revision:int=sim.population_revision
	# Twelve genuine resource passes in a closed boundary: no arrivals.
	for i in range(12):
		balance.step(sim,eco)
	check(balance.immigrants==0 and sim.creatures.size()==1 and sim.population_revision==revision,"closed boundary rejects scheduled migration")
	# Opening the existing boundary permits the already due scheduler pass.
	balance.set_flags(5)
	balance.step(sim,eco)
	check(balance.immigrants==1 and sim.creatures.size()==2 and sim.population_revision==revision+1,"actual scheduled migration commits one arrival")
	if sim.creatures.size()!=2:
		return
	var migrant:Dictionary={}
	for resident in sim.creatures:
		if resident.uuid!=founder.uuid:
			migrant=resident
	if migrant.is_empty():
		check(false,"migration identity")
		return
	check(migrant.birth_origin=="immigration" and migrant.parents.is_empty() and migrant.generation==0 and genetics.valid_genome(migrant.genome),"actual immigrant inherited-source identity")
	check(migrant.sex!=founder.sex and sim.life.lineage[migrant.uuid].origin=="immigration","actual immigrant opposite sex and lineage origin")
	check(genetics.equal_genome(founder.genome,original) and not genetics.equal_genome(migrant.genome,original),"new game trait variation without rewriting founder")
	var migrant_genome:Dictionary=migrant.genome.duplicate(true)
	var a:Dictionary=founder if founder.sex=="female" else migrant
	var b:Dictionary=migrant if founder.sex=="female" else founder
	for resident in [a,b]:
		resident.age_seconds=float(sim.life.profile(resident)[1])*1.2
		resident.stage="adult"
		resident.cooldown_until=0.0
		resident.action="cruise"
		Balance.Vitals.set_value(resident,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.ENERGY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		balance.feed(resident,0.5,true,eco)
	balance.grow("zoo",300.0,true)
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"migration parent graph")
	sim.life.mutation_rate=0.0
	if not sim.life.start_brood(sim,a,b,1):
		check(false,"actual migrant parent conception")
		return
	var brood:Dictionary=sim.life.broods[0]
	check(genetics.valid_parent_sources(brood,sim.life.lineage),"migrant parent exact source")
	var gestation_ticks:int=0
	var checkpoint_remaining:float=-1.0
	var checkpoint_wire:Dictionary={}
	var baseline:Dictionary={}
	var saved_parents:Array=[]
	var saved_a:Dictionary={}
	var saved_b:Dictionary={}
	var saved_life_rng:int=0
	var saved_world_rng:int=0
	var saved_clock:float=0.0
	var founder_id:String=str(founder.uuid)
	var migrant_id:String=str(migrant.uuid)
	var original_duration:float=float(brood.get("remaining_biological",0.0))
	if full_gestation:
		# Exercise the entire authored biological duration at the supported
		# reproduction scale, not a forced terminal due/remaining override.
		# Controlled food support uses the existing material-accounted gateway;
		# this is a life/resource subsystem test, not a full motion/environment soak.
		var scale:float=sim.life.MAX_REPRODUCTION_SCALE
		var steps:int=ceili(original_duration/scale)
		check(original_duration>0.0 and steps>1 and steps<=10000,"complete gestation duration bounded fixture")
		if steps<=1 or steps>10000:
			return
		balance.set_flags(4)
		sim.life.time_scale=int(scale)
		sim.life.breeding_enabled=false
		for i in range(steps):
			if i%10==0:
				balance.step(sim,eco)
			if i%60==0:
				for resident in [a,b]:
					if float(resident.get("digest",0.0))<20.0:
						balance.feed(resident,0.5,true,eco)
			sim.life.step(sim,scale,scale)
			gestation_ticks+=1
			if i<steps-1 and (sim.life.births!=0 or sim.life.reserved_count()!=1):
				check(false,"complete gestation must not deliver or lose reservation early")
				return
			if resume_checkpoint and gestation_ticks==floori(float(steps)*0.5):
				# Both branches share actual existing parent UUIDs and the
				# same pending brood. Never compare independently seeded
				# worlds: production UUIDs use Crypto, not Life RNG.
				var pending:Dictionary=sim.life.broods[0]
				checkpoint_remaining=float(pending.remaining_biological)
				saved_parents=pending.parents.duplicate()
				saved_a=pending.genome_a.duplicate(true)
				saved_b=pending.genome_b.duplicate(true)
				saved_life_rng=sim.life.rng.state
				saved_world_rng=sim.rng.state
				saved_clock=sim.life.clock
				# Persist the exact original renderer serialization. Parsing
				# through Godot JSON turns integer fields into float Variants.
				# The restored branch still exercises the JSON parser.
				var original_wire:String=JSON.stringify(Snapshot.capture(sim,Scenes.new()),"",true,true)
				checkpoint_wire=JSON.parse_string(original_wire)
				check(checkpoint_wire.life.broods.size()==1 and checkpoint_wire.life.broods[0].has("genome_aF64") and checkpoint_wire.life.broods[0].has("genome_bF64"),"midgestation exact parent wire")
				# Explicit CI-only output: export the actual generated wire,
				# never a fabricated fixture or a user's active save.
				var fixture_path:String=OS.get_environment("NEONOCEAN_ADAPTATION_FIXTURE")
				if not fixture_path.is_empty():
					var fixture:=FileAccess.open(fixture_path,FileAccess.WRITE)
					if fixture==null:
						check(false,"OTA fixture output unavailable")
						return
					fixture.store_string(original_wire)
					var write_error:int=fixture.get_error()
					fixture.close()
					check(write_error==OK,"OTA fixture write completed")
		if resume_checkpoint:
			if sim.life.births!=1 or sim.creatures.size()!=3 or checkpoint_wire.is_empty():
				check(false,"uninterrupted branch and shared checkpoint")
				return
			baseline=hereditary_birth_outcome(sim,sim.creatures[2])
			var baseline_gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			check(baseline_gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"uninterrupted branch conservation")
			var diagnostic:Dictionary={}
			if not Snapshot.restore(sim,checkpoint_wire,diagnostic):
				check(false,"midgestation actual adoption "+str(diagnostic))
				return
			eco=sim.ecology
			balance=eco.balance
			founder={}
			migrant={}
			for resident in sim.creatures:
				if resident.uuid==founder_id:
					founder=resident
				elif resident.uuid==migrant_id:
					migrant=resident
			if founder.is_empty() or migrant.is_empty() or sim.life.broods.size()!=1:
				check(false,"midgestation restore identity and single reservation")
				return
			a=founder if founder.sex=="female" else migrant
			b=migrant if founder.sex=="female" else founder
			var resumed:Dictionary=sim.life.broods[0]
			check(float(resumed.remaining_biological)==checkpoint_remaining and checkpoint_remaining>0.0 and float(sim.life.clock)==saved_clock and sim.life.reserved_count()==1,"midgestation exact countdown and reservation")
			check(resumed.parents==saved_parents and genetics.equal_genome(resumed.genome_a,saved_a) and genetics.equal_genome(resumed.genome_b,saved_b) and genetics.valid_parent_sources(resumed,sim.life.lineage),"midgestation exact genetic sources")
			check(founder.genome.is_read_only() and migrant.genome.is_read_only() and sim.life.rng.state==saved_life_rng and sim.rng.state==saved_world_rng,"midgestation RNG and immutable resident views")
			var restored_gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			check(restored_gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"midgestation restored six-pool and graph")
			# Resume the identical external support schedule at the same
			# tick index. No extra feeds or shortened gestation.
			gestation_ticks=floori(float(steps)*0.5)
			for i in range(gestation_ticks,steps):
				if i%10==0:
					balance.step(sim,eco)
				if i%60==0:
					for resident in [a,b]:
						if float(resident.get("digest",0.0))<20.0:
							balance.feed(resident,0.5,true,eco)
				sim.life.step(sim,scale,scale)
				gestation_ticks+=1
				if i<steps-1 and (sim.life.births!=0 or sim.life.reserved_count()!=1):
					check(false,"restored gestation must not deliver or lose reservation early")
					return
		if sim.life.births!=1 or sim.life.reserved_count()!=0:
			var diagnostic_broods:Array=[]
			for pending in sim.life.broods:
				diagnostic_broods.append({"remaining":pending.get("remaining_biological"),"blocked":pending.get("blocked_reason"),"count":pending.get("count"),"generationType":typeof(pending.get("generation")),"validParents":genetics.valid_parent_sources(pending,sim.life.lineage)})
			var donors:Array=[]
			for resident in [a,b]:
				donors.append({"health":resident.health,"digestMass":resident.get("digest_mass",0.0),"bodyMass":Balance.structural_mass(resident),"bodyTarget":Balance.body_target(resident)})
			print("ADAPTATION_GESTATION_BLOCKED "+JSON.stringify({"resumed":resume_checkpoint,"births":sim.life.births,"broods":diagnostic_broods,"donors":donors,"graphConsistent":sim.graph_consistent(),"nativeBirth":balance.native_lifecycle_available(sim,"birth_graph_commit"),"fault":sim.lifecycle_fault}))
		check(sim.life.births==1 and sim.life.reserved_count()==0,"complete authored duration delivered")
	else:
		if brood.has("remaining_biological"):
			sim.life.update_brood_field(0,"remaining_biological",1.0)
		else:
			sim.life.update_brood_field(0,"due",sim.life.clock)
		sim.life.step(sim,1.0,1.0)
	check(sim.life.births==1 and sim.creatures.size()==3 and sim.life.reserved_count()==0,"funded descendant of scheduled migrant")
	if sim.creatures.size()!=3:
		return
	var child:Dictionary=sim.creatures[2]
	check(child.parents.has(migrant.uuid) and child.parents.has(founder.uuid) and child.generation==1,"committed gene flow through parent link")
	check(genetics.equal_genome(migrant.genome,migrant_genome) and genetics.equal_genome(founder.genome,original),"gene flow preserves parents")
	if not child.genome.mutated:
		for key in genetics.KEYS:
			check(float(child.genome[key])>=minf(float(original[key]),float(migrant_genome[key])) and float(child.genome[key])<=maxf(float(original[key]),float(migrant_genome[key])),"migrant descendant inherited interval "+key)
	var report:Dictionary=sim.life.evolution_report(sim)
	check(report.cohorts["neon_fish:0"].origins.immigration==1 and report.cohorts["neon_fish:1"].birthsWithParents==1,"actual gene-flow cohort accounting")
	var gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"scheduled migration and descendant six-pool conservation")
	if resume_checkpoint:
		var outcome:Dictionary=hereditary_birth_outcome(sim,child)
		check(checkpoint_remaining>0.0 and not baseline.is_empty(),"midgestation comparison has uninterrupted baseline")
		check(outcome==baseline,"midgestation resume exact hereditary outcome and RNG: "+JSON.stringify({"baseline":baseline,"resumed":outcome}) if outcome!=baseline else "midgestation resume exact hereditary outcome and RNG")
	check(str(child.uuid).length()==36 and not child.parents.has(child.uuid) and sim.life.lineage.has(child.uuid),"new cryptographic UUID is unique in committed lineage")
	print("ADAPTATION_EVOLUTION_MIGRATION "+JSON.stringify({"scheduledArrivals":balance.immigrants,"descendants":sim.life.births,"residual":gate.residual,"passed":gate.passed,"terminalGestation":not full_gestation,"fullGestationTicks":gestation_ticks,"authoredDuration":original_duration,"checkpointRestored":resume_checkpoint,"checkpointRemaining":checkpoint_remaining}))
	if full_gestation and not resume_checkpoint:
		evolution_second_full_generation(sim,child,spec)

# Continue the first full gestation into a second complete gestation.
# Maturation and the independent founder are controlled openings; all
# gestation time, feeding, birth/death settlement and lineage are real
# lifecycle/resource transactions. Never call this an autonomous lifetime.
func evolution_second_full_generation(sim,first_child:Dictionary,spec:Dictionary) -> void:
	var eco=sim.ecology
	var balance=eco.balance
	var genetics=sim.life.Genetics
	var first_id:String=str(first_child.uuid)
	var first_genome:Dictionary=first_child.genome.duplicate(true)
	var full_maturation:bool=OS.get_environment("NEONOCEAN_ADAPTATION_FULL_MATURATION")=="1"
	var maturation_steps:int=0
	var maturation_residual:float=0.0
	if full_maturation:
		# This is the actual G1 child from the prior complete gestation.
		# No age/stage jump, offline-age compensation or direct vital reset.
		# Life scale 365 is already supported; food is ledger-funded at
		# the existing deterministic support cadence. Reproduction stays
		# disabled until this maturation stage finishes.
		var maturity:float=float(sim.life.profile(first_child)[1])
		var initial_age:float=float(first_child.age_seconds)
		var age_scale:float=365.0
		var expected_steps:int=ceili((maturity-initial_age)/age_scale)
		if initial_age!=0.0 or first_child.stage!="juvenile" or expected_steps<=1 or expected_steps>50000:
			check(false,"full maturation valid newborn opening")
			return
		sim.life.time_scale=int(age_scale)
		for i in range(expected_steps):
			if i%10==0:
				balance.step(sim,eco)
			if i%60==0:
				for resident in sim.creatures:
					if float(resident.get("digest",0.0))<20.0:
						balance.feed(resident,0.5,true,eco)
			sim.life.step(sim,age_scale,0.0)
			maturation_steps+=1
			if sim.lifecycle_fault or sim.life.deaths!=0 or sim.life.births!=1 or not sim.life.lineage.has(first_id):
				check(false,"full maturation unexpected lifecycle outcome at "+str(i))
				return
			if i%600==0 or i==expected_steps-1:
				var material_gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
				maturation_residual=maxf(maturation_residual,absf(float(material_gate.residual)))
				if not material_gate.passed or not sim.graph_consistent() or not genetics.equal_genome(first_child.genome,first_genome):
					check(false,"full maturation conservation or genome at "+str(i))
					return
			if i<expected_steps-1 and first_child.stage!="juvenile":
				check(false,"full maturation early adult stage")
				return
		if first_child.stage!="adult" or float(first_child.age_seconds)<maturity or float(first_child.age_seconds)>=maturity+age_scale:
			check(false,"full maturation authored adult boundary")
			return
		sim.life.time_scale=int(sim.life.MAX_REPRODUCTION_SCALE)
		print("ADAPTATION_EVOLUTION_FULL_MATURATION "+JSON.stringify({"steps":maturation_steps,"initialAge":initial_age,"finalAge":first_child.age_seconds,"authoredMaturity":maturity,"maximumResidual":maturation_residual,"passed":true,"controlledFeeding":true,"directAgeOverride":false}))
	var newcomer:Dictionary=sim._spawn_individual(spec,Vector2(550,300),1.0,[],{},0,true,true)
	if newcomer.is_empty():
		check(false,"second full generation independent immigrant")
		return
	var newcomer_genome:Dictionary=newcomer.genome.duplicate(true)
	var mother:Dictionary=first_child if first_child.sex=="female" else newcomer
	var father:Dictionary=newcomer if first_child.sex=="female" else first_child
	mother.sex="female"
	father.sex="male"
	for resident in [mother,father]:
		sim.life.update_lineage_field(str(resident.uuid),"sex",str(resident.sex))
		if not full_maturation or resident.uuid!=first_id:
			resident.age_seconds=float(sim.life.profile(resident)[1])*1.2
			resident.stage="adult"
		resident.cooldown_until=0.0
		resident.action="cruise"
		Balance.Vitals.set_value(resident,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.ENERGY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		balance.feed(resident,0.5,true,eco)
	balance.grow("zoo",300.0,true)
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent() and sim.life.unrelated(mother,father),"second full generation opening")
	sim.life.breeding_enabled=true
	if not sim.life.start_brood(sim,mother,father,1):
		check(false,"second full generation natural conception")
		return
	sim.life.breeding_enabled=false
	var duration:float=float(sim.life.broods[0].get("remaining_biological",0.0))
	var scale:float=sim.life.MAX_REPRODUCTION_SCALE
	var steps:int=ceili(duration/scale)
	if steps<=1 or steps>10000:
		check(false,"second full generation authored duration")
		return
	var maximum_residual:float=0.0
	for i in range(steps):
		if i%10==0:
			balance.step(sim,eco)
		if i%60==0:
			for resident in sim.creatures:
				if float(resident.get("digest",0.0))<20.0:
					balance.feed(resident,0.5,true,eco)
		sim.life.step(sim,scale,scale)
		if i<steps-1 and (sim.life.births!=1 or sim.life.reserved_count()!=1):
			check(false,"second generation early delivery or lost reservation")
			return
		if i%300==0 or i==steps-1:
			var periodic:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			maximum_residual=maxf(maximum_residual,absf(float(periodic.residual)))
			if not periodic.passed or not sim.graph_consistent() or sim.lifecycle_fault:
				check(false,"second full generation periodic conservation "+str(i))
				return
	if sim.life.births!=2 or sim.life.reserved_count()!=0 or sim.creatures.size()!=5:
		check(false,"second full generation delivered")
		return
	var grandchild:Dictionary=sim.creatures[-1]
	check(grandchild.generation==2 and grandchild.parents.has(first_id) and grandchild.parents.has(newcomer.uuid),"second complete generation registered")
	check(genetics.equal_genome(first_child.genome,first_genome) and genetics.equal_genome(newcomer.genome,newcomer_genome),"second generation parent genomes unchanged")
	# Exercise actual age-related natural death, not a manual lineage
	# edit, in the same two-generation world. Age opening is controlled.
	first_child.age_seconds=Balance.lifespan(first_child,float(sim.life.profile(first_child)[2]))
	sim.life.step(sim,1.0,0.0)
	var report:Dictionary=sim.life.evolution_report(sim)
	var selection:Dictionary=sim.life.selection_report(sim)
	var final_gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(sim.life.deaths==1 and sim.life.lineage[first_id].get("death_at")!=null and report.cohorts["neon_fish:1"].deaths==1 and report.cohorts["neon_fish:2"].birthsWithParents==1,"second generation natural age death and retained ancestry")
	check(selection.groups["neon_fish:1"].samples.offspringWeightedParents.count==1 and selection.groups["neon_fish:0"].samples.offspringWeightedParents.count==3,"actual two-generation reproductive contribution accounting")
	check(final_gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"second generation post-death conservation")
	print("ADAPTATION_EVOLUTION_TWO_FULL_GENERATIONS "+JSON.stringify({"births":sim.life.births,"deaths":sim.life.deaths,"secondGestationTicks":steps,"maximumPeriodicResidual":maximum_residual,"finalResidual":final_gate.residual,"passed":final_gate.passed,"controlledMaturation":not full_maturation,"maturationSteps":maturation_steps,"maturationMaximumResidual":maturation_residual,"controlledAgeOpening":true,"causalEcologicalSelectionMeasured":false}))

# Matched reproductive opportunity intervention through the actual
# nearest-eligible-partner scheduler. Genotypes are fixed before registration;
# only which male is near is changed. This measures a game opportunity
# effect, NOT selection for speed or an empirical fitness coefficient.
func evolution_courtship_arm(high_near:bool) -> Dictionary:
	var sim=Sim.new()
	if not sim.setup(957,false):
		check(false,"matched courtship setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.predation_enabled=false
	eco.temperature=26.0
	eco.salinity=35.0
	eco.oxygen=90.0
	eco.quality=95.0
	var balance=eco.balance
	balance.set_flags(4)
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var maternal:Dictionary={"hue":0.0,"size":1.0,"speed":1.0,"boldness":0.5,"mutated":false}
	var low:Dictionary=maternal.duplicate(true)
	var high:Dictionary=maternal.duplicate(true)
	low.speed=0.8
	high.speed=1.2
	var mother:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0,[],maternal)
	var low_male:Dictionary=sim._register_individual(spec,Vector2(900 if high_near else 520,300),-1.0,[],low)
	var high_male:Dictionary=sim._register_individual(spec,Vector2(520 if high_near else 900,300),-1.0,[],high)
	if mother.is_empty() or low_male.is_empty() or high_male.is_empty():
		check(false,"matched courtship registration")
		return {}
	mother.sex="female"
	low_male.sex="male"
	high_male.sex="male"
	for resident in [mother,low_male,high_male]:
		sim.life.update_lineage_field(str(resident.uuid),"sex",str(resident.sex))
		resident.cooldown_until=0.0
		resident.action="cruise"
		Balance.Vitals.set_value(resident,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.ENERGY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		balance.feed(resident,8.0,true,eco)
	balance.grow("zoo",300.0,true)
	sim.life.mutation_rate=0.0
	var selected:Dictionary=high_male if high_near else low_male
	var rejected:Dictionary=low_male if high_near else high_male
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"matched courtship opening")
	# No direct start_brood, reservation rewrite or terminal time override.
	sim.life.step(sim,1.0,0.0)
	if sim.life.pairs.size()!=1 or sim.life.pairs[0].a!=mother.uuid or sim.life.pairs[0].b!=selected.uuid:
		check(false,"actual nearest eligible courtship selection")
		return {}
	for i in range(5):
		sim.life.step(sim,1.0,0.0)
	if sim.life.broods.size()!=1 or sim.life.broods[0].parents!=[mother.uuid,selected.uuid] or not sim.life.Genetics.valid_parent_sources(sim.life.broods[0],sim.life.lineage):
		check(false,"actual courtship creates versioned conception")
		return {}
	sim.life.breeding_enabled=false
	var brood:Dictionary=sim.life.broods[0]
	var count:int=int(brood.count)
	var scale:float=sim.life.MAX_REPRODUCTION_SCALE
	var steps:int=ceili(float(brood.remaining_biological)/scale)
	if count<1 or steps<=1 or steps>10000:
		check(false,"matched courtship full gestation bounds")
		return {}
	for i in range(steps):
		if i%10==0:
			balance.step(sim,eco)
		if i%60==0:
			for resident in sim.creatures:
				if float(resident.get("digest",0.0))<20.0:
					balance.feed(resident,0.5,true,eco)
		sim.life.step(sim,scale,scale)
		if i<steps-1 and (sim.life.births!=0 or sim.life.reserved_count()!=count):
			check(false,"matched courtship early delivery or reservation loss")
			return {}
	if sim.life.births!=count or sim.life.reserved_count()!=0:
		check(false,"matched courtship complete funded delivery")
		return {}
	for resident in sim.creatures:
		if int(resident.generation)==1:
			check(resident.parents==[mother.uuid,selected.uuid] and float(resident.genome.speed)>=minf(1.0,float(selected.genome.speed)) and float(resident.genome.speed)<=maxf(1.0,float(selected.genome.speed)),"matched offspring source and inherited interval")
	var selection:Dictionary=sim.life.selection_report(sim)
	var cohort:Dictionary=selection.groups["neon_fish:0"]
	var mean:float=float(cohort.samples.offspringWeightedParents.traits.speed.mean)
	var gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
	check(cohort.samples.offspringWeightedParents.count==2*count and sim.life.lineage[rejected.uuid].children.is_empty(),"matched actual parent contribution denominator")
	check(gate.passed and sim.graph_consistent() and not sim.lifecycle_fault,"matched courtship conservation")
	return {"births":count,"gestationTicks":steps,"parentSpeedMean":mean,"residual":gate.residual,"passed":gate.passed}

func evolution_courtship_case() -> void:
	var low:Dictionary=evolution_courtship_arm(false)
	var high:Dictionary=evolution_courtship_arm(true)
	if low.is_empty() or high.is_empty():
		return
	check(is_equal_approx(float(low.parentSpeedMean),0.9) and is_equal_approx(float(high.parentSpeedMean),1.1),"actual location-mediated contribution difference")
	print("ADAPTATION_MATCHED_COURTSHIP "+JSON.stringify({"lowNear":low,"highNear":high,"intervention":"mate_spatial_opportunity","traitCausalSelectionMeasured":false,"controlledFood":true}))

# Causal intervention on one inherited GAME trait using the actual
# resource admission and birth engine. Counterbalance the other adult's
# size so both arms start with the same population trait distribution and
# stock demand. No new selection coefficient or empirical fitness claim.
func evolution_resource_selection_arm(large_mother:bool) -> Dictionary:
	var sim=Sim.new()
	if not sim.setup(963,false):
		check(false,"resource selection setup")
		return {}
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.habitat_policy="free"
	var eco=sim.ecology
	eco.sync_region(sim)
	eco.predation_enabled=false
	eco.temperature=26.0
	eco.salinity=35.0
	eco.oxygen=90.0
	eco.quality=95.0
	var balance=eco.balance
	balance.set_flags(4)
	var spec:Dictionary=sim.bundled_region_specs["neon_fish"]
	var small:Dictionary={"hue":0.0,"size":0.65,"speed":1.0,"boldness":0.5,"mutated":false}
	var large:Dictionary=small.duplicate(true)
	large.size=1.4
	var mother:Dictionary=sim._register_individual(spec,Vector2(500,300),1.0,[],large if large_mother else small)
	var father:Dictionary=sim._register_individual(spec,Vector2(520,300),-1.0,[],small)
	var bystander:Dictionary=sim._register_individual(spec,Vector2(900,300),-1.0,[],small if large_mother else large)
	if mother.is_empty() or father.is_empty() or bystander.is_empty():
		check(false,"resource selection register")
		return {}
	mother.sex="female"
	father.sex="male"
	bystander.sex="male"
	for resident in sim.creatures:
		sim.life.update_lineage_field(str(resident.uuid),"sex",str(resident.sex))
		resident.cooldown_until=0.0
		resident.action="cruise"
		Balance.Vitals.set_value(resident,Balance.Vitals.HEALTH,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.SATIETY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.ENERGY,95.0,sim.vitals_kernel)
		Balance.Vitals.set_value(resident,Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
		balance.feed(resident,8.0,true,eco)
	var demand:float=0.0
	for resident in sim.creatures:
		demand+=sqrt(Balance.biomass(resident))
	var small_cost:float=maxf(4.0,4.0*sqrt(Balance.biomass(father)))
	var large_cost:float=maxf(4.0,4.0*sqrt(Balance.biomass(mother if large_mother else bystander)))
	if large_cost<=small_cost:
		check(false,"resource selection distinct actual phenotype costs")
		return {}
	var target:float=35.0+demand+(small_cost+large_cost)*0.5
	var opening_stock:float=float(balance.stocks["zoo"])
	if opening_stock>target:
		balance.take("zoo",opening_stock-target,true)
	else:
		balance.grow("zoo",target-opening_stock,true)
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"resource selection opening")
	var room:int=balance.resource_birth_room(sim,mother,1)
	var expected:int=0 if large_mother else 1
	if room!=expected or balance.resource_birth_room(sim,father,1)!=1:
		check(false,"inherited mass resource gate "+str({"room":room,"expected":expected,"stock":balance.stocks["zoo"],"target":target}))
		return {}
	var opening:Dictionary=balance.state()
	var opening_rng:int=sim.life.rng.state
	var admitted:bool=sim.life.start_brood(sim,mother,father,1)
	if admitted!=not large_mother:
		check(false,"actual genotype-dependent conception admission")
		return {}
	if not admitted:
		check(balance.state()==opening and sim.life.rng.state==opening_rng and sim.life.reserved_count()==0,"resource rejection atomic")
	sim.life.breeding_enabled=false
	sim.life.mutation_rate=0.0
	# Identical post-admission support in both arms; the blocked arm does
	# not receive a compensating conception or any fabricated descendants.
	var replenish:float=maxf(0.0,300.0-float(balance.stocks["zoo"]))
	balance.grow("zoo",replenish,true)
	var scale:float=sim.life.MAX_REPRODUCTION_SCALE
	var duration:float=float(sim.life.real_profile(mother)[4])*sim.life.YEAR_SECONDS/12.0
	var steps:int=ceili(duration/scale)
	if steps<=1 or steps>10000:
		check(false,"resource selection gestation bounds")
		return {}
	var peak:float=0.0
	for i in range(steps):
		if i%10==0:
			balance.step(sim,eco)
		if i%60==0:
			for resident in sim.creatures:
				if float(resident.get("digest",0.0))<20.0:
					balance.feed(resident,0.5,true,eco)
		sim.life.step(sim,scale,scale)
		if i%300==0 or i==steps-1:
			var gate:Dictionary=balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			peak=maxf(peak,absf(float(gate.residual)))
			if not gate.passed or not sim.graph_consistent() or sim.lifecycle_fault:
				check(false,"resource selection periodic conservation "+str(i))
				return {}
	if sim.life.births!=expected or sim.life.reserved_count()!=0:
		check(false,"resource selection actual birth outcome")
		return {}
	var observation:Dictionary=sim.life.selection_report(sim)
	var cohort:Dictionary=observation.groups["neon_fish:0"]
	check(cohort.samples.offspringWeightedParents.count==expected*2,"resource selection retained link denominator")
	if admitted:
		var child:Dictionary=sim.creatures[-1]
		check(child.parents==[mother.uuid,father.uuid] and is_equal_approx(float(child.genome.size),0.65),"resource selection inherited size in actual child")
	return {"admitted":admitted,"births":sim.life.births,"openingStock":target,"openingDemand":demand,"motherSize":mother.genome.size,"maximumResidual":peak,"retainedLinks":cohort.samples.offspringWeightedParents.count}

func evolution_resource_selection_case() -> void:
	var small:Dictionary=evolution_resource_selection_arm(false)
	var large:Dictionary=evolution_resource_selection_arm(true)
	if small.is_empty() or large.is_empty():
		return
	check(is_equal_approx(float(small.openingStock),float(large.openingStock)) and is_equal_approx(float(small.openingDemand),float(large.openingDemand)) and small.births==1 and large.births==0,"matched resource-mediated game trait intervention")
	print("ADAPTATION_RESOURCE_TRAIT_SELECTION "+JSON.stringify({"smallMother":small,"largeMother":large,"gameTraitInterventionMeasured":true,"scope":"controlled_resource_admission","empiricalFitnessMeasured":false,"autonomousLifetimeSelectionMeasured":false}))

func evolution_distribution_case() -> void:
	var g=Sim.Life.Genetics
	var a:Dictionary={"hue":0.0,"size":0.8,"speed":0.8,"boldness":0.2,"mutated":false}
	var b:Dictionary={"hue":0.0,"size":1.2,"speed":1.2,"boldness":0.8,"mutated":true}
	var stats:Dictionary=g.distribution([a,b,{"speed":NAN}])
	check(stats.count==2 and stats.excluded==1 and is_equal_approx(float(stats.traits.speed.mean),1.0) and is_equal_approx(float(stats.traits.speed.variance),0.04),"actual bounded trait distribution")
	check(g.distribution([]).traits.speed.mean==null,"empty distribution not fabricated")
	var founders:Array=[a,b]
	var untouched:Array=founders.duplicate(true)
	var neutral:Dictionary=g.neutral_drift_control(founders,4,12345)
	check(neutral.accepted and neutral.history.size()==5 and neutral.history[0]==g.distribution(founders),"neutral control includes opening population")
	check(neutral==g.neutral_drift_control(founders,4,12345) and founders==untouched,"neutral control exact seed replay and detached founders")
	check(not neutral.selectionEnabled and not neutral.mutationEnabled and not neutral.migrationEnabled and not neutral.effectivePopulationSizeMeasured,"neutral control excludes selection mutation migration and Ne claims")
	for generation in neutral.history:
		check(generation.count==2 and generation.excluded==0,"neutral control constant valid population")
		for trait_key in g.KEYS:
			check(float(generation.traits[trait_key].mean)>=float(g.TRAIT_BOUNDS[trait_key][0]) and float(generation.traits[trait_key].mean)<=float(g.TRAIT_BOUNDS[trait_key][1]),"neutral control bounded traits")
	var fixed:Dictionary=g.neutral_drift_control([a,a],3,7)
	for generation in fixed.history:
		check(is_zero_approx(float(generation.traits.speed.variance)) and is_equal_approx(float(generation.traits.speed.mean),0.8),"identical founders stay identical without mutation")
	check(not g.neutral_drift_control([a],2,1).accepted and not g.neutral_drift_control([a,b],33,1).accepted and not g.neutral_drift_control([a,{"speed":NAN}],2,1).accepted,"neutral control rejects invalid and excessive input")
	print("ADAPTATION_NEUTRAL_CONTROL "+JSON.stringify({"population":neutral.populationSize,"generations":neutral.generations,"scope":neutral.scope,"causalSelectionMeasured":false}))
	# Equal opening cohort and shared random draws. Selection is the
	# only changed reproductive sampling policy; no live ecology mutation.
	var diverse:Array=[]
	for i in range(64):
		diverse.append(a.duplicate(true) if i%2==0 else b.duplicate(true))
	var diverse_open:Array=diverse.duplicate(true)
	var zero:Dictionary=g.matched_selection_control(diverse,8,417,"speed",0.0)
	var positive:Dictionary=g.matched_selection_control(diverse,8,417,"speed",0.9)
	var negative:Dictionary=g.matched_selection_control(diverse,8,417,"speed",-0.9)
	check(zero.accepted and positive.accepted and negative.accepted,"matched selection inputs")
	check(zero.neutral==zero.selected and zero.meanDifferences==[0.0,0.0,0.0,0.0,0.0,0.0,0.0,0.0],"zero pressure exact common-random control")
	check(positive.neutral==negative.neutral and positive.neutral==zero.neutral,"same neutral arm across pressure signs")
	check(positive==g.matched_selection_control(diverse,8,417,"speed",0.9) and diverse==diverse_open,"matched selection exact replay and detached founders")
	check(float(positive.selected[0].expectedSelectionDifferential)>0.0 and float(negative.selected[0].expectedSelectionDifferential)<0.0,"opposite selection pressures change expected parent opportunity")
	check(float(positive.selected[7].offspring.traits.speed.mean)>float(negative.selected[7].offspring.traits.speed.mean),"opposite modeled reproductive pressures diverge over generations")
	for arm in [positive.neutral,positive.selected,negative.selected]:
		for generation in arm:
			check(generation.eligibleParents==64 and generation.parentDraws==128 and generation.representedParents<=64 and generation.offspring.count==64 and generation.offspring.excluded==0,"bounded generation opportunity and inheritance accounting")
	check(not positive.causalEcologicalSelectionMeasured and not positive.mortalityEnabled and not positive.effectivePopulationSizeMeasured,"matched model does not claim ecological selection or mortality")
	check(not g.matched_selection_control(diverse,8,417,"bad",0.1).accepted and not g.matched_selection_control(diverse,8,417,"speed",NAN).accepted and not g.matched_selection_control(diverse,33,417,"speed",0.1).accepted and not g.matched_selection_control(diverse,8,417,"speed",1.0).accepted,"selection rejects invalid policy")
	print("ADAPTATION_MATCHED_SELECTION "+JSON.stringify({"generations":positive.generations,"population":positive.populationSize,"positive":positive.selected[7].offspring.traits.speed.mean,"negative":negative.selected[7].offspring.traits.speed.mean,"neutral":positive.neutral[7].offspring.traits.speed.mean,"causalEcologicalSelectionMeasured":false}))

	var row:Dictionary={"genome":a.duplicate(true)}
	g.capture_exact(row,"genome")
	var decoded:Dictionary=JSON.parse_string(JSON.stringify(row))
	check(g.restore_exact(decoded,"genome") and g.equal_genome(decoded.genome,a) and not decoded.has("genomeF64"),"exact genome wire roundtrip")
	var corrupt:Dictionary=row.duplicate(true)
	corrupt.genome.speed=1.3
	check(not g.restore_exact(corrupt,"genome"),"inconsistent exact genome rejected")
	check(g.restore_exact({"genome":b},"genome"),"legacy decimal genome accepted")
	var lineage:Dictionary={"a":{"species_id":"fixture","generation":0,"parents":[],"genome":a,"death_at":1.0,"death_cause":"age"},"b":{"species_id":"fixture","generation":0,"parents":[],"genome":b,"removed_at":2.0},"child":{"species_id":"fixture","generation":1,"parents":["a","archived"],"genome":a}}
	var report:Dictionary=g.cohort_report([],lineage)
	check(report.cohorts["fixture:0"].deaths==1 and report.cohorts["fixture:0"].removed==1 and report.cohorts["fixture:1"].unknown==1 and report.missingParentLinks==1,"censored and archived outcomes distinct")
	check(report.cohorts["fixture:0"].retainedOffspringLinks==1 and not report.causalSelectionMeasured,"retained links not causal fitness")
	var observed:Dictionary=g.selection_observation([],lineage)
	check(observed.groups["fixture:0"].samples.recordedParents.count==1 and observed.groups["fixture:0"].samples.deaths.count==1,"selection uses retained child parent links without cached children")
	var inconsistent_live:Array=[{"uuid":"a","genome":a,"spec":{"id":"fixture"}},{"uuid":"child","genome":a,"spec":{"id":"wrong_species"}}]
	var inconsistent:Dictionary=g.selection_observation(inconsistent_live,lineage)
	check(inconsistent.groups["fixture:0"].samples.deaths.count==0 and inconsistent.groups["fixture:0"].samples.other.count==2 and inconsistent.groups["fixture:1"].samples.living.count==0,"selection censors contradictory death and species records")
	var invalid_lineage:Dictionary=lineage.duplicate(true)
	invalid_lineage["fractional"]={"species_id":"fixture","generation":0.5,"parents":[],"genome":a}
	check(g.selection_observation([],invalid_lineage)==observed,"selection excludes invalid generation rather than coercing it")
	var unequal:Dictionary=lineage.duplicate(true)
	unequal["child2"]={"species_id":"fixture","generation":1,"parents":["a","b"],"genome":a}
	var weighted:Dictionary=g.selection_observation([],unequal)
	var group:Dictionary=weighted.groups["fixture:0"]
	check(group.samples.recordedParents.count==2 and group.samples.offspringWeightedParents.count==3,"distinct parents and retained contribution denominators")
	check(is_equal_approx(float(group.samples.offspringWeightedParents.traits.speed.mean),(0.8*2.0+1.2)/3.0) and float(group.differences.speed.offspringWeightedParentsMinusCohort)<0.0,"weighted observed reproductive differential")
	check(not weighted.completeLifetimeFitnessMeasured and not weighted.causalSelectionMeasured,"retained contributions never claim lifetime fitness")

func _initialize() -> void:
	default_activation_case()
	evolution_distribution_case()
	evolution_foundation_case()
	evolution_capacity_case()
	evolution_migration_case()
	evolution_migration_case(true)
	evolution_migration_case(true,true)
	evolution_courtship_case()
	evolution_resource_selection_case()
	foundation_contract_case()
	thermal_owner_audit_case()
	check(is_equal_approx(Experiment.rhythm_load(0.0,0.0),0.5) and is_zero_approx(Experiment.rhythm_load(43200.0,0.0)),"day and night rhythm")
	check(is_equal_approx(Experiment.rhythm_load(86400.0,0.0),Experiment.rhythm_load(0.0,0.0)) and Experiment.rhythm_load(0.0,0.8)==0.0 and Experiment.rhythm_load(NAN,0.0)==0.0,"period, light and finite fences")
	retained_danger_case()
	cognition_mode_boundary_case()
	school_ab_case()
	# The comparison helper restores an empty string (also enabled).
	OS.unset_environment("NEONOCEAN_ADAPTATION_SOCIAL")
	pressure_runtime_case()
	extreme_death_case()
	default_runtime_case()
	# Isolate prior A/B fixtures from the new runtime defaults.
	for key in Experiment.FEATURE_FLAGS:
		OS.set_environment(key,"0")
	behavior_fences_case()
	nutrition_recovery_case()
	runtime_ab_case()
	recovery_profile_case()
	water_ab_case()
	oxygen_ab_case()
	allocation_case()
	stock_feeding_case()
	directional_salinity_case()
	hypoxia_effect_case()
	formation_cost_case()
	shadow_case()
	snapshot_case()
	var adult:float=Model.capacity("adult","fish")
	check(adult==1.0 and Model.capacity("juvenile","fish")==0.5 and Model.capacity("elder","coral")==0.3,"age and taxon limits")
	check(is_equal_approx(Model.limit(22.0,31.0,adult),0.9),"range-based cap")
	var target:float=Model.target(22.0,31.0,32.0,80.0,90.0,100.0,90.0,"free",true,adult)
	check(is_equal_approx(target,0.9),"mild warming")
	check(is_equal_approx(Model.target(22.0,31.0,21.0,80.0,90.0,100.0,90.0,"free",true,adult),-0.9),"mild cooling")
	for policy in ["strict","invalid"]:
		check(Model.target(22.0,31.0,32.0,80.0,90.0,100.0,90.0,policy,true,adult)==0.0,"policy fence")
	check(Model.target(22.0,31.0,32.0,80.0,90.0,100.0,90.0,"free",false,adult)==0.0,"custom fence")
	check(Model.target(22.0,31.0,36.0,80.0,90.0,100.0,90.0,"free",true,adult)==0.0,"extreme mismatch")
	for v in [Vector4(44,90,100,90),Vector4(80,49,100,90),Vector4(80,90,64,90),Vector4(80,90,100,54)]:
		check(Model.target(22,31,32,v.x,v.y,v.z,v.w,"free",true,adult)==0.0,"survival gate")
	check(Model.target(22,31,NAN,80,90,100,90,"free",true,adult)==0.0,"nonfinite input fence")
	check(Model.advance(0.2,0.9,-1.0)==0.2 and Model.advance(0.2,0.9,NAN)==0.2,"invalid timestep no progress")
	check(Model.advance(0.0,target,100.0)==Model.advance(0.0,target,10.0),"bounded timestep")
	var current:float=0.0
	var costs:float=0.0
	for i in range(8640):
		var next:float=Model.advance(current,target,10.0)
		costs+=Model.growth_cost(current,next)
		current=next
	check(is_equal_approx(current,0.9) and is_equal_approx(costs,0.9),"bounded cumulative formation cost")
	var relaxed:Array=Model.bounds(22,31,current,"free",true,adult)
	check(is_equal_approx(float(relaxed[1]),31.9) and float(relaxed[0])==22.0,"one-sided thermal range")
	check(Model.bounds(22,31,current,"strict",true,adult)==[22.0,31.0],"strict unchanged")
	for i in range(8640):
		var next:float=Model.advance(current,0.0,10.0)
		check(Model.growth_cost(current,next)==0.0,"recovery no formation charge")
		current=next
	check(is_zero_approx(current),"reversible decay")
	var observation:Dictionary=Model.assess(32,39,35,45,[22,31],[32,37],40)
	check(observation.heatGap==1.0 and observation.salinityGap==2.0 and observation.oxygenIndexGap==5.0 and not observation.canRecover,"detached exposure gaps")
	check(not observation.salinityAcclimationEnabled and not observation.oxygenAcclimationEnabled,"no unauthorized tolerance")
	check(Model.assess(NAN,35,80,90,[22,31],[32,37],40).is_empty(),"invalid diagnostic rejected")
	# Exercise existing ecology writer, not a second state owner.
	var sim=Sim.new()
	check(sim.setup(42,false),"ecology setup")
	var spec:Dictionary=sim.population_definitions()["clownfish"]
	var c:Dictionary={"spec":spec,"stage":"adult","health":100.0,"satiety":90.0,"energy":90.0,"genome":{"speed":1.0},"thermal_acclimation":0.0}
	var genome:Dictionary=c.genome.duplicate(true)
	for i in range(8640):
		Balance.acclimation_step(c,32,80,90,"free",10)
	check(is_equal_approx(float(c.thermal_acclimation),0.9) and c.energy<90.0 and c.satiety<90.0,"existing writer settles cost")
	check(c.genome==genome,"acclimation never rewrites genome")
	print("ADAPTATION foundation and thermal model: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
