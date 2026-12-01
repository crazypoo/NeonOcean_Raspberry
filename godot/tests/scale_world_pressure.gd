extends SceneTree
## Dedicated synthetic real-resident stress fixture. No proxies in the opening
## cohort. Not a reviewed natural biome or graphical frame benchmark.
const Sim=preload("res://core/ocean_simulation.gd")
const Capacity=preload("res://core/capacity_contract.gd")
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var n:=0
	var ticks:=3600
	var expected_native:=false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--population="):
			n=int(arg.trim_prefix("--population="))
		elif arg.begins_with("--ticks="):
			ticks=int(arg.trim_prefix("--ticks="))
		elif arg=="--native":
			expected_native=true
	if n not in [100,200,300,500,1000] or ticks<120 or ticks>108000 or Capacity.RELEASE_RESIDENTS!=mini(1000,n+20) or not OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty():
		push_error("isolated test workspace required")
		quit(1)
		return
	var sim=Sim.new()
	if not sim.setup(731,false) or sim.native_motion.active()!=expected_native:
		quit(1)
		return
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.ecology.balance.set_flags(4)
	var species:Array=["neon_fish","clownfish","shrimp","crab","seahorse","hermit_crab"]
	for i in range(n):
		var spec:Dictionary=sim.bundled_region_specs[species[i%species.size()]]
		var y:float=lerpf(float(spec.min_y),float(spec.max_y),float(i%23)/22.0)
		if sim._register_individual(spec,Vector2(100+i*37%1080,y),1.0 if i%2==0 else -1.0).is_empty():
			push_error("opening cohort rejected")
			quit(1)
			return
	var opening:Dictionary=sim.capacity_status()
	if opening.individualCount!=n or opening.proxyCount!=0:
		quit(1)
		return
	var samples:Array[int]=[]
	var minimum:=n
	var peak_memory:=0.0
	var peak_reserved:=0
	var completed:=0
	for tick in range(ticks):
		if tick%15==0:
			sim.drop_food(float(tick%1200),8,"flake")
		var start:=Time.get_ticks_usec()
		sim.tick()
		samples.append(Time.get_ticks_usec()-start)
		completed+=1
		minimum=mini(minimum,sim.creatures.size())
		peak_memory=maxf(peak_memory,Performance.get_monitor(Performance.MEMORY_STATIC))
		peak_reserved=maxi(peak_reserved,sim.life.reserved_count())
		if tick%60==0 or tick==ticks-1:
			var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
			check(gate.passed,"strict six-pool pressure "+JSON.stringify(gate))
			check(not sim.lifecycle_fault and sim.graph_consistent(),"authoritative graph")
			check(sim.creatures.size()+sim.life.reserved_count()<=Capacity.RELEASE_RESIDENTS,"capacity")
			check(sim.creatures.size()==n+sim.life.births-sim.life.deaths,"no unexplained loss")
			var ids:Dictionary={}
			for c in sim.creatures:
				check(not ids.has(c.uuid) and sim.life.lineage.has(c.uuid),"identity")
				ids[c.uuid]=true
			check(sim.creatures.size()>0,"extinction under pressure")
			if failed:
				break
	samples.sort()
	print("SCALE_WORLD_PRESSURE "+JSON.stringify({"kind":"headless_synthetic_ecosystem","population":n,"limit":Capacity.RELEASE_RESIDENTS,"backend":sim.native_backend,"completedTicks":completed,"requestedTicks":ticks,"p50Us":samples[int((samples.size()-1)*0.5)],"p95Us":samples[int((samples.size()-1)*0.95)],"maxUs":samples[-1],"peakGodotMemoryBytes":peak_memory,"minimumResidents":minimum,"peakReserved":peak_reserved,"births":sim.life.births,"deaths":sim.life.deaths,"finalResidents":sim.creatures.size(),"passed":not failed and completed==ticks,"releaseCertified":false}))
	quit(1 if failed else 0)
