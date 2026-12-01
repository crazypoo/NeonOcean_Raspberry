extends SceneTree
## Synthetic independent worlds, same real fixed-step ecosystem and six-pool gate.
## No render workload or production capacity certification.
const Context=preload("res://core/background_context.gd")
const Scheduler=preload("res://core/background_scheduler.gd")
const Capacity=preload("res://core/capacity_contract.gd")
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var n:=0
	var count:=2
	var ticks:=3600
	var science_days:=0
	var steering:=0
	var predation:=true
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--population="): n=int(arg.trim_prefix("--population="))
		if arg.begins_with("--worlds="): count=int(arg.trim_prefix("--worlds="))
		if arg.begins_with("--ticks="): ticks=int(arg.trim_prefix("--ticks="))
		if arg.begins_with("--science-days="): science_days=int(arg.trim_prefix("--science-days="))
		if arg.begins_with("--steering="): steering=int(arg.trim_prefix("--steering="))
		if arg=="--no-predation": predation=false
	if steering not in [0,4] or (science_days>0 and (steering!=0 or not predation)) or science_days not in [0,7,30] or n not in [100,200] or count not in [2,3] or ticks<120 or ticks>108000 or Capacity.RELEASE_RESIDENTS!=n+20 or not OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty():
		quit(1)
		return
	var scheduler=Scheduler.new()
	scheduler.cpu_budget_us=100000000
	var species:Array=["neon_fish","clownfish","shrimp","crab","seahorse","hermit_crab"]
	for j in range(count):
		var c=Context.new()
		if not c.open("world-"+str(j),731+j):
			quit(1)
			return
		c.sim.world_ready=false
		if not c.sim.setup(731+j,false):
			quit(1)
			return
		c.sim.world_ready=true
		c.sim.life.set_mode("natural")
		c.sim.ecology.balance.set_flags(4)
		for i in range(n):
			var spec:Dictionary=c.sim.bundled_region_specs[species[i%species.size()]]
			var y:float=lerpf(float(spec.min_y),float(spec.max_y),float(i%23)/22.0)
			if c.sim._register_individual(spec,Vector2(100+i*37%1080,y),1.0 if i%2==0 else -1.0).is_empty():
				quit(1)
				return
		check(c.sim.capacity_status().individualCount==n and c.sim.capacity_status().proxyCount==0,"opening real residents")
		check(scheduler.register(c),"register")
		c.sim.ecology.predation_enabled=predation
		c.sim.configure_background_steering(steering if j>0 else 0)
	if science_days>0:
		run_science(scheduler,n,science_days)
		return
	var samples:Array[int]=[]
	var decisions:Dictionary={}
	var observations:Dictionary={}
	for id in scheduler.contexts:
		decisions[id]=0
		observations[id]=[]
	var peak_memory:=0.0
	scheduler.step(0)
	var started:=Time.get_ticks_usec()
	for tick in range(1,ticks+1):
		for c in scheduler.contexts.values():
			if tick%15==0: c.sim.drop_food(float(tick%1200),8,"flake")
		var stamp:=Time.get_ticks_usec()
		scheduler.step(tick*33334)
		samples.append(Time.get_ticks_usec()-stamp)
		for c in scheduler.contexts.values():
			decisions[c.world_id]+=int(c.sim.neighbor_solver.evaluated)
		peak_memory=maxf(peak_memory,Performance.get_monitor(Performance.MEMORY_STATIC))
		if tick%60==0 or tick==ticks:
			for c in scheduler.contexts.values():
				var gate:Dictionary=c.sim.ecology.balance.six_pool_gate(c.sim.creatures,c.sim.ecology.nutrients,c.sim.ecology.waste_total())
				check(gate.passed and c.sim.graph_consistent(),"per-world six-pool and graph")
				check(c.sim.creatures.size()==n+c.sim.life.births-c.sim.life.deaths,"population conservation")
				check(c.completed==tick,"independent progress")
				check(c.sim.creatures.size()+c.sim.life.reserved_count()<=Capacity.RELEASE_RESIDENTS,"capacity")
				if steering>0 and c.role=="background":
					var audit:Dictionary=c.sim.background_steering_audit.get("clock",{})
					check(audit.get("passed",false) and int(audit.get("checkedTicks",0))==tick,"candidate biological and ecology clocks")
				var health:=0.0
				var satiety:=0.0
				for resident in c.sim.creatures:
					health+=float(resident.health)
					satiety+=float(resident.satiety)
				var population:int=c.sim.creatures.size()
				observations[c.world_id].append({"tick":tick,"population":population,"births":c.sim.life.births,"deaths":c.sim.life.deaths,"lifeClock":c.sim.life.clock+c.sim.life.accumulator,"ecologyClock":c.sim.ecology.clock+c.sim.ecology.accumulator,"oxygen":c.sim.ecology.oxygen,"quality":c.sim.ecology.quality,"meanHealth":health/maxi(1,population),"meanSatiety":satiety/maxi(1,population),"sixResidual":gate.residual,"decisions":decisions[c.world_id]})
		if failed: break
	samples.sort()
	var results:Array=[]
	for c in scheduler.contexts.values():
		var result:Dictionary=c.summary()
		result["decisionsTotal"]=decisions[c.world_id]
		result["observations"]=observations[c.world_id]
		results.append(result)
	print("BACKGROUND_PRESSURE "+JSON.stringify({"kind":"isolated_headless_full_ecology","steeringInterval":steering,"predation":predation,"worlds":results,"openingPopulationPerWorld":n,"requestedTicks":ticks,"completedBatches":samples.size(),"elapsedUs":Time.get_ticks_usec()-started,"p95BatchUs":samples[int((samples.size()-1)*0.95)],"peakGodotMemoryBytes":peak_memory,"passed":not failed and samples.size()==ticks,"productionCertified":false,"physicalFPS":null}))
	quit(1 if failed else 0)

