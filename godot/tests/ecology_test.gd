extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Eco = preload("res://core/ecosystem_engine.gd")
const Social = preload("res://core/social_engine.gd")
var failures := 0

func check(ok: bool, label: String) -> void:
	if not ok:
		failures+=1
		push_error(label)

func pick(sim, sid: String, n: int = 1) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	for c in sim.creatures:
		if c.spec.id==sid and result.size()<n:
			result.append(c)
	return result

func place(c: Dictionary, p: Vector2) -> void:
	c.pos=p
	c.vel=Vector2.ZERO
	c.action="cruise"
	c.satiety=50.0
	c.energy=90.0
	c.health=100.0
	c.stress=0.0

func has_event(sim, kind: String) -> bool:
	for event in sim.life.events:
		if event.type==kind:
			return true
	return false

func predator_case(mode: String, protect: bool, enabled: bool) -> void:
	var sim = Sim.new()
	check(sim.setup(11,false),"predation fixture setup")
	sim.world_ready=true
	var shark:Dictionary=sim._register_individual(sim.bundled_region_specs["shark"],Vector2(590,320),1.0)
	var prey:Dictionary=sim._register_individual(sim.bundled_region_specs["neon_fish"],Vector2(600,320),1.0)
	if shark.is_empty() or prey.is_empty():
		check(false,"predation fixture registration")
		return
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"predation fixture native owner parity")
	for c in [shark,prey]:
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.SATIETY,50.0,sim.vitals_kernel)
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.ENERGY,90.0,sim.vitals_kernel)
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.HEALTH,100.0,sim.vitals_kernel)
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
	var dead: bool=mode=="natural" and not protect and enabled
	# The sole remaining prey has a 0.2 scarcity damage modifier. Use a
	# genuinely lethal initial condition for the death settlement fixture,
	# rather than assuming pre-scarcity damage at 10 health.
	Eco.Balance.Vitals.set_value(prey,Eco.Balance.Vitals.HEALTH,1.0 if dead else 10.0,sim.vitals_kernel)
	prey.protected=protect
	sim.life.set_mode(mode)
	sim.ecology.lethal_predation=enabled
	sim.ecology.step(sim)
	check(sim.creatures.size()==(1 if dead else 2),"predation mode "+mode+" protected "+str(protect)+" enabled "+str(enabled))
	if mode=="view":
		check(sim.ecology.captures==0 and prey.health==10.0,"view mode freezes ecosystem")
		return
	check(sim.ecology.captures==1 and (float(shark.get("digest",0.0))>0.0 if dead else shark.satiety==50.0 if mode=="natural" else shark.satiety>50.0),"capture and nutrition")
	check(has_event(sim,"creature.eco.capture"),"capture event")
	if dead:
		check(sim.life.deaths==1 and sim.life.lineage[prey.uuid].get("death_cause","")=="predation" and not sim.lifecycle_fault,"death lineage")
		check(is_equal_approx(sim.ecology.waste_total(),Eco.Balance.biomass(prey)*0.35),"death organic waste once")
		var gate:Dictionary=sim.ecology.balance.six_pool_gate(sim.creatures,sim.ecology.nutrients,sim.ecology.waste_total())
		check(gate.passed and sim.graph_consistent(),"predation six pool and graph "+str(gate.residual))
	else:
		check(prey.health>0.0,"nonlethal floor")
	sim.ecology.step(sim)
	check(sim.ecology.captures==1,"capture cooldown")

func pack_case() -> void:
	var sim = Sim.new()
	sim.setup(22)
	var pack:=pick(sim,"orca",2)
	var prey: Dictionary=pick(sim,"neon_fish")[0]
	sim.creatures.assign([pack[0],pack[1],prey])
	place(pack[0],Vector2(590,300))
	place(pack[1],Vector2(610,310))
	place(prey,Vector2(600,300))
	sim.ecology.step(sim)
	check(sim.ecology.cooperative_captures==1 and sim.ecology.captures==1,"one cooperative capture")
	check(pack[0].satiety>50.0 and pack[1].satiety>50.0,"both pack members fed")
	var edge: Dictionary=sim.ecology.social.relationship(pack[0],pack[1])
	check(float(edge.get("affinity",0.0))>0.0,"cooperation memory")
	check(sim.creatures.size()==3,"pet pack nonlethal")

