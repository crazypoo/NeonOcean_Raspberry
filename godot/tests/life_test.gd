extends SceneTree
const Sim = preload("res://core/ocean_simulation.gd")
const Life = preload("res://core/life_engine.gd")
const Health=preload("res://core/health_history.gd")
const Vitals=preload("res://core/vital_state.gd")
const Snapshot=preload("res://core/world_snapshot.gd")
var failures := 0

func check(ok: bool, label: String) -> void:
	if not ok:
		failures += 1
		push_error(label)

func isolate(sim, sid: String, n: int) -> Array[Dictionary]:
	var selected: Array[Dictionary] = []
	# A lifecycle fixture must register the intended roster directly. Slicing
	# creatures after setup leaves the native identity/vital/material owners
	# holding the removed residents, so the fixture is not a valid world.
	check(sim.creatures.is_empty(),"isolated fixture starts empty "+sid)
	var spec:Dictionary=sim.bundled_region_specs[sid]
	for i in range(n):
		var resident:Dictionary=sim._register_individual(spec,Vector2(500.0+i*12.0,(float(spec.min_y)+float(spec.max_y))*0.5),1.0)
		if not resident.is_empty():
			selected.append(resident)
	check(sim.region_index.sync(sim.creatures) and sim.graph_consistent(),"isolated fixture owner parity "+sid)
	return selected

func ready(sim,c: Dictionary, sex: String) -> void:
	c.sex = sex
	sim.life.update_lineage_field(str(c.uuid),"sex",sex)
	Vitals.set_value(c,Vitals.SATIETY,95.0,sim.vitals_kernel)
	Vitals.set_value(c,Vitals.HEALTH,100.0,sim.vitals_kernel)
	Vitals.set_value(c,Vitals.ENERGY,90.0,sim.vitals_kernel)
	Vitals.set_value(c,Vitals.STRESS,0.0,sim.vitals_kernel)
	c.cooldown_until = 0.0
	c.age_seconds = float(Life.profile(c)[1])*1.2
	c.action = "cruise"

func steps(sim, n: int) -> void:
	for i in range(n):
		sim.life.step(sim)

func sexual_case(sid: String, kind: String) -> void:
	var sim = Sim.new()
	sim.setup(99,false)
	sim.world_ready=true
	var selected := isolate(sim,sid,2)
	if selected.size()!=2:
		check(false,"test pair exists "+sid)
		return
	var a: Dictionary = selected[0]
	var b: Dictionary = selected[1]
	ready(sim,a,"female")
	ready(sim,b,"male")
	a.pos = Vector2(600,float(a.spec.min_y))
	b.pos = a.pos + Vector2(12,0)
	var ua: String = a.uuid
	var ub: String = b.uuid
	sim.life.mutation_rate = 1.0
	steps(sim,1)
	check(sim.life.pairs.size()==1 and a.partner_uuid==ub,"courtship "+sid)
	steps(sim,5)
	check(sim.life.broods.size()==1 and sim.life.pairs.is_empty(),"brood created "+sid)
	if sim.life.broods.is_empty():
		return
	var brood: Dictionary = sim.life.broods[0]
	check(brood.kind==kind,"reproduction profile "+sid)
	check(brood.carrier==(ub if kind=="male_brood" else ua),"carrier "+sid)
	if kind=="male_brood":
		check(b.brooding and not a.brooding,"male carries offspring")
	var reserved: int = sim.life.reserved_count()
	check(reserved==int(brood.count),"reserved capacity "+sid)
	var expected: int = int(brood.count)
	check(float(brood.get("remaining_biological",0.0))>float(Life.profile(a)[3]),"real incubation duration "+sid)
	# Unit-test the terminal transition without simulating months of metabolism.
	sim.life.update_brood_field(0,"remaining_biological",1.0)
	steps(sim,1)
	check(sim.life.births==expected and sim.creatures.size()==2+expected,"birth count "+sid)
	check(sim.life.broods.is_empty() and not a.brooding and not b.brooding,"brood completed "+sid)
	if sim.creatures.size()>2:
		var child: Dictionary = sim.creatures[2]
		check(child.parents.has(ua) and child.parents.has(ub) and child.generation==1,"ancestry "+sid)
		check(child.stage=="juvenile" and Life.size_factor(child)<0.6,"juvenile size "+sid)
		check(child.uuid!=ua and child.uuid!=ub and sim.life.lineage[ua].children.has(child.uuid),"unique child lineage "+sid)
		check(child.genome.mutated and absf(float(child.genome.hue))>=0.12,"forced mutation "+sid)
		check(not sim.life.unrelated(a,child),"parent-child prevented")
		child.age_seconds = float(Life.profile(child)[1])-1.0
		steps(sim,1)
		check(child.stage=="adult","growth transition "+sid)
	check(sim.life.mutations==expected,"mutation count "+sid)

