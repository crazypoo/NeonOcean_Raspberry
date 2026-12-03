extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Catalog=preload("res://core/ocean_catalog.gd")
const Bootstrap=preload("res://core/world_bootstrap.gd")
const Scenes=preload("res://core/scene_engine.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Balance=preload("res://core/ecobalance.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func budget(sim) -> void:
	var b=sim.ecology.balance
	var v:Dictionary=b.material.summary(sim.creatures,sim.ecology.nutrients,b.stock_total(),sim.ecology.waste_total())
	check(absf(float(v.residual))<0.005,"five-pool budget")
func test_acclimation() -> void:
	var sim=Sim.new()
	sim.setup(42)
	var c:Dictionary={"spec":sim.population_definitions()["clownfish"],"health":100.0,"satiety":90.0}
	var initial:float=Balance.stressor(c,32.0,35.0,80.0,90.0,"free")
	for i in range(8640):
		Balance.acclimation_step(c,32.0,80.0,90.0,"free",10.0)
	check(absf(float(c.thermal_acclimation)-0.9)<0.0001,"bounded species-dependent tolerance")
	check(Balance.stressor(c,32.0,35.0,80.0,90.0,"free")<initial,"mild thermal stress reduced")
	check(is_equal_approx(Balance.stressor(c,32.0,35.0,80.0,90.0,"strict"),initial),"strict ignores acclimation")
	check(Balance.stressor(c,40.0,35.0,20.0,20.0,"fantasy")>initial,"severe environmental risk remains")
	for i in range(8640):
		Balance.acclimation_step(c,40.0,20.0,20.0,"fantasy",10.0)
	check(is_zero_approx(float(c.thermal_acclimation)),"extreme stress cannot grow adaptation")
	c.spec={"id":"custom_test","shape":"fish","habitat":{"temperatureC":[18,29]}}
	for i in range(8640):
		Balance.acclimation_step(c,30.0,80.0,90.0,"fantasy",10.0)
	check(is_zero_approx(float(c.thermal_acclimation)),"signed custom constraints unchanged")
	var juvenile:Dictionary={"spec":sim.population_definitions()["clownfish"],"stage":"juvenile","health":100.0,"satiety":90.0,"energy":90.0}
	for i in range(8640):
		Balance.acclimation_step(juvenile,32.0,80.0,90.0,"free",10.0)
	check(is_equal_approx(float(juvenile.thermal_acclimation),0.45),"juvenile tolerance capacity reduced")
	check(juvenile.energy<90.0 and juvenile.satiety<90.0,"acclimation has nutrition cost")
	check(is_equal_approx(float(Balance.thermal_bounds(juvenile,"strict")[1]),31.0),"strict tolerance unaffected")
func matrix_case(cat) -> void:
	var sim=Sim.new()
	sim.setup(91,false)
	var defs:Dictionary=sim.population_definitions()
	var checks:=0
	var counts:Dictionary={"strict":0,"free":0,"fantasy":0}
	var strict_pairs:Array[String]=[]
	for ocean in cat.oceans():
		for biome in cat.biomes(ocean.id):
			if not biome.runtime.ready:
				continue
			sim.bootstrap_config={"config":{"biomeId":biome.id}}
			sim.ecology.sync_region(sim)
			var env:Dictionary=biome.environment
			sim.ecology.temperature=(float(env.temperatureC[0])+float(env.temperatureC[1]))*0.5
			sim.ecology.salinity=(float(env.salinityPSU[0])+float(env.salinityPSU[1]))*0.5
			sim.ecology.light=float(env.light)
			sim.ecology.oxygen=90.0
			for sid in defs:
				var spec:Dictionary=defs[sid]
				var recommended:bool=sim.habitat_recommendations(sid).has(biome.id)
				for policy in ["strict","free","fantasy"]:
					var reason:String=sim.habitat_reason(sid,policy)
					var best:Dictionary=sim.habitat_spawn_layer(spec,(float(spec.min_y)+float(spec.max_y))*0.5,policy=="fantasy")
					check(reason!="ok" or not best.is_empty(),"admission layer "+sid+"/"+biome.id+"/"+policy)
					if reason=="ok":
						counts[policy]+=1
						if policy=="strict":
							strict_pairs.append(str(sid)+"/"+str(biome.id))
						check(best.hard.is_empty(),"no structural risk in admission "+sid)
						check(policy=="fantasy" or (not best.risks.has("temperature_low") and not best.risks.has("temperature_high")),"thermal fence "+sid+"/"+policy)
					if policy=="strict":
						check((reason=="ok")==recommended,"baseline recommendation parity "+sid+"/"+biome.id)
					if not biome.runtime.surfaceAccess and sim.ecology.habitat.Behavior.BREATHERS.has(spec.shape):
						check(reason!="ok","no air admission "+sid+"/"+biome.id)
					checks+=1
	check(checks==5400,"full 120 x 15 x 3 matrix")
	strict_pairs.sort()
	# Keep the historical 249 identities plus the explicit MASTER-031
	# additions frozen. An equal total with different identities must fail.
	print("REGIONAL_STRICT_ADMISSIONS "+JSON.stringify(strict_pairs))
	var reference:Variant=JSON.parse_string(FileAccess.get_file_as_string("res://tests/fixtures/regional_admission_reference_v1.json"))
	check(reference is Dictionary,"reference matrix fixture")
	if reference is Dictionary:
		var expected:Array[String]=[]
		for pair in reference.baselineStrictPairs:
			expected.append(str(pair))
		for pair in reference.addedStrictPairs:
			expected.append(str(pair))
		expected.sort()
		check(reference.baselineStrictPairs.size()==249 and reference.addedStrictPairs.size()==7,"reference matrix historical delta")
		check(strict_pairs==expected,"reference matrix strict identity set")
		# Godot JSON parses numeric values as floats; compare each exact
		# integral value rather than Variant dictionary type equality.
		var totals:Variant=reference.expectedTotals
		check(totals is Dictionary,"reference matrix totals schema")
		if totals is Dictionary:
			check(totals.size()==counts.size(),"reference matrix totals keys")
			for policy in counts:
				var expected_count:Variant=totals.get(policy)
				check((expected_count is float or expected_count is int) and float(expected_count)==float(counts[policy]),"reference matrix total "+policy)
	print("habitat matrix cases: ",checks," admitted ",counts)
func local_boundary_case() -> void:
	var sim=Sim.new()
	sim.setup(91,false)
	sim.bootstrap_config={"config":{"biomeId":"indian_deep"}}
	sim.ecology.sync_region(sim)
	sim.ecology.temperature=7.5
	sim.ecology.salinity=35.0
	sim.ecology.oxygen=90.0
	sim.ecology.light=0.02
	var spec:Dictionary=sim.population_definitions()["west_indian_ocean_coelacanth"]
	var h=sim.ecology.habitat
	check(sim.habitat_reason(spec.id,"strict")=="ok" and sim.habitat_recommendations(spec.id).has("indian_deep"),"reviewed coelacanth slope refuge")
	var layer:Dictionary=sim.habitat_spawn_layer(spec,400.0,false,true)
	check(not layer.is_empty() and layer.current.depthMeters>=150.0 and layer.current.depthMeters<=700.0 and layer.current.temperatureC>=12.0,"coelacanth physical projection")
	var deep:Dictionary=h.local_assessment(spec,[12.0,23.0],650.0,7.5,35.0,90.0,0.02)
	check(deep.hard.has("depth_mismatch") and deep.risks.has("temperature_low"),"wrong depth is not rescued by fantasy")
	var individual:Dictionary=sim._spawn_individual(spec,Vector2(640.0,650.0),1.0)
	check(not individual.is_empty() and h.depth(individual.pos.y)<=700.0,"spawn uses reviewed activity band")
	sim.world_ready=true
	var before:int=sim.creatures.size()
	var reply:Dictionary=sim.population_mutate({"op":"population_add","speciesId":spec.id,"count":3,"revision":sim.population_revision,"request":"00000000-0000-4000-8000-000000000099"})
	check(reply.ok and reply.affected.size()==3 and sim.creatures.size()==before+3,"batch placement complete")
	for c in sim.creatures:
		check(h.depth(c.pos.y)<=700.0,"all batch placements respect physical depth")
	sim.ecology.oxygen=15.0
	check(sim.habitat_spawn_layer(spec,400.0,false,true).is_empty(),"oxygen shortage blocks migration and birth")
	check(sim.habitat_reason(spec.id,"strict")=="ok","manual low oxygen is an advisory risk")
	sim.bootstrap_config={"config":{"biomeId":"pacific_reef"}}
	sim.ecology.sync_region(sim)
	var fish:Dictionary=sim.population_definitions()["clownfish"]
	var low:float=h.temperature_at(200.0,27.0)
	var salt:float=h.salinity_at(200.0,35.0)
	var narrow:Dictionary=fish.duplicate(true)
	narrow.id="narrow_signed_fixture"
	# Synthetic signed fixture intentionally spans y=200. The original
	# cloned clownfish activity band excluded the very point used to define
	# its narrow intersection; no solver can admit that impossible input.
	narrow.min_y=130.0
	narrow.max_y=520.0
	narrow.habitat={"temperatureC":[low-0.0005,low+0.0005],"salinityPSU":[salt-0.0005,salt+0.0005],"depthMeters":[0.0,11000.0],"biomes":["pacific_reef"]}
	var witness:Dictionary=h.local_assessment(narrow,narrow.habitat.temperatureC,200.0,27.0,35.0,90.0,0.8)
	check(witness.hard.is_empty() and witness.risks.is_empty(),"narrow fixture has physical witness")
	var found:Dictionary=h.best_layer(narrow,narrow.habitat.temperatureC,520.0,27.0,35.0,90.0,0.8,false,true)
	check(not found.is_empty(),"narrow local intersection between samples")
	if not found.is_empty():
		check(found.hard.is_empty() and found.risks.is_empty(),"narrow solver preserves all physical limits")
	var at_boundary:Dictionary=h.local_assessment(fish,[low,low],200.0,27.0,35.0,90.0,0.8)
	check(not at_boundary.risks.has("temperature_low") and not at_boundary.risks.has("temperature_high"),"inclusive temperature boundary")
	var outside:Dictionary=h.local_assessment(fish,[low+0.01,low+1.0],200.0,27.0,35.0,90.0,0.8)
	check(outside.risks.has("temperature_low"),"temperature epsilon not excessive")

func breathing_and_refuge_case() -> void:
	var sim=Sim.new()
	sim.setup(92,false)
	sim.bootstrap_config={"config":{"biomeId":"arctic_ice"}}
	sim.ecology.sync_region(sim)
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.life.time_scale=1
	sim.ecology.balance.migration_enabled=false
	sim.ecology.balance.events_enabled=true
	sim.ecology.predation_enabled=false
	var h=sim.ecology.habitat
	var env:Dictionary=h.profile.environment
	sim.ecology.temperature=(float(env.temperatureC[0])+float(env.temperatureC[1]))*0.5
	sim.ecology.salinity=(float(env.salinityPSU[0])+float(env.salinityPSU[1]))*0.5
	sim.ecology.oxygen=90.0
	var seal:Dictionary=sim._spawn_individual(sim.population_definitions()["ringed_seal"],Vector2(640.0,300.0),1.0)
	check(not seal.is_empty(),"polar route test founder")
	if seal.is_empty():
		return
	h.sea_ice=0.92
	h.event="storm"
	h.event_until=120.0
	seal.pos=Vector2(640.0,300.0)
	seal.air_seconds=h.breath_limit(seal.spec)*0.75
	seal.protected=true
	var hit_surface:=false
	var recovered:=false
	for i in range(1800):
		h.sea_ice=0.92
		sim.current=Vector2(9.0,1.2)
		sim.tick(1.0/30.0)
		if float(seal.air_seconds)==0.0:
			hit_surface=true
			check(h.surface_open(seal.pos.x),"breathing occurs through an opening")
		if hit_surface and float(seal.air_recovery)==0.0:
			recovered=true
			break
	check(hit_surface and recovered,"storm ice route completes real motion and recovery")
	var previous_y:float=seal.pos.y
	sim.tick(1.0/30.0)
	check(absf(float(seal.pos.y)-previous_y)<10.0,"no instant jump on return from surface")
	# Isolated local physiology drives persistent better-layer selection.
	sim.bootstrap_config={"config":{"biomeId":"pacific_reef"}}
	sim.ecology.sync_region(sim)
	sim.ecology.temperature=27.0
	sim.ecology.salinity=35.0
	sim.ecology.oxygen=42.0
	var fish:Dictionary=sim.population_definitions()["clownfish"]
	var c:Dictionary={"spec":fish,"uuid":"refuge-fixture","pos":Vector2(640.0,float(fish.max_y)),"stage":"adult"}
	var thermal:Array=Balance.thermal_bounds(c,"strict")
	var risk:Dictionary=h.survival_assessment(fish,thermal,c.pos.y,27.0,35.0,42.0,0.8,90.0)
	sim.update_habitat_refuge(c,risk)
	check(risk.risks.has("low_oxygen") and sim.habitat_refuges.has(c.uuid),"hypoxia creates a persistent refuge")
	if sim.habitat_refuges.has(c.uuid):
		var y:float=sim.habitat_refuges[c.uuid]
		check(h.oxygen_at(y,42.0)>h.oxygen_at(c.pos.y,42.0),"refuge improves local oxygen")

func local_route_case() -> void:
	var sim=Sim.new()
	sim.setup(42,false)
	var h=sim.ecology.habitat
	check(h.configure("atlantic_shelf"),"local route habitat")
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["blue_whale"],Vector2(640,320),1.0)
	if c.is_empty():
		check(false,"local route resident")
		return
	c.satiety=90.0
	c.energy=90.0
	h.migration_window=true
	h.route_phase=0.2
	check(h.seasonal_goal(c)>0.0,"outbound route")
	c.pos.x=1080.0
	check(h.seasonal_goal(c)==0.0,"stopover zone")
	h.route_phase=0.8
	check(h.seasonal_goal(c)<0.0,"return route")
	c.protected=true
	check(h.seasonal_goal(c)==0.0,"protected resident not routed")