func territory_case() -> void:
	var sim = Sim.new()
	check(sim.setup(33,false),"territory fixture setup")
	sim.world_ready=true
	var spec:Dictionary=sim.bundled_region_specs["octopus"]
	var a:Dictionary=sim._register_individual(spec,Vector2(350,642),1.0,[],{"hue":0.0,"size":1.0,"speed":1.0,"boldness":0.3,"mutated":false})
	var b:Dictionary=sim._register_individual(spec,Vector2(600,642),-1.0,[],{"hue":0.0,"size":1.0,"speed":1.0,"boldness":1.0,"mutated":false})
	if a.is_empty() or b.is_empty():
		check(false,"territory fixture registration")
		return
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"territory immutable genome registration")
	for c in [a,b]:
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.SATIETY,50.0,sim.vitals_kernel)
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.ENERGY,90.0,sim.vitals_kernel)
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.HEALTH,100.0,sim.vitals_kernel)
		Eco.Balance.Vitals.set_value(c,Eco.Balance.Vitals.STRESS,0.0,sim.vitals_kernel)
	Eco.Balance.Vitals.set_value(a,Eco.Balance.Vitals.HEALTH,35.0,sim.vitals_kernel)
	Eco.Balance.Vitals.set_value(a,Eco.Balance.Vitals.ENERGY,45.0,sim.vitals_kernel)
	var ter=sim.ecology.territory
	while not ter.sites.is_empty():
		ter.remove_site_at(ter.sites.size()-1)
	check(ter.add_site("test_cave","cave",Vector2(350,642),80.0),"add shelter")
	sim.ecology.step(sim)
	check(ter.sites[0].owner==a.uuid,"initial owner")
	place(b,Vector2(360,642))
	sim.ecology.step(sim)
	check(ter.contests.size()==1 and has_event(sim,"creature.territory.warning"),"warning before conflict")
	for i in range(12):
		sim.ecology.step(sim)
	check(ter.clashes==1 and ter.takeovers==1 and ter.sites[0].owner==b.uuid,"stronger challenger takeover")
	check(ter.retreats.has(a.uuid) and ter.goal(a).action=="retreat","loser retreat goal")
	check(a.health>0.0 and has_event(sim,"creature.territory.clash"),"nonlethal clash event")
	var edge: Dictionary=sim.ecology.social.relationship(a,b)
	check(edge.get("dominant","")==b.uuid and float(edge.get("rivalry",0.0))>0.0,"dominance memory")
	sim.creatures.assign([a])
	sim.ecology.step(sim)
	check(ter.sites[0].owner!=b.uuid,"dead or removed owner released")

func guard_and_release_case() -> void:
	var sim=Sim.new()
	sim.setup(77)
	var parent: Dictionary=pick(sim,"clownfish")[0]
	var shark: Dictionary=pick(sim,"shark")[0]
	sim.creatures.assign([parent,shark])
	place(parent,Vector2(680,440))
	place(shark,Vector2(500,440))
	var child: Dictionary=sim.spawn_child(parent.spec,Vector2(610,440),[parent.uuid],parent.genome,1)
	place(child,Vector2(610,440))
	parent.satiety=95.0
	sim.ecology.step(sim)
	check(sim.ecology.guard_targets.get(parent.uuid,"")==child.uuid,"juvenile threat creates guard goal")
	check(sim.ecology.steering(parent,{child.uuid:child}).get("action","")=="guard","parent guard steering")
	check(sim.ecology.social.relationship(parent,child).get("family","")=="parent_child","parent child relation")
	var release=Sim.new()
	release.setup(78)
	var crab: Dictionary=pick(release,"crab")[0]
	release.creatures.assign([crab])
	place(crab,Vector2(350,650))
	release.ecology.step(release)
	var ter=release.ecology.territory
	check(ter.sites[0].owner==crab.uuid,"owner established")
	crab.pos=Vector2(900,650)
	for i in range(132):
		release.ecology.step(release)
	check(ter.sites[0].owner=="" and has_event(release,"creature.territory.release"),"abandoned territory released")

func single_capture_case() -> void:
	var sim=Sim.new()
	sim.setup(79)
	var shark: Dictionary=pick(sim,"shark")[0]
	var seal: Dictionary=pick(sim,"seal")[0]
	var fish: Dictionary=pick(sim,"neon_fish")[0]
	sim.creatures.assign([shark,seal,fish])
	place(shark,Vector2(590,320))
	place(seal,Vector2(615,320))
	place(fish,Vector2(600,320))
	sim.ecology.step(sim)
	check(sim.ecology.captures==1,"shared prey captured once by independent predators")