func close_kin_case() -> void:
	var life=Life.new()
	life.lineage={"p1":{"parents":["g1","g2"]},"p2":{"parents":["g1","g2"]},"other":{"parents":["g3","g4"]}}
	var a:Dictionary={"uuid":"a","parents":["p1"]}
	var cousin:Dictionary={"uuid":"b","parents":["p2"]}
	var unrelated_individual:Dictionary={"uuid":"c","parents":["other"]}
	check(not life.unrelated(a,cousin),"known first cousins blocked")
	check(not life.unrelated(a,{"uuid":"g1","parents":[]}),"grandparent blocked")
	check(not life.unrelated(a,{"uuid":"p2","parents":["g1","g2"]}),"aunt or uncle blocked")
	check(not life.unrelated(a,a),"self pairing blocked")
	check(life.unrelated(a,unrelated_individual),"separate known ancestry allowed")

func protogyny_case() -> void:
	var sim=Sim.new()
	sim.setup(33,false)
	var spec:Dictionary=sim.bundled_region_specs["california_sheephead"]
	var a:Dictionary=sim._spawn_individual(spec,Vector2(600,320),1.0)
	var b:Dictionary=sim._spawn_individual(spec,Vector2(610,320),1.0)
	ready(sim,a,"female")
	ready(sim,b,"female")
	sim.life.update_lineage_field(str(a.uuid),"sex","female")
	sim.life.update_lineage_field(str(b.uuid),"sex","female")
	sim.life.breeding_enabled=false
	sim.life.step(sim)
	check(a.sex!=b.sex,"known protogyny restores adult sex balance")
	var male:Dictionary=a if a.sex=="male" else b
	check(sim.life.lineage[male.uuid].sex=="male" and male.cooldown_until>sim.life.clock,"sex change lineage and recovery")
	sim.life.step(sim)
	check(a.sex!=b.sex,"no reverse or duplicate transition")