func vent_energy_case() -> void:
	var sim=Sim.new()
	sim.setup(43,false)
	var eco=sim.ecology
	var h=eco.habitat
	check(h.configure("pacific_deep"),"deep experimental habitat")
	var c:Dictionary=sim._register_individual(sim.bundled_region_specs["tube_worm"],Vector2(640,600),1.0)
	sim.life.set_mode("natural")
	eco.balance.set_flags(4)
	eco.oxygen=90.0
	h.sync_column(eco)
	var before:float=eco.nutrients
	h.vent_step(sim,eco,10.0)
	check(h.vent_production==0.0,"ordinary deep world has no implicit vent")
	check(h.configure_vent(),"explicit deep vent")
	if sim.graph_kernel!=null and sim.graph_kernel.has_method("vent_initialize_commit"):
		var initialized:Dictionary=sim.graph_kernel.graph_checkpoint()
		check(initialized.auxiliary.vent_enabled and initialized.auxiliary.vent_fuel==24.0 and initialized.ventReagents.carbon==6.0,"atomic native vent opening")
		check(h.vent_reagents.is_read_only(),"immutable vent reagent projection")
		check(sim.graph_kernel.vent_initialize_commit(h.vent_opening(),true,"pacific_deep").is_empty(),"reject second opening")
		check(sim.graph_kernel.graph_checkpoint()==initialized,"duplicate initialization is non-mutating")
		var bad_aux:Dictionary=initialized.auxiliary.duplicate(true)
		bad_aux.vent_fuel=0.0
		check(not sim.graph_kernel.aux_sync(bad_aux),"live aux sync cannot reset the vent")
		check(not sim.graph_kernel.aux_commit("vent_fuel",24.0,0.0),"individual vent scalar write rejected")
		check(not sim.graph_kernel.graph_mutate("ventReagents",h._vent_reagents,0,"carbon",0.0),"individual vent reagent write rejected")
		check(sim.graph_kernel.graph_checkpoint()==initialized and not sim.graph_kernel.graph_faulted(),"rejected bypasses leave native owner unchanged")
	h.vent_step(sim,eco,10.0)
	check(h.vent_production>0.0 and eco.nutrients<before and float(c.digest_mass)>0.0,"vent converts existing substrate")
	check(h.vent_fuel<24.0 and h.vent_fuel_imported==0.0,"closed vent uses finite opening energy")
	check(absf(h.vent_fuel+h.vent_fuel_used-24.0)<0.00001,"closed chemical energy budget")
	check(h.valid_reagents(h.vent_reagents,h.vent_production),"balanced reaction equivalents")
	check(h.vent_reagents.carbonImported==0.0 and h.vent_reagents.oxygenImported==0.0,"closed vent no reagent imports")
	if sim.graph_kernel!=null and sim.graph_kernel.has_method("vent_react_commit"):
		var g:Dictionary=sim.graph_kernel.graph_checkpoint()
		check(g.ventReagents==h.vent_reagents and g.auxiliary.vent_fuel==h.vent_fuel and g.auxiliary.vent_production==h.vent_production,"vent native checkpoint matches published inventory")
		var opening:Dictionary=h.vent_opening()
		var water_before:float=eco.nutrients
		var ledger_before:PackedFloat64Array=eco.balance.native_material_opening()
		var physi_before:PackedFloat64Array=eco.balance.native_physiology_opening(c)
		check(sim.graph_kernel.vent_react_commit(str(c.uuid),opening,physi_before,ledger_before,{}).is_empty(),"invalid vent request rejected")
		check(sim.graph_kernel.graph_checkpoint()==g and eco.nutrients==water_before and eco.balance.native_material_opening()==ledger_before and eco.balance.native_physiology_opening(c)==physi_before,"rejected vent leaves every tested domain unchanged")
	var production:float=h.vent_production
	c.pos=Vector2(100.0,600.0)
	h.vent_step(sim,eco,10.0)
	check(h.vent_production==production,"outside mixing field no chemosynthetic transfer")
	c.pos=Vector2(640.0,600.0)
	check(not h.configure_vent(),"no reset of opening fuel")
	budget(sim)
	var snapshot:Dictionary=h.state()
	var clone=eco.habitat.get_script().new()
	check(clone.restore(snapshot,"pacific_deep"),"vent energy persistence")
	check(is_equal_approx(float(clone.vent_fuel),h.vent_fuel),"fuel preserved")
	check(clone.vent_reagents==h.vent_reagents,"reagent inventory preserved")
	var bad:Dictionary=snapshot.duplicate(true)
	bad.vent.reagents.sulfurProduct+=1.0
	check(not clone.restore(bad,"pacific_deep"),"reject unbalanced reaction products")
	var legacy:Dictionary=snapshot.duplicate(true)
	legacy.vent.erase("reagents")
	check(clone.restore(legacy,"pacific_deep") and clone.vent_reagents.baselineProduction==h.vent_production and clone.vent_reagents.extent==0.0,"legacy calibration epoch without fabricated historical reactions")
	var old:Dictionary=snapshot.duplicate(true)
	old.erase("vent")
	check(clone.restore(old,"pacific_deep") and not clone.vent_enabled,"legacy deep world remains non-vent")
	if sim.graph_kernel!=null and sim.graph_kernel.has_method("vent_initialize_commit"):
		var active_before:Dictionary=sim.graph_kernel.graph_checkpoint()
		check(not h.configure("invalid_biome") and sim.graph_kernel.graph_checkpoint()==active_before,"invalid region does not reset native vent")
		check(h.configure("pacific_reef"),"explicit new region clears vent")
		var reset:Dictionary=sim.graph_kernel.graph_checkpoint()
		check(not reset.auxiliary.vent_enabled and reset.auxiliary.vent_fuel==0.0 and reset.auxiliary.vent_production==0.0 and reset.ventReagents.is_empty(),"native vent reset clears all compartments")
		check(not h.vent_enabled and h.vent_reagents.is_empty() and sim.graph_consistent(),"reset projection consistent")

