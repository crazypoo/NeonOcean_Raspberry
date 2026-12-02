extends SceneTree
## Dedicated synthetic real-resident stress fixture. No proxies in the opening
## cohort. Not a reviewed natural biome or graphical frame benchmark.
const Sim=preload("res://core/ocean_simulation.gd")
const Capacity=preload("res://core/capacity_contract.gd")
const Cog=preload("res://core/cognition_runtime.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failed:=false
func check(ok:bool,label:String) -> void:
	if not ok:
		failed=true
		push_error(label)
func _initialize() -> void:
	var n:=0
	var ticks:=3600
	var expected_native:=false
	var cognition_required:=false
	for arg in OS.get_cmdline_user_args():
		if arg.begins_with("--population="):
			n=int(arg.trim_prefix("--population="))
		elif arg.begins_with("--ticks="):
			ticks=int(arg.trim_prefix("--ticks="))
		elif arg=="--native":
			expected_native=true
		elif arg=="--cognition":
			cognition_required=true
	if n not in [100,200,300,500,1000] or ticks<120 or ticks>108000 or Capacity.RELEASE_RESIDENTS!=mini(1000,n+20) or not OS.get_environment("NEONOCEAN_WORLD_ROOT").is_empty():
		push_error("isolated test workspace required")
		quit(1)
		return
	var sim=Sim.new()
	if not sim.setup(731,false) or sim.native_motion.active()!=expected_native:
		quit(1)
		return
	# Configure only the detached visual/micro layout while setup(false)
	# keeps the world uninitialized; never apply scene population defaults.
	if cognition_required:
		var scenes=Scenes.new()
		scenes.start(sim)
		sim.micro_runtime.configure(scenes)
		if not sim.micro_runtime.enabled or not sim.creatures.is_empty():
			push_error("cognition pressure isolated perception setup")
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
	if cognition_required and not sim.cognition.enabled():
		push_error("cognition pressure requires enabled owner")
		quit(1)
		return
	var cognition_checks:int=0
	var cognition_peak_records:int=0
	var cognition_peak_owners:int=0
	var cognition_peak_per_owner:int=0
	var cognition_peak_orphans:int=0
	var cognition_peak_expired:int=0
	var cognition_restored:bool=false
	var samples:Array[int]=[]
	var minimum:=n
	var peak_memory:=0.0
	var peak_reserved:=0
	var completed:=0
	var opening_tick:int=sim.decision_tick
	for tick in range(ticks):
		if tick%15==0:
			sim.drop_food(float(tick%1200),8,"flake")
		var start:=Time.get_ticks_usec()
		var previous_tick:int=sim.decision_tick
		sim.tick()
		samples.append(Time.get_ticks_usec()-start)
		check(sim.decision_tick==previous_tick+1 and not sim.lifecycle_fault,"pressure tick must actually commit")
		if failed:
			break
		completed+=1
		minimum=mini(minimum,sim.creatures.size())
		peak_memory=maxf(peak_memory,Performance.get_monitor(Performance.MEMORY_STATIC))
		peak_reserved=maxi(peak_reserved,sim.life.reserved_count())
		if cognition_required:
			var stats:Dictionary=sim.cognition.stats()
			cognition_peak_records=maxi(cognition_peak_records,int(stats.records))
			cognition_peak_owners=maxi(cognition_peak_owners,int(stats.residents))
			check(int(stats.records)<=sim.creatures.size()*Cog.MAX_RECORDS and int(stats.decisions)<=int(stats.decisionLimit) and int(stats.plannerNodes)<=int(stats.plannerNodeLimit) and int(stats.socialChecks)<=int(stats.socialCheckLimit),"cognition pressure runtime budgets")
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
			if cognition_required:
				var now:float=Cog.clock_for(sim)
				var audit:Dictionary=sim.cognition.memory_audit(sim.creatures,now)
				cognition_checks+=1
				cognition_peak_per_owner=maxi(cognition_peak_per_owner,int(audit.maxPerResident))
				cognition_peak_orphans=maxi(cognition_peak_orphans,int(audit.orphanRecords))
				cognition_peak_expired=maxi(cognition_peak_expired,int(audit.expiredRecords))
				check(bool(audit.valid) and int(audit.orphanRecords)==0 and int(audit.expiredRecords)==0,"cognition pressure owner audit")

			if failed:
				break
	if cognition_required and not failed:
		check(cognition_peak_records>0 and cognition_peak_owners>0,"real tick produced cognition receipts")
		var now:float=Cog.clock_for(sim)
		var saved:Dictionary=JSON.parse_string(JSON.stringify(sim.cognition.wire_snapshot(sim.creatures,now),"",true,true))
		var restored=Cog.new()
		cognition_restored=restored.restore(saved,sim.creatures,now,sim.decision_tick) and Cog.snapshot_difference(sim.cognition.snapshot(sim.creatures),restored.snapshot(sim.creatures)).is_empty()
		check(cognition_restored,"expanded cohort exact cognition wire restoration")
	samples.sort()
	print("SCALE_WORLD_PRESSURE "+JSON.stringify({"kind":"headless_synthetic_ecosystem","population":n,"limit":Capacity.RELEASE_RESIDENTS,"backend":sim.native_backend,"completedTicks":completed,"committedDecisionTicks":sim.decision_tick-opening_tick,"requestedTicks":ticks,"p50Us":samples[int((samples.size()-1)*0.5)],"p95Us":samples[int((samples.size()-1)*0.95)],"maxUs":samples[-1],"peakGodotMemoryBytes":peak_memory,"minimumResidents":minimum,"peakReserved":peak_reserved,"births":sim.life.births,"deaths":sim.life.deaths,"finalResidents":sim.creatures.size(),"passed":not failed and completed==ticks,"cognition":{"requested":cognition_required,"enabled":sim.cognition.enabled(),"perceptionEnabled":sim.micro_runtime.enabled,"auditSamples":cognition_checks,"peakRecords":cognition_peak_records,"peakOwners":cognition_peak_owners,"peakRecordsPerResident":cognition_peak_per_owner,"peakOrphanRecords":cognition_peak_orphans,"peakExpiredRecords":cognition_peak_expired,"exactWireRestored":cognition_restored},"releaseCertified":false}))
	quit(1 if failed else 0)