func science_reproduction_case() -> void:
	var sim=Sim.new()
	sim.setup(42,false)
	for sid in ["whale_shark","tiger_shark","reef_manta_ray","oceanic_manta"]:
		var c:Dictionary={"spec":sim.bundled_region_specs[sid]}
		check(Life.reproductive_strategy(c).begins_with("aplacental") and Life.reproductive_policy(c)[0]=="live","aplacental carrier contract "+sid)
	var penguin:Dictionary={"spec":sim.bundled_region_specs["emperor_penguin"]}
	check(Life.reproduction_evidence(penguin)=="source_context","documented reproduction context")
	check(Life.reproduction_evidence({"spec":{"id":"unreviewed_custom"}})=="game_approximation","unknown evidence remains approximate")
	var eco=sim.ecology
	check(eco.habitat.configure("southern_ice"),"season habitat")
	eco.habitat.clock=eco.habitat.YEAR*0.5
	check(not Life.seasonal_conception(penguin,eco,"natural"),"no off-season emperor conception")
	eco.habitat.clock=eco.habitat.YEAR*0.125
	check(Life.seasonal_conception(penguin,eco,"natural"),"austral autumn window")
	check(Life.seasonal_conception(penguin,eco,"pet"),"pet calendar optional")
	check(Life.is_protogynous({"spec":{"id":"humphead_wrasse"}}),"verified wrasse protogyny")
	check(Life.is_protogynous({"spec":{"id":"stoplight_parrotfish"}}),"explicit parrotfish protogyny")
	check(Life.reproduction_evidence({"spec":{"id":"greenland_shark"}})=="source_context","uncertainty source is not a breeding permission")
	check(eco.habitat.configure("atlantic_shelf"),"shelf spawning fixture")
	var cod:Dictionary={"spec":{"id":"atlantic_cod"}}
	var haddock:Dictionary={"spec":{"id":"haddock"}}
	eco.habitat.clock=eco.habitat.YEAR*0.8
	check(Life.seasonal_conception(cod,eco,"natural") and Life.seasonal_conception(haddock,eco,"natural"),"winter shelf reproduction")
	eco.habitat.clock=eco.habitat.YEAR*0.4
	check(not Life.seasonal_conception(cod,eco,"natural") and not Life.seasonal_conception(haddock,eco,"natural"),"summer shelf breeding suspended")
	var life=Life.new()
	life.mutation_rate=1.0
	var extreme:Dictionary={"hue":9.0,"size":-9.0,"speed":9.0,"boldness":9.0}
	for i in range(50):
		var genes:Dictionary=life.inherit(extreme,extreme)
		for key in Life.TRAIT_BOUNDS:
			var bounds:Array=Life.TRAIT_BOUNDS[key]
			check(float(genes[key])>=float(bounds[0]) and float(genes[key])<=float(bounds[1]),"bounded inherited trait "+key)

func shared_rendezvous_case() -> void:
	var sim=Sim.new()
	sim.setup(28,false)
	sim.world_ready=true
	sim.life.set_mode("natural")
	sim.ecology.environment_enabled=true
	sim.ecology.temperature=18.0
	sim.ecology.oxygen=95.0
	sim.ecology.quality=95.0
	var group:=isolate(sim,"orca",3)
	if group.size()!=3:
		check(false,"shared courtship fixture")
		return
	var first:Dictionary=group[0]
	var intended:Dictionary=group[1]
	var male:Dictionary=group[2]
	ready(sim,first,"female")
	ready(sim,intended,"female")
	ready(sim,male,"male")
	var rendezvous=preload("res://core/shared_rendezvous.gd")
	var hint:Dictionary={"version":1,"kind":"breeding","target":intended.uuid,"request":"a".repeat(64),"until":sim.life.clock+30.0}
	male["sharedRendezvous"]=hint.duplicate(true)
	var live:Dictionary={str(first.uuid):first,str(intended.uuid):intended,str(male.uuid):male}
	check(rendezvous.target(male,"breeding",sim.life.clock,live,true)==intended.uuid,"valid local handoff hint")
	intended.protected=true
	check(rendezvous.target(male,"breeding",sim.life.clock,live,true).is_empty(),"protected mate clears hint")
	intended.protected=false
	male["sharedRendezvous"]=hint.duplicate(true)
	male.sharedRendezvous.request="z".repeat(64)
	check(rendezvous.target(male,"breeding",sim.life.clock,live,true).is_empty(),"invalid handoff digest clears hint")
	male["sharedRendezvous"]=hint.duplicate(true)
	steps(sim,1)
	check(sim.life.pairs.size()==1 and male.partner_uuid==intended.uuid and first.partner_uuid=="","eligible immigrant pairing priority")
	check(not male.has("sharedRendezvous"),"completed local courtship consumes hint")
	if sim.life.pairs.size()!=1:
		return
	var origin:Dictionary={"request":"a".repeat(64),"mother":intended.uuid,"father":male.uuid}
	check(sim.life.pairs[0].get("sharedBreedingOrigin")==origin,"native courtship reservation retains exact origin")
	intended.pos=Vector2(600,clampf(360.0,float(intended.spec.min_y),float(intended.spec.max_y)))
	male.pos=intended.pos+Vector2(12,0)
	steps(sim,5)
	check(sim.life.broods.size()==1,"migrated pair enters actual local conception")
	if sim.life.broods.is_empty():
		return
	var brood:Dictionary=sim.life.broods[0]
	check(brood.get("sharedBreedingOrigin")==origin,"pair-to-brood keeps exact origin")
	var details:Dictionary=rendezvous.birth_details(brood,brood.parents)
	check(details.get("sharedRequest")==origin.request and details.get("sharedActor")==male.uuid and details.get("sharedTarget")==intended.uuid,"newborn event references original migrated pair")
	check(not rendezvous.valid_origin(origin,male.uuid,intended.uuid),"swapped parents cannot inherit origin")
	check(not rendezvous.birth_details(brood,[male.uuid,intended.uuid]).has("sharedRequest"),"invalid parents do not get shared birth attribution")