func mutualism_case() -> void:
	var sim=Sim.new()
	sim.setup(44)
	var fish: Dictionary=pick(sim,"clownfish")[0]
	var host: Dictionary=pick(sim,"sea_anemone")[0]
	sim.creatures.assign([fish,host])
	place(fish,Vector2(600,570))
	place(host,Vector2(600,645))
	fish.stress=20.0
	sim.ecology.predation_enabled=false
	for i in range(12):
		sim.ecology.step(sim)
	check(sim.ecology.symbioses>=1 and fish.stress<20.0,"clownfish/anemone mutualism")
	check(sim.ecology.social.relationship(fish,host).get("kind","")=="symbiosis","mutualism memory")
	check(sim.ecology.territory.sites.any(func(s: Dictionary) -> bool: return s.source==host.uuid),"anemone shelter source")
	var ter=sim.ecology.territory
	var adult_radius:float=ter.provider_radius(host,"anemone")
	host.stage="juvenile"
	host.health=50.0
	ter.sync_sources({host.uuid:host})
	var juvenile_radius:float=ter.provider_radius(host,"anemone")
	check(juvenile_radius<adult_radius and juvenile_radius>=20.0,"provider health and maturity constrain shelter")
	for site in ter.sites:
		if site.source==host.uuid:
			check(is_equal_approx(float(site.radius),juvenile_radius),"shelter updates in place")
	host.health=0.0
	ter.sync_sources({host.uuid:host})
	check(not ter.sites.any(func(s:Dictionary)->bool: return s.source==host.uuid),"dead provider cannot retain shelter")

func water_case() -> void:
	var sim=Sim.new()
	sim.setup(55)
	sim.creatures.clear()
	sim.foods.append({"pos":Vector2(400,690),"kind":"flake","age":35.0,"speed":0.0,"used":false})
	sim.tick()
	check(sim.foods.is_empty() and sim.ecology.waste_total()==1.0,"expired pellet becomes waste once")
	sim.tick()
	check(sim.ecology.waste_total()==1.0,"no duplicate expired waste")
	var before: float=sim.ecology.nutrients
	sim.ecology.update_water(sim)
	check(sim.ecology.nutrients>before and sim.ecology.waste_total()<1.0,"decomposition nutrient cycle")
	var shrimp: Dictionary={"spec":{}}
	sim.setup(56)
	shrimp=pick(sim,"shrimp")[0]
	sim.creatures.assign([shrimp])
	place(shrimp,Vector2(400,650))
	sim.ecology.predation_enabled=false
	sim.ecology.add_waste(shrimp.pos,2.0)
	sim.ecology.step(sim)
	check(sim.ecology.scavenged>0.0 and shrimp.satiety>50.0,"scavenger consumes waste")
	sim.ecology.oxygen=0.0
	sim.ecology.quality=0.0
	sim.ecology.aeration=0.0
	var health: float=shrimp.health
	sim.ecology.update_water(sim)
	check(shrimp.health<health and shrimp.stress>0.0,"poor water affects health")
	for i in range(300):
		sim.ecology.add_waste(Vector2(400,650),10.0)
	check(sim.ecology.detritus.size()<=Eco.MAX_DETRITUS,"bounded detritus")
	for i in range(20):
		sim.ecology.update_water(sim)
	check(sim.ecology.oxygen>=0.0 and sim.ecology.oxygen<=100.0 and sim.ecology.quality>=0.0 and sim.ecology.quality<=100.0 and sim.ecology.nutrients>=0.0 and sim.ecology.nutrients<=100.0,"bounded water indices")

func school_defense_case() -> void:
	var sim=Sim.new()
	sim.setup(42)
	var shark:Dictionary=pick(sim,"shark")[0]
	var school:Array=pick(sim,"neon_fish",4)
	check(school.size()==4,"school fixture")
	if school.size()!=4:
		return
	var prey:Dictionary=school[0]
	var live:Dictionary={shark.uuid:shark,prey.uuid:prey}
	check(Eco.school_defense_factor(shark,prey,live)==1.0,"isolated prey no school benefit")
	for c in school:
		c.pos=Vector2(600,320)
		live[c.uuid]=c
	var factor:float=Eco.school_defense_factor(shark,prey,live)
	check(factor<1.0 and factor>=0.65,"bounded nearby school defense")
	for c in school:
		if c.uuid!=prey.uuid:
			c.pos=Vector2(1100,320)
	check(Eco.school_defense_factor(shark,prey,live)==1.0,"distant school no benefit")

func _initialize() -> void:
	school_defense_case()
	var sim=Sim.new()
	sim.setup()
	for c in sim.creatures:
		check(Eco.DIET.has(c.spec.shape),"diet profile "+str(c.spec.id))
	predator_case("pet",false,true)
	predator_case("natural",false,true)
	predator_case("natural",true,true)
	predator_case("natural",false,false)
	predator_case("view",false,true)
	pack_case()
	territory_case()
	guard_and_release_case()
	single_capture_case()
	mutualism_case()
	water_case()
	print("ecosystem and territory tests: ","PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
