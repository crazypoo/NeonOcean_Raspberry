extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
const Scenes=preload("res://core/scene_engine.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func make(sim,sid:String) -> Dictionary:
	var spec:Dictionary=sim.population_definitions()[sid]
	return sim._spawn_individual(spec,Vector2(600,620),1.0)
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(55,false)
	sim.world_ready=true
	sim.life.set_mode("natural")
	var eco=sim.ecology
	var bal=eco.balance
	var host:=make(sim,"clownfish")
	var shrimp:=make(sim,"shrimp")
	var coral:=make(sim,"coral")
	var alien:=make(sim,"orca")
	host.parasite_load=0.5
	bal.disease_enabled=false
	eco.parasite_step(sim)
	check(is_equal_approx(host.parasite_load,0.5),"disease switch freezes parasites")
	bal.disease_enabled=true
	eco.parasite_step(sim)
	check(host.parasite_load>0.0 and not alien.has("parasite_load"),"host specificity")
	var old:float=host.parasite_load
	check(eco.clean_parasites(host)>0.0 and host.parasite_load<old,"cleaning")
	eco.symbiosis_enabled=false
	check(eco.clean_parasites(host)==0.0,"cleaning switch")
	eco.symbiosis_enabled=true
	var live:Dictionary={}
	for c in [host,shrimp,coral,alien]:
		live[c.uuid]=c
	eco.territory.sync_sources(live)
	check(eco.territory.sites.any(func(s:Dictionary)->bool:return s.source==coral.uuid),"coral shelter")
	live.erase(coral.uuid)
	eco.territory.sync_sources(live)
	check(not eco.territory.sites.any(func(s:Dictionary)->bool:return s.source==coral.uuid),"dead shelter removed")
	bal.take("zoo",20.0)
	bal.grow("phyto",10.0)
	eco.add_waste(Vector2(600,620),40.0,"carcass")
	for i in range(100):
		eco.add_waste(Vector2(600,620),2.0,"feces")
	eco.update_water(sim)
	var ledger:Dictionary=bal.ledger.totals(bal.stock_total(),eco.waste_total())
	check(absf(ledger.stockResidual)<0.001 and absf(ledger.detritusResidual)<0.001,"two pool conservation")
	check(ledger.detritusOverflow>0.0 and ledger.detritusMineralized>0.0,"overflow recorded")
	var snapshot:Dictionary=JSON.parse_string(JSON.stringify(Snapshot.capture(sim,Scenes.new())))
	var restored=Sim.new()
	restored.setup(55,false)
	check(Snapshot.restore(restored,snapshot),"ledger and parasite round trip")
	if not restored.creatures.is_empty():
		check(is_equal_approx(restored.creatures[0].parasite_load,host.parasite_load),"parasite load persisted")
	var corrupt:Dictionary=snapshot.duplicate(true)
	corrupt.balance.resourceLedger.stockAdded+=100.0
	check(not Snapshot.restore(restored,corrupt),"reject mismatched ledger")
	snapshot.balance.erase("resourceLedger")
	check(Snapshot.restore(restored,snapshot),"legacy rebase")
	sim.bootstrap_config={"config":{"biomeId":"pacific_reef"}}
	eco.sync_region(sim)
	# The generic fixture spawned at y=620, below clownfish's declared
	# max_y=570. Select a viable layer after activating the reef; otherwise
	# even restored food correctly fails the independent habitat guard.
	eco.oxygen=90.0
	eco.quality=90.0
	var placement:Dictionary=sim.habitat_spawn_layer(host.spec,450.0,false,true)
	check(not placement.is_empty(),"resource recovery fixture has viable reef layer")
	if not placement.is_empty():
		host.pos.y=float(placement.y)
	bal.take("zoo",1000.0)
	check(bal.regional_birth_room(sim,host,2)==0,"scarce food blocks conception")
	bal.grow("zoo",100.0)
	eco.oxygen=90.0
	eco.quality=90.0
	check(bal.regional_birth_room(sim,host,2)==2,"resource recovery")
	check(bal.regional_birth_room(sim,alien,2)==0,"out of region no recruitment")
	print("food web continuation: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
