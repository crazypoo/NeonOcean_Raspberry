extends SceneTree
const Sim=preload("res://core/ocean_simulation.gd")
const Life=preload("res://core/life_engine.gd")
const Habitat=preload("res://core/regional_environment.gd")
var failures:=0
func check(ok:bool,label:String) -> void:
	if not ok:
		failures+=1
		push_error(label)
func social_organization_case() -> void:
	var sim=Sim.new()
	sim.setup(71,false)
	sim.world_ready=true
	sim.life.set_mode("pet")
	var spec:Dictionary=sim.population_definitions()["neon_fish"].duplicate(true)
	spec.id="authored_group"
	spec.count=0
	spec.school=true
	spec.lifecycle={"maturityDays":30,"lifespanDays":365,"gestationDays":3,"interBirthDays":30}
	spec.reproduction={"kind":"egg","habitat":"water","offspring":[1,2],"parentalCare":0.8,"singleEpisode":false,"protandry":false}
	spec.social={"mutualists":[],"cooperativeHunt":false,"organization":{"groupStyle":"leader","groupRadius":180,"careMode":"both","careRadius":150,"careStressRelief":0.3}}
	sim.apply_installed_species({spec.id:spec})
	var a:Dictionary=sim._register_individual(spec,Vector2(600,300),1.0)
	var b:Dictionary=sim._register_individual(spec,Vector2(690,300),1.0)
	a.energy=100.0
	b.energy=55.0
	var eco=sim.ecology
	var live:Dictionary={a.uuid:a,b.uuid:b}
	eco.social.plan_groups(live,eco)
	check(eco.social.group_targets.get(b.uuid)==a.uuid,"authored leader selected")
	check(eco.social.group_goal(b,live).get("action")=="follow","actual leader follow goal")
	a.action="escape"
	check(eco.social.group_goal(b,live).is_empty(),"avoid unsafe leader")
	a.action="cruise"
	a.spec.social.organization.groupStyle="family"
	eco.social.plan_groups(live,eco)
	check(eco.social.group_targets.is_empty(),"unrelated family groups excluded")
	var young:Dictionary=sim._register_individual(spec,Vector2(680,300),1.0,[a.uuid],a.genome,1)
	live[young.uuid]=young
	eco.social.plan_groups(live,eco)
	check(eco.social.group_targets.get(young.uuid)==a.uuid,"child follows family leader")
	check(eco.Social.care_allowed(a,young,"follow") and eco.Social.care_allowed(a,young,"guard"),"authored care both")
	a.spec.social.organization.careMode="follow"
	check(eco.Social.care_allowed(a,young,"follow") and not eco.Social.care_allowed(a,young,"guard"),"follow-only excludes guard")
	a.spec.social.organization.careMode="guard"
	check(not eco.Social.care_allowed(a,young,"follow") and eco.Social.care_allowed(a,young,"guard"),"guard-only excludes follow")
	a.spec.social.organization.careMode="none"
	check(not eco.Social.care_allowed(a,young,"follow") and not eco.Social.care_allowed(a,young,"guard"),"care disabled")
	a.spec.social.organization.careMode="both"
	eco.social.reset()
	check(eco.social.group_targets.is_empty(),"transient group reset")
	eco.social.plan_groups(live,eco)
	check(eco.social.group_targets.get(young.uuid)==a.uuid,"group reconstructed from signed resident policy")

func respiration_case() -> void:
	var sim=Sim.new()
	sim.setup(73,false)
	sim.world_ready=true
	sim.life.set_mode("pet")
	var spec:Dictionary=sim.population_definitions()["dolphin"].duplicate(true)
	spec.id="authored_air"
	spec.count=0
	spec.physiology={"diveSeconds":90,"recoverySeconds":6,"activityMultiplier":1.5,"juvenileCapacity":0.7,"elderCapacity":0.8}
	sim.apply_installed_species({spec.id:spec})
	var c:Dictionary=sim._register_individual(spec,Vector2(600,300),1.0)
	var h=sim.ecology.habitat
	c.stage="adult"
	c.health=100.0
	c.action="pursuit"
	check(h.air_enabled(spec),"authored breathing in legacy world")
	check(is_equal_approx(h.air_capacity(c),90.0),"adult reserve")
	h.air_step(c,c.pos,10.0,true)
	check(is_equal_approx(float(c.air_seconds),15.0),"exertion depletes reserve")
	c.stage="juvenile"
	check(is_equal_approx(h.air_capacity(c),63.0),"juvenile capacity")
	c.stage="elder"
	check(is_equal_approx(h.air_capacity(c),72.0),"elder capacity")
	c.health=50.0
	check(is_equal_approx(h.air_capacity(c),54.0),"health affects reserve")
	c.action="surface"
	c.pos=Vector2(600,h.SURFACE_Y)
	h.air_step(c,c.pos,2.0,true)
	check(is_equal_approx(float(c.air_seconds),10.0) and is_equal_approx(float(c.air_recovery),4.0),"partial recovery is not instant")
	h.air_step(c,c.pos,4.0,true)
	check(is_zero_approx(float(c.air_seconds)) and is_zero_approx(float(c.air_recovery)),"complete surface recovery")
	c.stage="adult"
	c.health=100.0
	c.pos=Vector2(600,300)
	c.air_seconds=89.0
	c.action="cruise"
	check(h.needs_air(c),"predictive ascent")
	h.air_step(c,c.pos,1.0,true,false)
	check(bool(c.air_risk) and float(c.health)<100.0,"depletion injures in natural mode")
	var fish:Dictionary=sim.population_definitions()["neon_fish"].duplicate(true)
	fish.id="authored_water"
	fish.physiology={"oxygenDemandFactor":1.3,"minimumOxygen":55}
	check(not h.air_enabled(fish),"water respiration never forces ascent")
	check(is_equal_approx(h.water_oxygen_min(fish),55.0),"signed oxygen tolerance")
	check(h.local_assessment(fish,[20.0,30.0],300.0,25.0,35.0,50.0,1.0).risks.has("low_oxygen"),"water oxygen threshold used")
