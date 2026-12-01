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
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--population="): n=int(arg.trim_prefix("--population="))
		if arg.begins_with("--worlds="): count=int(arg.trim_prefix("--worlds="))
		if arg.begins_with("--ticks="): ticks=int(arg.trim_prefix("--ticks="))
	if n not in [100,200] or count not in [2,3] or ticks<120 or ticks>108000 or Capacity.RELEASE_RESIDENTS!=n+20 or not OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty():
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
	var samples:Array[int]=[]
	var peak_memory:=0.0
	scheduler.step(0)
	var started:=Time.get_ticks_usec()
	for tick in range(1,ticks+1):
		for c in scheduler.contexts.values():
			if tick%15==0: c.sim.drop_food(float(tick%1200),8,"flake")
		var stamp:=Time.get_ticks_usec()
		scheduler.step(tick*33334)
		samples.append(Time.get_ticks_usec()-stamp)
		peak_memory=maxf(peak_memory,Performance.get_monitor(Performance.MEMORY_STATIC))
		if tick%60==0 or tick==ticks:
			for c in scheduler.contexts.values():
				var gate:Dictionary=c.sim.ecology.balance.six_pool_gate(c.sim.creatures,c.sim.ecology.nutrients,c.sim.ecology.waste_total())
				check(gate.passed and c.sim.graph_consistent(),"per-world six-pool and graph")
				check(c.sim.creatures.size()==n+c.sim.life.births-c.sim.life.deaths,"population conservation")
				check(c.completed==tick,"independent progress")
				check(c.sim.creatures.size()+c.sim.life.reserved_count()<=Capacity.RELEASE_RESIDENTS,"capacity")
		if failed: break
	samples.sort()
	var results:Array=[]
	for c in scheduler.contexts.values():
		results.append(c.summary())
	print("BACKGROUND_PRESSURE "+JSON.stringify({"kind":"isolated_headless_full_ecology","worlds":results,"openingPopulationPerWorld":n,"requestedTicks":ticks,"completedBatches":samples.size(),"elapsedUs":Time.get_ticks_usec()-started,"p95BatchUs":samples[int((samples.size()-1)*0.95)],"peakGodotMemoryBytes":peak_memory,"passed":not failed and samples.size()==ticks,"productionCertified":false,"physicalFPS":null}))
	quit(1 if failed else 0)
