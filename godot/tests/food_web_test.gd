extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Eco=preload("res://core/ecosystem_engine.gd")
const Web=preload("res://core/food_web.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func create(sim,sid:String,p:Vector2) -> Dictionary:
	var spec:Dictionary=sim.population_definitions()[sid]
	var c:Dictionary=sim._spawn_individual(spec,p,1.0)
	c.satiety=40.0
	c.health=100.0
	c.energy=100.0
	c.stage="adult"
	c.action="cruise"
	return c
func _initialize() -> void:
	var sim=Sim.new()
	sim.setup(41,false)
	sim.world_ready=true
	check(Web.DIET.size()==120 and Web.REGIONS.size()==15,"species and regions")
	check(not Web.allows({"id":"crown_of_thorns"},{"id":"cold_water_coral"}),"no cold-water coral diet for crown-of-thorns")
	check(not Web.allows({"id":"sperm_whale"},{"id":"powder_blue_tang"}),"no shallow reef specialist prey for sperm whale")
	check(Web.allows({"id":"crown_of_thorns"},{"id":"coral"}),"tropical coral diet retained")
	# Explicitly adjudicated polar/reef conflicts stay excluded in every
	# habitat policy; positive controls keep native polar feeding intact.
	for predator in ["greenland_shark","beluga","narwhal","emperor_penguin","adelie_penguin","chinstrap_penguin","gentoo_penguin","leopard_seal","southern_elephant_seal"]:
		for prey in ["seychelles_anemonefish","powder_blue_tang","regal_angelfish","moorish_idol","humphead_wrasse","longnose_butterflyfish","queen_angelfish","stoplight_parrotfish"]:
			check(not Web.allows({"id":predator},{"id":prey}),"polar reef exclusion "+predator+"/"+prey)
	check(Web.allows({"id":"beluga"},{"id":"arctic_cod"}),"beluga Arctic prey retained")
	check(Web.allows({"id":"narwhal"},{"id":"arctic_cod"}),"narwhal Arctic prey retained")
	check(Web.allows({"id":"greenland_shark"},{"id":"atlantic_cod"}),"Greenland shark fish prey retained")
	check(Web.allows({"id":"emperor_penguin"},{"id":"antarctic_krill"}),"penguin Antarctic prey retained")
	var exclusions:Dictionary={"sperm_whale":["seychelles_anemonefish","regal_angelfish","moorish_idol","humphead_wrasse","longnose_butterflyfish","queen_angelfish","stoplight_parrotfish"],"humpback_whale":["seychelles_anemonefish"],"walrus":["queen_conch","giant_clam"],"sea_otter":["queen_conch","giant_clam"],"whale_shark":["arctic_copepod","antarctic_krill","crystal_krill"],"reef_manta_ray":["arctic_copepod","antarctic_krill","crystal_krill"],"oceanic_manta":["arctic_copepod","antarctic_krill","crystal_krill"],"north_atlantic_right_whale":["antarctic_krill","crystal_krill"],"bowhead_whale":["antarctic_krill","crystal_krill"]}
	for predator in exclusions:
		for prey in exclusions[predator]:
			check(not Web.allows({"id":predator},{"id":prey}),"whale and filter exclusion "+predator+"/"+prey)
	check(Web.allows({"id":"humpback_whale"},{"id":"pacific_sardine"}) and Web.region_pair("pacific_kelp",{"id":"humpback_whale"},{"id":"pacific_sardine"}),"North Pacific humpback diet")
	check(Web.allows({"id":"sperm_whale"},{"id":"giant_squid"}),"sperm whale squid retained")
	check(Web.allows({"id":"whale_shark"},{"id":"krill"}),"generic krill retained")
	check(Web.allows({"id":"humphead_wrasse"},{"id":"crown_of_thorns"}) and Web.region_pair("indian_reef",{"id":"humphead_wrasse"},{"id":"crown_of_thorns"}),"reef predator edge and regional membership")
	var leopard:=create(sim,"leopard_seal",Vector2(500,300))
	var penguin:=create(sim,"emperor_penguin",Vector2(510,300))
	var crab_eater:=create(sim,"crabeater_seal",Vector2(530,300))
	var krill:=create(sim,"antarctic_krill",Vector2(540,300))
	var dugong:=create(sim,"dugong",Vector2(600,300))
	var grass:=create(sim,"seagrass",Vector2(610,300))
	var manta:=create(sim,"reef_manta_ray",Vector2(620,300))
	check(Eco.eats(leopard,penguin),"specific seal-penguin edge")
	check(not Eco.eats(crab_eater,penguin) and Eco.eats(crab_eater,krill),"crabeater only krill")
	check(Eco.eats(dugong,grass) and not Eco.eats(dugong,penguin),"dugong grazing")
	check(Eco.filter_feeder(manta.spec) and not Eco.eats(manta,penguin),"manta filter")
	check(Web.interaction("clownfish","sea_anemone")=="mutualism" and Web.interaction("northern_shrimp","neon_fish")=="","explicit interaction")
	sim.bootstrap_config={"config":{"biomeId":"southern_ice"}}
	sim.ecology.sync_region(sim)
	check(sim.ecology.eligible_encounter(leopard,penguin) and not sim.ecology.eligible_encounter(dugong,grass),"regional gate")
	sim.bootstrap_config={}
	sim.ecology.sync_region(sim)
	sim.creatures.assign([leopard,penguin,crab_eater,krill])
	sim.life.set_mode("pet")
	sim.ecology.step(sim)
	check(sim.creatures.size()==4,"pet remains nonlethal")
	check(not sim.ecology.hunt_targets.has(crab_eater.uuid) or sim.ecology.hunt_targets[crab_eater.uuid]==krill.uuid,"only configured prey")
	sim.creatures.assign([dugong,grass])
	sim.life.set_mode("natural")
	grass.health=10.0
	var before:float=sim.ecology.balance.stocks.seaweed
	sim.ecology.step(sim)
	check(sim.creatures.size()==2 and grass.health>0.0,"grazing nonlethal")
	check(sim.ecology.balance.stocks.seaweed<before,"grazing consumes stock")
	check(Web.interaction("atlantic_herring","atlantic_mackerel")=="competition","regional competition")
	check(not Eco.eats(manta,manta),"same individual excluded")
	print("species food web: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
