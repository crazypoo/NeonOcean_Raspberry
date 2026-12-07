extends SceneTree
## NEON-MASTER-050 controlled stress matrix. Reduced cadence, not a hardware soak.
const Sim=preload("res://core/ocean_simulation.gd")
const Scenarios=["normal","few_predators","overcrowded","no_feeding","closed","hypoxia","climate_pulse","resource_loss"]
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)

func _initialize() -> void:
	var scenario:="normal"
	var seed_value:=42
	var days:=7
	var scale_population:=0
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--scenario="):
			scenario=arg.trim_prefix("--scenario=")
		elif arg.begins_with("--seed="):
			seed_value=int(arg.trim_prefix("--seed="))
		elif arg.begins_with("--scale-population="):
			scale_population=int(arg.trim_prefix("--scale-population="))
		elif arg.begins_with("--days="):
			days=int(arg.trim_prefix("--days="))
	if not scenario in Scenarios or days not in [1,7,30]:
		quit(1)
		return
	var sim=Sim.new()
	if scale_population!=0 and (scenario!="normal" or scale_population not in [100,200,300,500,1000] or Capacity.runtime_limit()!=mini(1000,scale_population+20) or not OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty()):
		quit(1)
		return
	if not sim.setup(seed_value,scenario!="few_predators" and scale_population==0):
		quit(1)
		return
	if scale_population>0:
		sim.world_ready=true
		var species:Array=["neon_fish","clownfish","shrimp","crab","seahorse","hermit_crab"]
		for i in range(scale_population):
			var spec:Dictionary=sim.bundled_region_specs[species[i%species.size()]]
			var y:float=lerpf(float(spec.min_y),float(spec.max_y),float(i%23)/22.0)
			if sim._register_individual(spec,Vector2(100+i*37%1080,y),1.0).is_empty():
				quit(1)
				return
	if scenario=="few_predators":
		sim.world_ready=true
		# Restrict the three focal apex-predator shapes without removing mass.
		for spec in sim.bundled_region_specs.values():
			if spec.shape in ["orca","shark","sperm"]:
				continue
			sim._spawn_species(spec)
		sim._spawn_individual(sim.bundled_region_specs["shark"],Vector2(620,320),1.0)
	if scenario=="overcrowded":
		while sim.life.available(sim)>0:
			if sim._spawn_individual(sim.bundled_region_specs["neon_fish"],Vector2(640,320),1.0).is_empty():
				break
	sim.life.set_mode("natural")
	var eco=sim.ecology
	var b=eco.balance
	b.set_flags(4 if scenario=="closed" or scale_population>0 else 5)
	var initial_population:int=sim.creatures.size()
	var initial_species:int=b.population(sim).size()
	check(initial_population>0 and initial_species>0,"nonempty scenario fixture")
	if scenario=="few_predators":
		check(sim.creatures.filter(func(c:Dictionary)->bool: return c.spec.shape in ["orca","shark","sperm"]).size()==1,"exactly one focal apex predator")
	if scenario=="overcrowded":
		check(initial_population==100,"crowding scenario reaches visible capacity")
	if failed:
		quit(1)
		return
	var initial_temp:float=eco.temperature
	var initial_aeration:float=eco.aeration
	var minimum_population:int=initial_population
	var minimum_oxygen:float=eco.oxygen
	var minimum_quality:float=eco.quality
	var recovery_hour:int=-1
	var first_failed_gate_hour:int=-1
	var shock_hour:=6
	var release_hour:=12
	var loss_mass:=0.0
	var completed_hours:=0
	for step in range(days*8640):
		var hour:int=int(step/360)
		if step==shock_hour*360:
			if scenario=="hypoxia":
				b.oxygen_adjust(eco,10.0-float(eco.oxygen),"weather")
				eco.aeration=0.0
			elif scenario=="climate_pulse":
				eco.temperature=minf(40.0,initial_temp+4.0)
			elif scenario=="resource_loss":
				for key in b.stocks:
					loss_mass+=b.take(key,float(b.stocks[key])*0.75,true)
		if step==release_hour*360:
			eco.aeration=initial_aeration
			eco.temperature=initial_temp
		# Explicit, recorded external test rations, not a claim about manual
		# pellet movement. No ration is injected into the no-feeding/closed worlds.
		if step%360==0 and scenario not in ["no_feeding","closed"]:
			for c in sim.creatures:
				if float(c.satiety)<70.0 and not b.manual_food(c).is_empty():
					b.feed(c,0.25,true,eco)
		eco.step(sim,10.0)
		for second in range(10):
			sim.life.step(sim)
		if step%360!=359:
			continue
		completed_hours=hour+1
		var population:int=sim.creatures.size()
		minimum_population=mini(minimum_population,population)
		minimum_oxygen=minf(minimum_oxygen,float(eco.oxygen))
		minimum_quality=minf(minimum_quality,float(eco.quality))
		if hour>=release_hour and recovery_hour<0 and float(eco.oxygen)>=45.0 and float(eco.quality)>=50.0 and population>0:
			recovery_hour=hour+1
		check(population+sim.life.reserved_count()<=sim.runtime_capacity_limit,"visible capacity and reservations")
		if scale_population>0:
			check(not sim.lifecycle_fault and sim.graph_consistent() and population==scale_population+sim.life.births-sim.life.deaths and population>0,"scaled identity and continuity")
		check(sim.life.lineage.size()+sim.life.reserved_count()<=4096,"lineage capacity")
		check(is_finite(float(eco.oxygen)) and float(eco.oxygen)>=0.0 and float(eco.oxygen)<=100.0,"bounded oxygen")
		check(is_finite(float(eco.quality)) and float(eco.quality)>=0.0 and float(eco.quality)<=100.0,"bounded quality")
		for key in b.stocks:
			check(is_finite(float(b.stocks[key])) and float(b.stocks[key])>=0.0 and float(b.stocks[key])<=1000.0,"bounded "+str(key))
		var five:Dictionary=b.material.summary(sim.creatures,eco.nutrients,b.stock_total(),eco.waste_total())
		check(is_finite(float(five.residual)) and absf(float(five.residual))<=maxf(0.005,float(five.externalInput)*1e-8),"authoritative five-pool residual")
		var gate:Dictionary=b.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
		if scale_population>0:
			check(gate.passed,"scaled strict six-pool gate")
		if not gate.passed and first_failed_gate_hour<0:
			first_failed_gate_hour=hour+1
		if scenario=="closed":
			check(b.immigrants==0 and b.stock_imported==0.0,"no automatic closed imports")
		print(JSON.stringify({"scenario":scenario,"seed":seed_value,"hour":hour+1,"population":population,"species":b.population(sim).size(),"births":sim.life.births,"deaths":sim.life.deaths,"deathCauses":b.deaths,"extinct":b.extinct.keys(),"oxygen":eco.oxygen,"quality":eco.quality,"stocks":b.stocks,"fiveResidual":five.residual,"sixPoolPassed":gate.passed,"sixResidual":gate.residual}))
		if failed:
			break
	check(completed_hours==days*24,"all simulated hours completed")
	print(JSON.stringify({"scenario":scenario,"seed":seed_value,"days":days,"completedHours":completed_hours,"initialPopulation":initial_population,"initialSpecies":initial_species,"finalPopulation":sim.creatures.size(),"finalSpecies":b.population(sim).size(),"minimumPopulation":minimum_population,"minimumOxygen":minimum_oxygen,"minimumQuality":minimum_quality,"recoveryHour":recovery_hour,"resourceLoss":loss_mass,"firstFailedSixPoolHour":first_failed_gate_hour,"scalePopulation":scale_population,"backend":sim.native_backend,"reducedCadence":true,"populationResilience":b.population_resilience(sim),"births":sim.life.births,"deaths":sim.life.deaths,"deathCauses":b.deaths,"extinct":b.extinct.keys()}))
	print("ecology resilience invariants: ","FAIL" if failed else "PASS")
	quit(1 if failed else 0)
