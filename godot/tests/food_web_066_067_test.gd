extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func make(sim,id:String) -> Dictionary:
	var spec:Dictionary=sim.population_definitions()[id]
	return sim._spawn_individual(spec,Vector2(600,620),1.0)
func check_budget(sim,label:String) -> void:
	var b=sim.ecology.balance
	var v:Dictionary=b.material.summary(sim.creatures,sim.ecology.nutrients,b.stock_total(),sim.ecology.waste_total())
	check(absf(float(v.residual))<0.005,label+" aggregate")
	check(absf(float(v.digestCurrent)-(float(v.digestOpening)+float(v.digestIn)-float(v.digestOut)))<0.002,label+" digestion")
	check(absf(float(v.gutCurrent)-(float(v.gutOpening)+float(v.gutIn)-float(v.gutOut)))<0.002,label+" gut")
	check(absf(float(v.mineralCurrent)-(float(v.mineralOpening)+float(v.mineralIn)-float(v.mineralOut)))<0.002,label+" dissolved")
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(111,false)
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.breeding_enabled=false
	var eco=sim.ecology
	var b=eco.balance
	b.migration_enabled=false
	b.disease_enabled=true
	var fish:=make(sim,"clownfish")
	var shrimp:=make(sim,"shrimp")
	var nonhost:=make(sim,"orca")
	fish.parasite_load=0.5
	eco.parasite_step(sim)
	check(b.parasite_eggs>0.0,"mature produces eggs")
	for i in range(50):
		eco.parasite_step(sim)
	check(b.parasite_larvae>0.0 and b.parasite_attached>0.0 and fish.parasite_juvenile>0.0,"waterborne and attached stages")
	check(fish.parasite_load+fish.parasite_juvenile<=1.000001 and not nonhost.has("parasite_load"),"bounded hosts")
	var before:float=fish.parasite_load+fish.parasite_juvenile
	check(eco.clean_parasites(fish)>0.0 and fish.parasite_load+fish.parasite_juvenile<before and b.parasite_cleaned>0.0,"cleaning tracks removal")
	var frozen:Dictionary=b.state().parasiteStages
	b.disease_enabled=false
	eco.parasite_step(sim)
	check(b.state().parasiteStages==frozen,"disable freezes stages")
	check_budget(sim,"initial")
	b.feed(fish,b.take("zoo",8.0,false),false,eco)
	check_budget(sim,"stock to individual")
	b.feed(fish,60.0,true,eco)
	check_budget(sim,"external food and saturation")
	for i in range(400):
		b.digest(fish,eco)
	fish.next_excretion=1.0
	eco.clock=120.0
	b.release_waste(fish,eco)
	check_budget(sim,"digestion and feces")
	eco.add_waste(Vector2(600,620),70.0,"carcass")
	eco.update_water(sim)
	check_budget(sim,"detritus to dissolved")
	for i in range(60):
		b.step(sim,eco)
		for j in range(10):
			sim.life.step(sim)
		check_budget(sim,"closed ecosystem "+str(i))
	b.feed(shrimp,1.0,true,eco)
	b.drain_reserves(shrimp,true)
	sim.creatures.erase(shrimp)
	check_budget(sim,"manual removal")
	eco.environment_enabled=false
	b.feed(fish,60.0,true,eco)
	b.digest(fish,eco)
	check_budget(sim,"environment disabled")
	eco.environment_enabled=true
	var data:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,Scenes.new())))
	var restored=Sim.new()
	restored.setup(111,false)
	check(Snapshot.restore(restored,data),"restore all five pools and stages")
	if restored.world_ready:
		check_budget(restored,"restored")
		check(is_equal_approx(restored.ecology.balance.parasite_eggs,b.parasite_eggs),"restore parasite eggs")
	var corrupt:Dictionary=data.duplicate(true)
	corrupt.balance.materialLedger.externalInput+=1.0
	check(not Snapshot.restore(restored,corrupt),"reject aggregate mismatch")
	data.balance.erase("materialLedger")
	data.balance.erase("parasiteStages")
	check(Snapshot.restore(restored,data),"old ledger rebase")
	check_budget(restored,"legacy rebase")
	print("066–067 food web regression: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