func vent_preset_case() -> void:
	var sim=Sim.new()
	sim.setup(45,false)
	var scenes=Scenes.new()
	var request={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000045","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":"pacific","biomeId":"pacific_deep","mode":"natural","timeScale":1,"acceptProvisional":true,"ventField":true}}
	check(Bootstrap.generate(sim,scenes,request),"explicit new vent preset")
	check(sim.ecology.habitat.vent_enabled and sim.ecology.habitat.vent_fuel==24.0,"vent opening energy")
	check(sim.creatures.filter(func(c:Dictionary)->bool: return c.spec.id=="tube_worm").size()==3,"vent-specific founding cohort")
	check(sim.creatures.size()==20,"vent preview population parity")
	for resident in sim.creatures:
		if resident.spec.id=="tube_worm":
			check(sim.ecology.habitat.vent_mixing_factor(resident.pos)>0.0,"vent founders placed in mixing interface")
	var copy=Sim.new()
	copy.setup(46,false)
	check(Snapshot.restore(copy,Snapshot.capture(sim,scenes)) and copy.ecology.habitat.vent_enabled,"vent preset restore")
	var bad:Dictionary=request.duplicate(true)
	bad.config.biomeId="pacific_reef"
	var surface=Sim.new()
	surface.setup(47,false)
	check(not Bootstrap.generate(surface,Scenes.new(),bad),"surface vent request rejected")

func biogenic_bed_case() -> void:
	var sim=Sim.new()
	sim.setup(57,false)
	var eco=sim.ecology
	var h=eco.habitat
	check(h.configure("pacific_reef"),"reef bed fixture")
	sim.ecology.biome_id="pacific_reef"
	sim.life.set_mode("natural")
	eco.oxygen=95.0
	eco.quality=95.0
	eco.light=1.0
	var coral:Dictionary=sim._register_individual(sim.bundled_region_specs["coral"],Vector2(640,665),1.0)
	h.bed.step(sim,eco,h,86400.0)
	var key:=str(h.bed.index_at(coral.pos))
	check(h.bed.cells.has(key) and h.bed.carbonate<24.0,"living coral creates bounded mineral framework")
	if h.bed.cells.has(key):
		var before:float=h.bed.cells[key].reef
		sim.creatures.erase(coral)
		h.bed.step(sim,eco,h,3600.0)
		check(h.bed.cells.has(key) and float(h.bed.cells[key].reef)>0.0 and float(h.bed.cells[key].reef)<before,"dead colony leaves gradually eroding framework")
	var saved:Dictionary=h.bed.state()
	var detached:Dictionary=h.bed.cells.duplicate(true)
	detached.clear()
	check(h.bed.state()==saved,"bed read projection cannot alter inventory")
	if sim.graph_kernel!=null and sim.graph_kernel.has_method("bed_commit"):
		var graph_before:Dictionary=sim.graph_kernel.graph_checkpoint()
		check(graph_before.bed==saved and graph_before.is_read_only() and graph_before.bed.cells.is_read_only(),"native bed checkpoint is recursively immutable")
		var malformed:Dictionary=saved.duplicate(true)
		malformed.carbonate+=1.0
		check(not sim.graph_kernel.bed_commit(h.bed._graph_binding_root(),malformed),"native bed rejects unbalanced candidate")
		check(sim.graph_kernel.graph_checkpoint()==graph_before and h.bed.state()==saved,"rejected native bed leaves both states unchanged")
	var copy=h.bed.get_script().new()
	check(copy.restore(saved),"substrate inventory round trip")
	var corrupt:Dictionary=saved.duplicate(true)
	corrupt.carbonate+=1.0
	check(not copy.restore(corrupt),"reject manufactured carbonate")
	check(copy.restore(null) and copy.cells.is_empty(),"old save starts with no fabricated structures")
	check(h.configure("indian_seagrass"),"seagrass bed fixture")
	eco.biome_id="indian_seagrass"
	var grass:Dictionary=sim._register_individual(sim.bundled_region_specs["seagrass"],Vector2(640,610),1.0)
	h.bed.step(sim,eco,h,86400.0)
	var gkey:=str(h.bed.index_at(grass.pos))
	check(h.bed.cells.has(gkey) and h.bed.suspended<24.0,"rooted grass traps finite sediment")
	sim.creatures.erase(grass)
	h.event="storm"
	h.bed.step(sim,eco,h,86400.0)
	check(h.bed.restore(h.bed.state()),"sediment budget survives storm erosion")
	var catalog=h.Catalog.new()
	check(catalog.load_catalog() and int(catalog.biome("indian_seagrass").seedPopulation.get("seagrass",0))==3,"seagrass preset actually seeds rooted plants")
	
func _initialize() -> void:
	biogenic_bed_case()
	vent_preset_case()
	vent_energy_case()
	local_route_case()
	test_acclimation()
	var cat=Catalog.new()
	check(cat.load_catalog(),"catalog")
	matrix_case(cat)
	local_boundary_case()
	breathing_and_refuge_case()
	var ready:=0
	for ocean in cat.oceans():
		for biome in cat.biomes(ocean.id):
			var sim=Sim.new()
			sim.setup(42,false)
			var scenes=Scenes.new()
			var record:Dictionary={"schemaVersion":1,"requestId":"00000000-0000-4000-8000-000000000001","modeRevision":0,"lifetimeRevision":0,"config":{"catalogVersion":1,"oceanId":ocean.id,"biomeId":biome.id,"mode":"natural","timeScale":365,"acceptProvisional":true}}
			var ok:bool=Bootstrap.generate(sim,scenes,record)
			check(ok==biome.runtime.ready,"bootstrap "+biome.id)
			if not ok:
				check(sim.creatures.is_empty(),"blocked has no founders")
				continue
			ready+=1
			check(sim.creatures.size()==biome.seedCapacity and not sim.world_ready,"seed fence "+biome.id)
			sim.world_ready=true
			if biome.id=="pacific_reef":
				sim.ecology.temperature=27.0
				check(sim.habitat_reason("emperor_penguin","strict")=="region_mismatch","strict geography")
				check(sim.habitat_reason("emperor_penguin","free")=="temperature_high","free thermal fence")
				check(sim.habitat_reason("emperor_penguin","fantasy")=="ok","fantasy manual admission")
				check(sim.habitat_recommendations("emperor_penguin").has("southern_ice"),"polar recommendation")
				check(sim.habitat_reason("hawaiian_monk_seal","strict")=="ok","formerly missing Pacific seal")
				var preview:Dictionary=sim.population_policy_impact()
				check(preview.has("strict") and preview.has("free") and preview.has("fantasy"),"preview all policies")
				var polar:Dictionary=sim.population_definitions()["emperor_penguin"]
				var diagnostic:Dictionary=sim.population_habitat_diagnostic(polar,"region_mismatch")
				check(diagnostic.reasons.has("region_mismatch") and diagnostic.reasons.has("temperature_high") and diagnostic.risk=="high","multiple diagnostic reasons")
				var count:int=sim.creatures.size()
				var preview_revision:int=sim.population_revision
				check(sim.population_set_policy({"policy":"fantasy","request":"00000000-0000-4000-8000-000000000004","revision":preview_revision}).ok,"policy switch")
				check(sim.population_set_policy({"policy":"strict","request":"00000000-0000-4000-8000-000000000005","revision":sim.population_revision}).ok and sim.creatures.size()==count,"strict never removes creatures")
			if biome.id=="atlantic_reef":
				sim.ecology.temperature=27.0
				var candidate:Dictionary={"spec":sim.population_definitions()["clownfish"],"pos":Vector2(640,350),"health":100.0,"satiety":90.0,"stage":"adult","genome":{"size":1.0}}
				sim.ecology.oxygen=90.0
				sim.ecology.quality=90.0
				check(sim.ecology.balance.regional_birth_room(sim,candidate,1)==0,"strict breeding region fence")
				sim.habitat_policy="free"
				sim.ecology.sync_region(sim)
				# Place the hypothetical parent in a genuinely viable layer; do not
				# widen the habitat or skip the local birth policy to pass a test.
				var layer:Dictionary=sim.habitat_spawn_layer(candidate.spec,350.0,false,true)
				check(not layer.is_empty(),"mixed birth fixture viable layer")
				if not layer.is_empty():
					candidate.pos=Vector2(640.0,float(layer.y))
				var balance=sim.ecology.balance
				var old_stock:float=float(balance.stocks.zoo)
				balance.grow("zoo",maxf(0.0,300.0-old_stock),true)
				var room:int=balance.regional_birth_room(sim,candidate,1)
				var assessment:Dictionary=sim.ecology.habitat.local_assessment(candidate.spec,Balance.thermal_bounds(candidate,"free"),float(candidate.pos.y),sim.ecology.temperature,sim.ecology.salinity,sim.ecology.oxygen,sim.ecology.light)
				check(room==1,"mixed viable breeding with resources "+str({"resourceRoom":balance.resource_birth_room(sim,candidate,1),"localHard":assessment.hard,"localRisks":assessment.risks,"stock":balance.stocks.zoo,"regionBudget":sim.scale_region_budget_enabled}))
				balance.take("zoo",float(balance.stocks.zoo),true)
				check(balance.resource_conflict(candidate.spec,candidate.spec),"shared depleted stock competition")
				check(balance.regional_birth_room(sim,candidate,1)==0,"mixed breeding stock scarcity")
				balance.grow("zoo",old_stock,true)
				sim.habitat_policy="strict"
				sim.ecology.sync_region(sim)
			if biome.id=="indian_reef":
				sim.ecology.temperature=28.0
				check(sim.habitat_reason("seychelles_anemonefish","strict")=="ok","formerly missing Indian anemonefish")
			if biome.id=="atlantic_shelf":
				sim.ecology.temperature=11.0
				check(sim.habitat_reason("sperm_whale","strict")=="ok","surface-connected visitor")
			if not biome.runtime.surfaceAccess:
				check(sim.habitat_reason("sperm_whale","fantasy")=="surface_required","all policies retain air access")
				check(sim.habitat_reason("phytoplankton","fantasy")=="light_required","all policies retain light access")
			var h=sim.ecology.habitat
			var b=sim.ecology.balance
			b.migration_enabled=false
			b.events_enabled=false
			check(h.has_surface()==biome.runtime.surfaceAccess,"surface access")
			var custom:Dictionary={"id":"custom_regional_test","shape":"fish","min_y":130,"max_y":520,"habitat":{"biomes":[biome.id],"temperatureC":[-2,40],"salinityPSU":[0,45],"depthMeters":[0,11000]}}
			check(sim.custom_habitat_allows(custom),"declared regional admission")
			custom.trophic={"role":"consumer","stocks":["benthos"],"prey":["shrimp"]}
			check(sim.ecology.Balance.stock_options(custom)==["benthos"],"custom stock diet")
			check(sim.ecology.FoodWeb.allows(custom,{"id":"shrimp","shape":"shrimp"}),"explicit custom prey")
			check(not sim.ecology.FoodWeb.allows(custom,{"id":"orca","shape":"orca"}),"no implicit prey")
			check(sim.ecology.FoodWeb.region_spec(biome.id,custom),"custom region graph")
			check(not sim.ecology.FoodWeb.region_spec("not_this_biome",custom),"custom graph region fence")
			var predator:Dictionary={"uuid":"author-predator","spec":custom,"stage":"adult","genome":{"size":1.0}}
			var shrimp:Dictionary={"uuid":"prey-shrimp","spec":{"id":"shrimp","shape":"shrimp"},"stage":"adult","genome":{"size":1.0}}
			sim.ecology.sync_region(sim)
			check(sim.ecology.eligible_encounter(predator,shrimp)==sim.ecology.FoodWeb.region_allows(biome.id,"shrimp"),"runtime custom prey region fence")
			var filter:Dictionary=predator.duplicate(true)
			filter.spec.trophic.role="filter"
			filter.spec.trophic.prey=["orca"]
			var whale:Dictionary={"uuid":"prey-orca","spec":{"id":"orca","shape":"orca"},"stage":"adult","genome":{"size":1.0}}
			check(not sim.ecology.encounter_allowed(filter,whale),"authored filter cannot bypass large prey bound")
			custom.habitat.biomes=["not_this_biome"]
			check(sim.custom_habitat_reason(custom)=="region_mismatch","wrong region rejected")
			custom.habitat.biomes=[biome.id]
			custom.habitat.depthMeters=[0,1]
			check(sim.custom_habitat_reason(custom)=="depth_mismatch","wrong depth rejected")
			custom.habitat.depthMeters=[0,11000]
			custom.habitat.salinityPSU=[0,0]
			check(sim.custom_habitat_reason(custom)=="salinity_high","wrong salinity rejected")
			custom.habitat.salinityPSU=[0,45]
			custom.habitat.depthMeters=[0,11000]
			sim.installed_specs[custom.id]=custom
			check(sim.habitat_recommendations(custom.id).has(biome.id),"signed authored profile recommendation")
			custom.habitat.salinityPSU=[0,0]
			sim.installed_specs[custom.id]=custom
			check(not sim.habitat_recommendations(custom.id).has(biome.id),"signed incompatible profile not recommended")
			for policy in ["strict","free","fantasy"]:
				check(sim.habitat_reason(custom.id,policy)=="salinity_high","signed custom fence "+policy)
			sim.installed_specs.erase(custom.id)
			check(is_equal_approx(h.depth(35.0),float(biome.depthMeters[0])) and is_equal_approx(h.depth(690.0),float(biome.depthMeters[1])),"depth endpoints")
			check(h.pressure_at(690.0)>=h.pressure_at(35.0),"pressure monotonic")
			h.step(sim,sim.ecology,10.0)
			check(h.clock==10.0,"independent environmental clock")
			check(h.route_phase>=0.0 and h.route_phase<1.0,"bounded route phase")
			check(h.sea_ice>=0.0 and h.sea_ice<=0.92 and sim.ecology.light>=0.0 and sim.ecology.light<=1.0,"bounded environment")
			check(h.snow_imported==0.0,"closed world no snow import")
			if not h.has_surface():
				check(float(b.stocks.phyto)==0.0 and float(b.stocks.seaweed)==0.0,"no initial surface producers")
				b.migration_enabled=true
				h.step(sim,sim.ecology,10.0)
				check(h.snow_imported>0.0 and h.snow_recycled>0.0,"snow transfer")
				check(not sim.regional_available("sperm_whale"),"air breather barred")
				b.step(sim,sim.ecology)
				check(float(b.stocks.phyto)==0.0 and float(b.stocks.seaweed)==0.0,"no deep photosynthesis")
			for c in sim.creatures:
				if h.Behavior.BREATHERS.has(c.spec.shape):
					c.air_seconds=h.breath_limit(c.spec)
					check(h.needs_air(c),"air seeking")
					h.air_step(c,Vector2(h.surface_x(c.pos.x),35.0),1.0,true)
					check(c.air_seconds==0.0 and c.air_recovery>0.0,"air replenished and recovery")
					h.air_step(c,Vector2(h.surface_x(c.pos.x),35.0),3.0,true)
					check(c.air_recovery==0.0,"recovery completes")
					var suffocating:Dictionary=c.duplicate(true)
					suffocating.health=0.01
					suffocating.protected=false
					suffocating.air_seconds=h.breath_limit(c.spec)
					h.air_step(suffocating,Vector2(640,500),1.0,true,true)
					check(suffocating.health==0.0 and sim.life.death_reason(suffocating,false,sim.ecology)=="air_deprivation","natural air death and attribution")
					suffocating=c.duplicate(true)
					suffocating.health=1.0
					suffocating.protected=true
					suffocating.air_seconds=h.breath_limit(c.spec)
					h.air_step(suffocating,Vector2(640,500),1.0,true,true)
					check(suffocating.health==1.0 and not suffocating.get("fatal_air_deprivation",false),"protected air floor")
			check(absf(h.column.total()-sim.ecology.nutrients)<0.0001,"column total")
			var before:float=h.column.total()
			for rate in [0.0,0.01,0.025,0.1]:
				h.column.mix(rate)
				check(absf(h.column.total()-before)<0.0001,"mix conservation")
			budget(sim)
			var clock:float=h.clock
			sim.life.set_mode("view")
			h.step(sim,sim.ecology,10.0)
			check(h.clock==clock,"view freezes environment")
			sim.life.set_mode("natural")
			b.events_enabled=true
			h.event="low_oxygen"
			h.event_until=h.clock+100.0
			var oxygen:float=sim.ecology.oxygen
			h.step(sim,sim.ecology,10.0)
			check(sim.ecology.oxygen<oxygen,"event affects water")
			b.events_enabled=false
			h.step(sim,sim.ecology,10.0)
			check(h.event=="","event toggle")
			check(h.recovery_kind=="low_oxygen" and h.event_history[-1].state=="recovering","event recovery recorded")
			var data:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,scenes)))
			var restored=Sim.new()
			restored.setup(42,false)
			check(Snapshot.restore(restored,data),"regional restore "+biome.id)
			check(restored.ecology.habitat.clock==h.clock and restored.creatures.size()==sim.creatures.size(),"environment and population survive")
			check(restored.ecology.habitat.event_history==h.event_history,"event history survives")
			budget(restored)
			var invalid:Dictionary=data.duplicate(true)
			invalid.regionalEnvironment.biomeId="wrong"
			check(not Snapshot.restore(restored,invalid),"cross-world state rejected")
			var broken:Dictionary=data.duplicate(true)
			broken.regionalEnvironment.waterColumn[0].nutrients+=1.0
			check(not Snapshot.restore(restored,broken),"column sum rejected")
			data.erase("regionalEnvironment")
			check(Snapshot.restore(restored,data),"legacy environment rebase")
	check(ready==15,"fifteen provisional starters")
	print("regional environment regression: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