func nursery_scene_case() -> void:
	var h=Habitat.new()
	check(h.configure("indian_deep"),"deep nursery fixture")
	var fish={"id":"authored_deep_fish","shape":"fish","min_y":35.0,"max_y":690.0,"habitat":{"biomes":["indian_deep"],"temperatureC":[2,10],"salinityPSU":[30,40],"depthMeters":[200,11000]},"reproduction":{"kind":"egg","habitat":"deep","offspring":[1,2],"parentalCare":0.7,"singleEpisode":false,"protandry":false,"seasonMask":5,"eggIncubation":"father"}}
	check(h.nursery_for(fish,"deep"),"signed mobile egg layer can use deep nursery")
	var site:Vector2=h.nursery_target("deep",fish)
	check(h.depth(site.y)>=200.0 and h.at_nursery({"spec":fish,"pos":site},"deep"),"actual deep site and arrival agree")
	check(not h.at_nursery({"spec":fish,"pos":site+Vector2(100,0)},"deep"),"no remote laying")
	var fresh:Dictionary=fish.duplicate(true)
	fresh.reproduction.habitat="freshwater"
	fresh.habitat.salinityPSU=[0.0,0.5]
	check(not h.nursery_for(fresh,"freshwater"),"ocean does not fabricate freshwater nursery")
	check(h.configure("pacific_reef"),"shore fixture")
	var turtle={"id":"authored_turtle","shape":"turtle","reproduction":{"kind":"egg","habitat":"shore"}}
	check(h.nursery_for(turtle,"shore"),"authored platform egg layer")
	check(not h.nursery_for(fish,"deep"),"mismatched region cannot use deep nursery")
	var policy={"lightFactor":1.1,"currentFactor":0.8,"reefGrowthFactor":1.5,"sedimentTrapFactor":1.2,"vegetationGrowthFactor":1.1,"erosionFactor":0.7,"primaryProductionFactor":1.2,"recyclingFactor":0.9,"foodWebFactor":1.1}
	h.set_scene_ecology(policy)
	check(is_equal_approx(h.scene_factor("reefGrowthFactor"),1.5) and is_equal_approx(h.scene_factor("foodWebFactor"),1.1),"scene factors applied")
	var before:Dictionary=h.bed.state()
	h.set_scene_ecology({})
	check(is_equal_approx(h.scene_factor("foodWebFactor"),1.0),"V1 scene resets modifiers")
	check(h.bed.state()==before,"scene change retains mineral pools")
	var bad:Dictionary=policy.duplicate(true)
	bad.foodWebFactor=2
	h.set_scene_ecology(bad)
	check(h.scene_ecology.is_empty(),"reject unbounded scene policy")
