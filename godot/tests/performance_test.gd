extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Quality=preload("res://core/quality_controller.gd")
const Cache=preload("res://render/creature_cache.gd")
const FrameStats=preload("res://render/frame_stats.gd")
const DynamicScale=preload("res://render/dynamic_scale.gd")
var failures:=0
func check(ok: bool,label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func cache_queue_case() -> void:
	var cache=Cache.new()
	for stride in range(1,5):
		cache.frame_stride=stride
		for frame in range(-24,36):
			var quantized:int=cache.quantize_frame(frame)
			check(quantized>=0 and quantized<cache.FRAMES and quantized%stride==0,"bounded quantized frame")
	for tier in range(3):
		for cycle in range(4):
			for i in range(100):
				cache.request(cache.SHAPES[i%cache.SHAPES.size()],i+cycle,tier)
			check(cache.pending.size()<=cache.MAX_PENDING,"bounded cache queue at 100 residents")
		var queued:int=cache.pending.size()
		cache.request("custom:untrusted:shape",0,tier)
		check(cache.pending.size()==queued and cache.resolved_key.is_empty(),"unknown shape cannot allocate or reuse stale atlas region")
		cache.clear_cache()
		check(cache.pending.is_empty() and cache.textures.is_empty() and cache.atlas_pages.is_empty(),"cache reset releases all owned entries")
func _initialize() -> void:
	cache_queue_case()
	var ds=DynamicScale.new()
	var ds_value:=1.0
	for i in range(120):
		ds_value=ds.sample(0.05,ds_value,30,20.0)
	check(is_equal_approx(ds_value,0.875),"dynamic scale low windows")
	ds.reset()
	for i in range(40):
		ds_value=ds.sample(0.05,ds_value,30,20.0)
	check(is_equal_approx(ds_value,0.875),"pressure transition resets prior windows")
	var frame_stats=FrameStats.new()
	check(frame_stats.summary().samples==0,"empty frame sample")
	for i in range(300):
		frame_stats.add(10.0 if i<60 else 20.0)
	var fs: Dictionary=frame_stats.summary()
	check(fs.samples==240 and fs.p95Ms==20.0 and fs.counts[2]==240,"bounded frame window and histogram")
	var quality=Quality.new()
	for i in range(3):
		quality.observe(25.0)
	check(quality.tier==1,"quality downshift")
	for i in range(3):
		quality.observe(25.0)
	check(quality.tier==0 and quality.target_fps()==30,"low quality fallback")
	for i in range(8):
		quality.observe(30.0)
	check(quality.tier==1,"quality recovery hysteresis")
	quality.cycle()
	check(not quality.automatic and quality.tier==0,"manual override")
	for i in range(20):
		quality.observe(120.0)
	check(quality.tier==0,"manual remains stable")
	var sim=Sim.new()
	sim.setup(17)
	# Separate synthetic fixture; default stress retains full predation.
	var index_fixture:=OS.get_environment("NEONOCEAN_PERF_INDEX_FIXTURE")=="1"
	if index_fixture:
		sim.ecology.predation_enabled=false
	var spec: Dictionary=sim.creatures[0].spec.duplicate(true)
	spec.id="stress_fish"
	spec.count=100
	sim.apply_installed_species({"stress_fish":spec})
	sim._spawn_species(spec) # explicit synthetic performance fixture, not installation
	check(sim.creatures.size()==100,"capacity populated")
	var shared_spec:Dictionary=sim.creatures[0].spec
	check(shared_spec.is_read_only() and shared_spec.food.is_read_only(),"species definition recursively immutable")
	for resident in sim.creatures:
		check(is_same(resident.spec,shared_spec),"same species shares one immutable definition")
	var second_world=Sim.new()
	check(second_world.setup(19,false),"second world catalog setup")
	check(is_same(sim.bundled_region_specs["neon_fish"],second_world.bundled_region_specs["neon_fish"]),"same resource version shared across worlds")
	var definitions:Dictionary=sim.population_definitions()
	check(definitions.size()==sim.bundled_region_specs.size()+1 and definitions.has("stress_fish"),"cached bundled and installed definitions")
	definitions.erase("neon_fish")
	check(sim.population_definitions().has("neon_fish"),"catalog mapping isolated from caller")
	var initial_species: Dictionary={}
	for c in sim.creatures:
		var species_id: String=str(c.spec.id)
		initial_species[species_id]=int(initial_species.get(species_id,0))+1
	var resources: Dictionary={}
	for path in ["res://data/species.json","res://data/ocean_catalog_v1.json","res://data/species_visual_v2.json"]:
		resources[path]=FileAccess.get_sha256(path)
	var started:=Time.get_ticks_msec()
	var samples: Array[int]=[]
	var move_total:=0
	var eco_total:=0
	var life_total:=0
	var neighbor_total:=0
	var food_total:=0
	var pursuit_total:=0
	var snapshot_total:=0
	var food_index_total:=0
	var behavior_total:=0
	var integration_total:=0
	var native_total:=0
	var native_batch_total:=0
	var native_scalar_total:=0
	var indexed_ticks:=0
	var balance_step_total:=0
	var combat_step_total:=0
	var social_step_total:=0
	var territory_step_total:=0
	for i in range(3600):
		if i%15==0:
			sim.drop_food(float(i%1200),32,"flake")
		sim.tick()
		samples.append(sim.tick_us)
		move_total+=sim.movement_us
		eco_total+=sim.ecology_us
		life_total+=sim.life_us
		neighbor_total+=sim.neighbor_solver.worker_us
		food_total+=sim.food_query_us
		pursuit_total+=sim.pursuit_us
		snapshot_total+=sim.snapshot_us
		food_index_total+=sim.food_index_us
		behavior_total+=sim.behavior_us
		integration_total+=sim.integration_us
		native_total+=sim.native_us
		native_batch_total+=sim.native_batch_calls
		native_scalar_total+=sim.native_scalar_calls
		indexed_ticks+=int(sim.indexed_neighbors_used)
		balance_step_total+=sim.ecology.balance_step_us
		combat_step_total+=sim.ecology.combat_step_us
		social_step_total+=sim.ecology.social_step_us
		territory_step_total+=sim.ecology.territory_step_us
		if i%60==0:
			check(sim.creatures.size()+sim.life.reserved_count()<=100,"population bound")
			check(sim.foods.size()<=180 and sim.ecology.detritus.size()<=96,"particle bounds")
			check(sim.life.events.size()<=512 and sim.ecology.social.relations.size()<=768,"history bounds")
			check(sim.life.lineage.size()<=4096,"lineage bound")
			for c in sim.creatures:
				check(Vector2(c.pos).is_finite() and Vector2(c.vel).is_finite(),"finite movement")
	var elapsed_ms:=Time.get_ticks_msec()-started
	if index_fixture and sim.native_motion.indexed_requested:
		check(indexed_ticks>0,"requested indexed fixture must actually execute indexed native neighbor batches")
	if not sim.native_motion.indexed_requested:
		check(indexed_ticks==0,"explicit index opt-out")
	print("stress 3600 ticks elapsed ms: ",elapsed_ms)
	samples.sort()
	print("tick mean components ms: movement %.3f ecology %.3f life %.3f; p50 %.3f p95 %.3f max %.3f" % [move_total/3600000.0,eco_total/3600000.0,life_total/3600000.0,samples[1800]/1000.0,samples[3420]/1000.0,samples[-1]/1000.0])
	print("AI interval %d; mean neighbor %.3f ms food %.3f ms pursuit %.3f ms" % [sim.decision_interval,neighbor_total/3600000.0,food_total/3600000.0,pursuit_total/3600000.0])
	print("backend %s; mean snapshot %.3f ms food index %.3f ms behavior %.3f ms integration %.3f ms native span %.3f ms" % [sim.native_backend,snapshot_total/3600000.0,food_index_total/3600000.0,behavior_total/3600000.0,integration_total/3600000.0,native_total/3600000.0])
	print("native extended food/prey/integration: ",sim.extended_backend)
	# Collect scientific diagnostics after the timed interval. This is not a
	# natural-world acceptance case and cannot authorize the shadow ledger.
	var balance=sim.ecology.balance
	var waste: float=sim.ecology.waste_total()
	var five: Dictionary=balance.material.summary(sim.creatures,float(sim.ecology.nutrients),balance.stock_total(),waste)
	var six: Dictionary=balance.six_pool_gate(sim.creatures,float(sim.ecology.nutrients),waste)
	var report: Dictionary={"schemaVersion":1,"kind":"headless-tick","seed":17,"ticks":3600,
		"initialSpecies":initial_species,"resourceHashes":resources,"backend":sim.native_backend,
		"extended":sim.extended_backend,"decisionInterval":sim.decision_interval,"parallel":sim.parallel_neighbors,
		"nativeCalls":{"batch":native_batch_total,"scalar":native_scalar_total},"indexedNeighborsRequested":sim.native_motion.indexed_requested,"indexedNeighborsEnabled":sim.native_motion.indexed_enabled,"indexedNeighborTicks":indexed_ticks,"indexFixture":index_fixture,
		"elapsedMs":elapsed_ms,"tickUs":{"p50":samples[1799],"p95":samples[3419],"p99":samples[3563],"max":samples[-1]},
		"componentTotalUs":{"movement":move_total,"ecology":eco_total,"life":life_total,"neighbor":neighbor_total,
		"food":food_total,"pursuit":pursuit_total,"snapshot":snapshot_total,"foodIndex":food_index_total,
		"behavior":behavior_total,"integration":integration_total,"native":native_total,
		"balanceStep":balance_step_total,"combatStep":combat_step_total,"socialStep":social_step_total,"territoryStep":territory_step_total},
		"scientificDiagnostics":{"mode":sim.life.mode,"fiveResidual":five.residual,"sixPoolShadowGate":six,"authority":"fivePool","qualifiesNaturalSoak":false},
		"final":{"population":sim.creatures.size(),"births":sim.life.births,"deaths":sim.life.deaths,"captures":sim.ecology.captures},
		"passed":failures==0}
	print("NEON_PERF_REPORT ",JSON.stringify(report))
	print("quality and stress tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