func _initialize() -> void:
	shared_rendezvous_case()
	science_reproduction_case()
	close_kin_case()
	protogyny_case()
	var sim = Sim.new()
	check(sim.setup(27),"setup")
	var ids: Dictionary = {}
	for c in sim.creatures:
		ids[c.uuid] = true
		check(str(c.uuid).length()==36 and str(c.uuid)[14]=="4","UUID v4")
		check(Life.PROFILES.has(c.spec.shape),"profile "+str(c.spec.id))
	check(ids.size()==80 and sim.life.lineage.size()==80,"unique initial identity")
	sexual_case("neon_fish","egg")
	sexual_case("dolphin","live")
	sexual_case("seahorse","male_brood")
	var clone_sim = Sim.new()
	clone_sim.setup(1,false)
	clone_sim.world_ready=true
	var plant: Dictionary = isolate(clone_sim,"seaweed",1)[0]
	ready(clone_sim,plant,"asexual")
	steps(clone_sim,1)
	check(clone_sim.life.broods.size()==1,"asexual budding")
	check(float(clone_sim.life.broods[0].get("remaining_biological",0.0))>0.0,"biological budding")
	clone_sim.life.update_brood_field(0,"remaining_biological",1.0)
	steps(clone_sim,1)
	check(clone_sim.life.births>=1,"bud birth")
	if clone_sim.creatures.size()>1:
		check(clone_sim.creatures[1].parents==[plant.uuid],"single parent")
	var clown_sim = Sim.new()
	clown_sim.setup(2,false)
	clown_sim.world_ready=true
	var clowns := isolate(clown_sim,"clownfish",3)
	steps(clown_sim,1)
	var females := 0
	for c in clowns:
		if c.sex=="female":
			females += 1
	check(females==1,"clownfish hierarchy")
	# Pet protects against death; natural honors individual protection; view freezes life.
	var mode_sim = Sim.new()
	mode_sim.setup(3,false)
	mode_sim.world_ready=true
	var pair := isolate(mode_sim,"neon_fish",2)
	var old: Dictionary = pair[0]
	var protected: Dictionary = pair[1]
	old.age_seconds = float(Life.profile(old)[2])*1.2
	protected.age_seconds = old.age_seconds
	protected.protected = true
	steps(mode_sim,1)
	check(mode_sim.creatures.size()==2,"pet prevents permanent death")
	mode_sim.life.set_mode("view")
	var age: float = old.age_seconds
	mode_sim.life.tick(mode_sim,100.0)
	check(old.age_seconds==age,"view freezes clock")
	mode_sim.life.set_mode("natural")
	steps(mode_sim,1)
	check(mode_sim.creatures.size()==1 and mode_sim.creatures[0].uuid==protected.uuid,"protected individual survives natural")
	check(mode_sim.life.lineage[old.uuid].death_at!=null,"death retained in lineage")
	# Population cap includes reservations for offspring; OTA cannot steal reserved slots.
	var cap = Sim.new()
	cap.setup(4)
	var first: Dictionary = cap.creatures[0]
	var second: Dictionary = cap.creatures[1]
	ready(cap,first,"female")
	ready(cap,second,"male")
	first.pos=Vector2(600,300)
	second.pos=Vector2(610,300)
	for c in cap.creatures:
		if c.uuid!=first.uuid and c.uuid!=second.uuid:
			c.cooldown_until=10000.0
	steps(cap,1)
	var reserved: int = cap.life.reserved_count()
	check(reserved>0,"reservation created")
	var spec: Dictionary = first.spec.duplicate(true)
	spec.id="test_extra"
	spec.count=100
	var before_install:int=cap.creatures.size()
	cap.apply_installed_species({"test_extra":spec})
	check(cap.creatures.size()==before_install,"resource install never populates world")
	cap._spawn_species(spec)
	check(cap.creatures.size()+reserved==100,"explicit spawning respects reservation cap")
	# Genetics off and clock multiplier are independent of physical motion.
	var test_gen = Life.new()
	test_gen.reset(5)
	test_gen.genetics_enabled=false
	test_gen.mutation_rate=1.0
	var genes: Dictionary = test_gen.inherit(first.genome,second.genome)
	check(not genes.mutated and genes.hue==0.0 and genes.size==1.0,"genetics off")
	mode_sim.life.set_mode("pet")
	mode_sim.life.time_scale=10
	var time_before: float = mode_sim.life.clock
	var age_before: float=protected.age_seconds
	mode_sim.life.tick(mode_sim,1.0)
	check(mode_sim.life.clock==time_before+1.0 and protected.age_seconds==age_before+10.0,"age multiplier does not accelerate metabolism clock")
	age_before=protected.age_seconds
	mode_sim.life.tick(mode_sim,0.5)
	mode_sim.life.time_scale=2
	mode_sim.life.tick(mode_sim,0.5)
	check(protected.age_seconds==age_before+6.0,"fractional interval preserves previous multiplier")
	mode_sim.life.time_scale=0
	check(mode_sim.life.time_scale==2,"invalid multiplier rejected")
	mode_sim.life.time_scale=366
	check(mode_sim.life.time_scale==2,"excessive multiplier rejected")
	var whale_sim=Sim.new()
	whale_sim.setup(19,false)
	whale_sim.world_ready=true
	var orcas:=isolate(whale_sim,"orca",2)
	check(orcas.size()==2,"real orca pair")
	if orcas.size()==2:
		var female: Dictionary=orcas[0]
		var male: Dictionary=orcas[1]
		ready(whale_sim,female,"female")
		ready(whale_sim,male,"male")
		check(Life.profile(female)[2]==50.0*Life.YEAR_SECONDS and Life.profile(male)[2]==30.0*Life.YEAR_SECONDS,"sex-specific reference lifespan")
		Vitals.set_value(male,Vitals.HEALTH,20.0,whale_sim.vitals_kernel)
		var reserved_before:int=whale_sim.life.reserved_count()
		whale_sim.life.start_brood(whale_sim,female,male,1)
		check(whale_sim.life.broods.is_empty() and whale_sim.life.reserved_count()==reserved_before,"unhealthy second parent cannot conceive or reserve")
		Vitals.set_value(male,Vitals.HEALTH,100.0,whale_sim.vitals_kernel)
		whale_sim.life.start_brood(whale_sim,female,male,1)
		check(whale_sim.life.broods.size()==1 and whale_sim.life.broods[0].remaining_biological>Life.YEAR_SECONDS,"biological gestation")
		if not whale_sim.life.broods.is_empty():
			whale_sim.life.update_brood_field(0,"remaining_biological",100.0)
			whale_sim.life.time_scale=365
			whale_sim.life.tick(whale_sim,0.5)
			whale_sim.life.time_scale=1
			whale_sim.life.tick(whale_sim,0.5)
			check(is_equal_approx(float(whale_sim.life.broods[0].remaining_biological),84.5),"fractional gestation capped at 30x independently")
			whale_sim.life.update_brood_field(0,"remaining_biological",3.0)
			whale_sim.life.time_scale=2
			whale_sim.life.tick(whale_sim,1.0)
			check(whale_sim.life.births==0 and whale_sim.life.broods[0].remaining_biological==1.0,"gestation uses age rate")
			whale_sim.life.tick(whale_sim,1.0)
			check(whale_sim.life.births==1 and not whale_sim.life.eligible(female),"birth and biological calving interval")
	var companion_sim=Sim.new()
	companion_sim.setup(91,false)
	companion_sim.world_ready=true
	var animals:=isolate(companion_sim,"blue_whale",1)
	check(animals.size()==1,"blue whale companion")
	if not animals.is_empty():
		var whale:Dictionary=animals[0]
		companion_sim.life.breeding_enabled=false
		for rate in [1,30,365]:
			companion_sim.life.time_scale=rate
			var before:float=whale.age_seconds
			var clock:float=companion_sim.life.clock
			companion_sim.life.tick(companion_sim,60.0)
			check(is_equal_approx(float(whale.age_seconds)-before,float(rate)*60.0),"age rate "+str(rate))
			check(companion_sim.life.clock-clock==60.0,"unscaled health clock")
		var before:float=whale.age_seconds
		check(Snapshot.compensate(companion_sim,-3600.0,true)==0 and whale.age_seconds==before,"clock rollback does not age")
		check(Snapshot.compensate(companion_sim,86400.0,false)==0 and whale.age_seconds==before,"managed offline world stays paused")
		check(companion_sim.creatures.size()==1 and whale.health>0.0,"companion survives age-rate fixture")
		Vitals.set_value(whale,Vitals.HEALTH,90.0,companion_sim.vitals_kernel)
		Health.injury(whale,"heat",12.0,0.0,companion_sim.vitals_kernel)
		Health.injury(whale,"hypoxia",8.0,0.0,companion_sim.vitals_kernel)
		Health.heal(whale,2.0,companion_sim.vitals_kernel)
		check(is_equal_approx(float(whale.health),72.0),"health arithmetic")
		check(Health.valid(whale.health_history) and whale.health_history.damage.heat==12.0,"cause ledger")
		whale.environment_risk=true
		Vitals.set_value(whale,Vitals.SATIETY,95.0,companion_sim.vitals_kernel)
		Vitals.set_value(whale,Vitals.STRESS,0.0,companion_sim.vitals_kernel)
		companion_sim.life.step(companion_sim)
		check(is_equal_approx(float(whale.health),72.0),"active environment risk blocks recovery")
		whale.environment_risk=false
		companion_sim.life.step(companion_sim)
		check(whale.health>72.0,"recovery after risk clears")
		var uid:String=whale.uuid
		var cmd:Dictionary={"op":"population_companion","speciesId":whale.spec.id,"uuid":uid,"name":"Blue","favorite":true,"protected":true,"revision":companion_sim.population_revision,"request":"00000000-0000-4000-8000-000000000011"}
		var reply:Dictionary=companion_sim.population_mutate(cmd)
		check(reply.ok and whale.favorite and whale.protected and whale.companion_name=="Blue","companion owner operation")
		check(companion_sim.population_mutate(cmd)==reply,"idempotent companion request")
		check(companion_sim.life.lineage[uid].favorite,"memorial favorite retained")
		var remove:Dictionary={"op":"population_remove","speciesId":whale.spec.id,"uuid":uid,"revision":companion_sim.population_revision,"request":"00000000-0000-4000-8000-000000000012"}
		check(companion_sim.population_mutate(remove).get("error")=="protected_individual","protected removal denied")
		whale.protected=false
		companion_sim.life.set_mode("natural")
		Health.injury(whale,"air_deprivation",100.0,0.0,companion_sim.vitals_kernel)
		companion_sim.life.step(companion_sim)
		check(companion_sim.life.lineage[uid].get("death_cause","")=="air_deprivation" and not companion_sim.lifecycle_fault,"actual fatal source")
		check(companion_sim.life.lineage[uid].favorite and companion_sim.life.lineage[uid].has("age_at_death"),"memorial preserves identity")
	var source:=Life.REAL_AGE
	check(source.size()==120,"all bundled biological-scale profiles")
	for c in sim.creatures:
		var p:=Life.profile(c)
		check(source.has(c.spec.id) and float(p[2])>float(p[1]) and float(p[2])>86400.0*0.5,"valid biological profile "+str(c.spec.id))
	print("artificial life tests: ", "PASS" if failures==0 else "FAIL")
	quit(0 if failures==0 else 1)