func _initialize() -> void:
	nursery_scene_case()
	respiration_case()
	social_organization_case()
	var sim=Sim.new()
	sim.setup(42,false)
	sim.world_ready=true
	var spec:Dictionary=sim.population_definitions()["neon_fish"].duplicate(true)
	spec.id="authored_v2"
	spec.count=0
	spec.lifecycle={"maturityDays":30,"lifespanDays":365,"gestationDays":3,"interBirthDays":30}
	spec.reproduction={"kind":"egg","habitat":"water","offspring":[1,3],"parentalCare":0.4,"singleEpisode":false,"protandry":false}
	spec.behavior={"aggression":0.2,"territoriality":0.8}
	sim.apply_installed_species({spec.id:spec})
	var a:Dictionary=sim._spawn_individual(spec,Vector2(600,300),1.0)
	var b:Dictionary=sim._spawn_individual(spec,Vector2(610,300),-1.0)
	check(not a.is_empty() and not b.is_empty(),"authored founders")
	if a.is_empty() or b.is_empty():
		quit(1)
		return
	var p:=Life.profile(a)
	check(is_equal_approx(float(p[1]),30.0*86400.0) and is_equal_approx(float(p[2]),365.0*86400.0),"authored biological age")
	check(p[0]=="egg" and p[5]==1 and p[6]==3,"authored offspring")
	check(is_equal_approx(float(a.personality.aggression),0.2) and is_equal_approx(float(a.personality.territoriality),0.8),"authored temperament")
	check(is_equal_approx(float(a.personality.parental_care),0.4),"authored parental care")
	check(a.sex!=b.sex,"balanced authored founders")
	var older:Dictionary=spec.duplicate(true)
	older.lifecycle.lifespanDays=730
	sim.apply_installed_species({spec.id:older})
	check(is_equal_approx(float(Life.profile(a)[2]),365.0*86400.0),"live residents retain signed profile")
	var next:Dictionary=sim._spawn_individual(older,Vector2(620,300),1.0)
	check(not next.is_empty() and is_equal_approx(float(Life.profile(next)[2]),730.0*86400.0),"new residents receive active profile")
	var air:Dictionary=sim.population_definitions()["dolphin"].duplicate(true)
	air.id="authored_dolphin"
	air.physiology={"diveSeconds":45}
	check(is_equal_approx(Habitat.new().breath_limit(air),45.0),"authored dive timing")
	var genes:Dictionary={"hue":0.0,"size":1.0,"speed":1.0,"boldness":0.5,"mutated":false}
	var gen:Dictionary={"genetics":{"mutationRate":0.0,"mutationStrength":0.5,"protogyny":false}}
	sim.life.genetics_enabled=true
	sim.life.mutation_rate=1.0
	for i in range(50):
		check(not sim.life.inherit(genes,genes,gen).mutated,"authored zero mutation")
	gen.genetics.mutationRate=0.25
	var mutated:=0
	for i in range(200):
		var child:Dictionary=sim.life.inherit(genes,genes,gen)
		mutated+=int(child.mutated)
		check(absf(float(child.hue))<=0.14+0.000001,"authored mutation strength")
	check(mutated>0 and mutated<200,"bounded mutation probability")
	var v1:Dictionary=spec.duplicate(true)
	v1.resourceVersion="1.0.0"
	var v2:Dictionary=older.duplicate(true)
	v2.resourceVersion="2.0.0"
	check(not Life.compatible_mates({"spec":v1},{"spec":v2}),"mixed signed versions cannot breed")
	var food_web=sim.ecology.FoodWeb
	var mutual:Dictionary={"id":"authored_v2","social":{"mutualists":["sea_anemone"],"cooperativeHunt":false}}
	check(food_web.interaction_specs(mutual,{"id":"sea_anemone"})=="mutualism","signed mutualism")
	mutual.trophic={"prey":["sea_anemone"]}
	check(food_web.interaction_specs(mutual,{"id":"sea_anemone"})=="","predator is not mutualist")
	mutual.social.cooperativeHunt=true
	check(food_web.cooperative(mutual),"authored pack eligibility")
	var h=sim.ecology.habitat
	check(h.configure("pacific_reef"),"regional fixture")
	sim.ecology.biome_id="pacific_reef"
	h.migration_window=true
	h.route_phase=0.2
	a.spec.migration={"localSeasonal":true}
	a.stage="adult"
	a.health=100.0
	a.energy=90.0
	a.satiety=90.0
	a.pos=Vector2(600,300)
	check(h.seasonal_goal(a)>0.0,"authored local migration")
	a.protected=true
	check(h.seasonal_goal(a)==0.0,"protected resident not migrated")
	a.protected=false
	var eco=sim.ecology
	sim.life.set_mode("natural")
	eco.oxygen=95.0
	eco.quality=95.0
	eco.light=1.0
	var coral_spec:Dictionary=sim.population_definitions()["coral"].duplicate(true)
	coral_spec.id="authored_coral"
	coral_spec.habitat={"biomes":["pacific_reef"],"temperatureC":[20,30],"salinityPSU":[30,40],"depthMeters":[0,200]}
	coral_spec.substrate={"kind":"reef","growthFactor":1.5,"lightRequired":true}
	var coral:Dictionary=sim._register_individual(coral_spec,Vector2(640,665),1.0)
	check(not coral.is_empty(),"authored reef resident")
	h.bed.step(sim,eco,h,86400.0)
	check(h.bed.carbonate<24.0 and h.bed.restore(h.bed.state()),"authored reef conserves carbonate")
	var balance=eco.balance
	a.spec.metabolism={"rateFactor":1.25,"assimilation":0.6,"excretionSeconds":90}
	a.digest=0.0
	a.digest_mass=0.0
	a.gut_waste=0.0
	balance.feed(a,1.0,true,eco)
	check(is_equal_approx(float(a.digest_mass),0.6) and is_equal_approx(float(a.gut_waste),0.4),"authored assimilation preserves input mass")
	a.next_excretion=0.0
	balance.release_waste(a,eco)
	check(float(a.next_excretion)-float(eco.clock)>=90.0,"authored excretion interval")
	var combat=eco.combat
	var power_before:float=combat.power(a)
	a.spec.combat={"powerFactor":1.2,"defendGroup":true}
	check(is_equal_approx(combat.power(a),power_before*1.2),"bounded authored combat power")
	if failures==0:
		print("PASS resource profiles V2")
	quit(0 if failures==0 else 1)