# Same reduced-cadence stress contract as ecology_resilience_soak.gd. NOT full
# motion ticks and NOT the runtime scheduler; no offline compensation or release gate.
func run_science(scheduler,n:int,days:int) -> void:
	var hours:=0
	var reports:Array=[]
	var started:=Time.get_ticks_usec()
	for step in range(days*8640):
		for c in scheduler.contexts.values():
			var sim=c.sim
			var eco=sim.ecology
			if step%360==0:
				for resident in sim.creatures:
					if float(resident.satiety)<70.0 and not eco.balance.manual_food(resident).is_empty():
						eco.balance.feed(resident,0.25,true,eco)
			eco.step(sim,10.0)
			for second in range(10):
				sim.life.step(sim)
		if step%360!=359:
			continue
		hours+=1
		reports.clear()
		for c in scheduler.contexts.values():
			var sim=c.sim
			var eco=sim.ecology
			var gate:Dictionary=eco.balance.six_pool_gate(sim.creatures,eco.nutrients,eco.waste_total())
			var five:Dictionary=eco.balance.material.summary(sim.creatures,eco.nutrients,eco.balance.stock_total(),eco.waste_total())
			var pop:int=sim.creatures.size()
			check(not sim.lifecycle_fault and sim.graph_consistent() and gate.passed,"science graph/six pools")
			check(is_finite(float(five.residual)) and absf(float(five.residual))<=maxf(0.005,float(five.externalInput)*1e-8),"science five pools")
			check(pop>0 and pop==n+sim.life.births-sim.life.deaths and pop+sim.life.reserved_count()<=Capacity.RELEASE_RESIDENTS,"science population and reservations")
			check(is_finite(float(eco.oxygen)) and float(eco.oxygen)>=0.0 and float(eco.oxygen)<=100.0,"science oxygen")
			check(is_finite(float(eco.quality)) and float(eco.quality)>=0.0 and float(eco.quality)<=100.0,"science quality")
			reports.append({"id":c.world_id,"population":pop,"births":sim.life.births,"deaths":sim.life.deaths,"lifeClock":sim.life.clock,"oxygen":eco.oxygen,"quality":eco.quality,"sixResidual":gate.residual,"fiveResidual":five.residual,"backend":sim.native_backend})
		print("BACKGROUND_SCIENCE_HOUR "+JSON.stringify({"hour":hours,"worlds":reports}))
		if failed: break
	print("BACKGROUND_SCIENCE "+JSON.stringify({"kind":"isolated_reduced_cadence_science","openingPopulationPerWorld":n,"worldCount":scheduler.contexts.size(),"requestedDays":days,"completedHours":hours,"worlds":reports,"elapsedUs":Time.get_ticks_usec()-started,"passed":not failed and hours==days*24,"productionCertified":false,"fullMotionTicks":false}))
	quit(1 if failed else 0)
